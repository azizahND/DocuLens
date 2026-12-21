import io
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import fitz
from docx import Document
from PIL import Image

import app


class DocumentExtractionTests(unittest.TestCase):
    def test_extracts_docx_paragraphs_and_tables(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "resume.docx"
            document = Document()
            document.add_paragraph("Azizah Novi")
            table = document.add_table(rows=1, cols=2)
            table.cell(0, 0).text = "Pengalaman"
            table.cell(0, 1).text = "Lima tahun"
            image_bytes = io.BytesIO()
            Image.new("RGB", (20, 20), "white").save(image_bytes, format="PNG")
            image_bytes.seek(0)
            document.add_picture(image_bytes)
            document.save(path)

            with patch("app.ocr_image", return_value="Teks dari gambar Word") as ocr:
                chunks, page_count = app.extract_document(
                    path, "docx-id", path.name
                )

        self.assertIsNone(page_count)
        self.assertIn("Azizah Novi", chunks[0]["text"])
        self.assertIn("Pengalaman | Lima tahun", chunks[0]["text"])
        self.assertIn("Teks dari gambar Word", chunks[0]["text"])
        self.assertEqual(chunks[0]["metadata"]["location"], "Dokumen Word")
        ocr.assert_called_once()

    def test_upload_endpoint_accepts_docx(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "resume.docx"
            document = Document()
            document.add_paragraph("Azizah Novi")
            document.save(path)
            file_bytes = io.BytesIO(path.read_bytes())
            upload_dir = Path(temp_dir) / "uploads"
            upload_dir.mkdir()

            with (
                patch("app.UPLOAD_DIR", upload_dir),
                patch("app.documents", new_callable=dict),
                patch("app.embedding_model", object()),
                patch("app.collection") as collection,
                patch("app.embed", return_value=[0.1]),
            ):
                response = app.app.test_client().post(
                    "/api/documents/upload",
                    data={"file": (file_bytes, "resume.docx")},
                    content_type="multipart/form-data",
                )

        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.get_json()["file_type"], "DOCX")
        collection.add.assert_called_once()

    def test_ocr_extracts_text_from_an_image(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "scan.png"
            Image.new("RGB", (20, 20), "white").save(path)

            with patch("app.ocr_image", return_value="Teks hasil scan") as ocr:
                chunks, page_count = app.extract_document(
                    path, "image-id", path.name
                )

        self.assertIsNone(page_count)
        self.assertEqual(chunks[0]["text"], "Teks hasil scan")
        ocr.assert_called_once()

    def test_ocr_extracts_text_from_a_scanned_pdf_page(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "scan.pdf"
            with fitz.open() as pdf:
                page = pdf.new_page()
                image_stream = io.BytesIO()
                Image.new("RGB", (20, 20), "white").save(
                    image_stream, format="PNG"
                )
                page.insert_image(
                    fitz.Rect(0, 0, 100, 100),
                    stream=image_stream.getvalue(),
                )
                pdf.save(path)

            with patch("app.ocr_image", return_value="Teks dari PDF scan"):
                chunks, page_count = app.extract_document(
                    path, "pdf-id", path.name
                )

        self.assertEqual(page_count, 1)
        self.assertEqual(chunks[0]["text"], "Teks dari PDF scan")

    def test_converts_legacy_doc_with_libreoffice(self):
        with tempfile.TemporaryDirectory() as temp_dir:
            path = Path(temp_dir) / "old-resume.doc"
            path.touch()

            def convert_to_text(command, **kwargs):
                output_dir = Path(command[command.index("--outdir") + 1])
                (output_dir / "old-resume.txt").write_text(
                    "Dokumen Word lama", encoding="utf-8"
                )
                return SimpleNamespace(returncode=0, stdout="", stderr="")

            with patch("app.find_libreoffice", return_value="soffice"), patch(
                "app.subprocess.run", side_effect=convert_to_text
            ) as run:
                text = app.extract_legacy_doc(path)

        self.assertEqual(text, "Dokumen Word lama")
        run.assert_called_once()


class MultiDocumentChatTests(unittest.TestCase):
    @staticmethod
    def ready_documents(count):
        return {
            f"doc-{index}": {"id": f"doc-{index}", "status": "ready"}
            for index in range(count)
        }

    @patch("app.gemini_answer")
    @patch("app.embed", return_value=[0.1])
    @patch("app.collection")
    @patch("app.documents", new_callable=dict)
    def test_chat_retrieves_context_from_each_selected_document(
        self, documents, collection, embed, gemini_answer
    ):
        documents.update(self.ready_documents(5))
        collection.query.side_effect = lambda **kwargs: {
            "documents": [[kwargs["where"]["document_id"] + " context"]],
            "metadatas": [[
                {
                    "document": kwargs["where"]["document_id"] + ".pdf",
                    "page": 1,
                    "location": "Halaman 1",
                }
            ]],
            "distances": [[0.1]],
        }
        gemini_answer.return_value = {
            "answer": "Jawaban perbandingan",
            "model": "test",
            "gemini_latency_ms": 10,
            "gemini_attempts": 1,
        }

        response = app.app.test_client().post(
            "/api/chat",
            json={
                "document_ids": [f"doc-{index}" for index in range(5)],
                "question": "Bandingkan",
            },
        )

        self.assertEqual(response.status_code, 200)
        context = gemini_answer.call_args.args[1]
        self.assertEqual(
            [item["document"] for item in context],
            [f"doc-{index}.pdf" for index in range(5)],
        )
        self.assertEqual(collection.query.call_count, 5)

    @patch("app.gemini_answer")
    @patch("app.embed", return_value=[0.1])
    @patch("app.collection")
    @patch("app.documents", new_callable=dict)
    def test_chat_still_accepts_legacy_single_document_id(
        self, documents, collection, embed, gemini_answer
    ):
        documents.update(self.ready_documents(1))
        collection.query.return_value = {
            "documents": [["single document context"]],
            "metadatas": [[
                {
                    "document": "doc-0.pdf",
                    "page": 1,
                    "location": "Halaman 1",
                }
            ]],
            "distances": [[0.1]],
        }
        gemini_answer.return_value = {
            "answer": "Jawaban",
            "model": "test",
            "gemini_latency_ms": 10,
            "gemini_attempts": 1,
        }

        response = app.app.test_client().post(
            "/api/chat",
            json={"document_id": "doc-0", "question": "Pertanyaan lama"},
        )

        self.assertEqual(response.status_code, 200)
        collection.query.assert_called_once()

    @patch("app.collection")
    @patch("app.documents", new_callable=dict)
    def test_chat_rejects_more_than_five_documents(self, documents, collection):
        documents.update(self.ready_documents(6))

        response = app.app.test_client().post(
            "/api/chat",
            json={
                "document_ids": [f"doc-{index}" for index in range(6)],
                "question": "Bandingkan",
            },
        )

        self.assertEqual(response.status_code, 400)
        self.assertIn("Maksimal 5", response.get_json()["error"])
        collection.query.assert_not_called()
