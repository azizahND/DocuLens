import io
import logging
import os
import shutil
import subprocess
import tempfile
import threading
import time
import uuid
import zipfile
from pathlib import Path

import fitz
from dotenv import load_dotenv
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS
from werkzeug.utils import secure_filename

BASE_DIR = Path(__file__).resolve().parent
load_dotenv(BASE_DIR / ".env", override=True)
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "").strip()
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-3.5-flash-lite").strip()
GEMINI_FALLBACK_MODEL = os.getenv(
    "GEMINI_FALLBACK_MODEL", "gemini-3.8-flash"
).strip()
GEMINI_503_RETRIES = 1
GEMINI_RETRY_BACKOFF_SECONDS = 0.75
BACKEND_PORT = int(os.getenv("DOCLENS_PORT", "5001"))
OCR_LANG = os.getenv("DOCLENS_OCR_LANG", "ind+eng").strip()
OCR_TESSERACT_CMD = os.getenv("DOCLENS_TESSERACT_CMD", "").strip()
OCR_TESSDATA_DIR_SETTING = os.getenv("DOCLENS_TESSDATA_DIR", "").strip()
OCR_TESSDATA_DIR = (
    Path(OCR_TESSDATA_DIR_SETTING).expanduser()
    if OCR_TESSDATA_DIR_SETTING
    else BASE_DIR / "tessdata"
)
MAX_DOCUMENTS_PER_QUESTION = 5
SUPPORTED_EXTENSIONS = {
    ".pdf",
    ".doc",
    ".docx",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".bmp",
    ".webp",
}
print(f"Gemini env configured: {bool(GEMINI_API_KEY)}")

UPLOAD_DIR = BASE_DIR / "uploads"
CHROMA_DIR = BASE_DIR / "chroma"
UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
CHROMA_DIR.mkdir(parents=True, exist_ok=True)

app = Flask(__name__)
CORS(app)
app.config["MAX_CONTENT_LENGTH"] = 10 * 1024 * 1024

documents = {}

embedding_model = None
chroma_client = None
collection = None


def init_rag():
    global embedding_model, chroma_client, collection
    try:
        import chromadb
        from sentence_transformers import SentenceTransformer

        embedding_model = SentenceTransformer("all-MiniLM-L6-v2")
        chroma_client = chromadb.PersistentClient(path=str(CHROMA_DIR))
        collection_names = {
            existing_collection.name
            for existing_collection in chroma_client.list_collections()
        }
        if (
            "documind_documents" in collection_names
            and "doculens_documents" not in collection_names
        ):
            chroma_client.get_collection(
                name="documind_documents"
            ).modify(name="doculens_documents")
        collection = chroma_client.get_or_create_collection(
            name="doculens_documents",
            metadata={"hnsw:space": "cosine"},
        )
    except Exception as exc:
        print(f"RAG initialization warning: {exc}")


def embed(text):
    if embedding_model is not None:
        return embedding_model.encode(text, normalize_embeddings=True).tolist()
    raise RuntimeError("Embedding model is not available")


class GeminiUnavailableError(RuntimeError):
    def __init__(self, message, api_latency_ms, attempts):
        super().__init__(message)
        self.api_latency_ms = api_latency_ms
        self.attempts = attempts


def generate_gemini(contents, config):
    from google import genai
    from google.genai.errors import APIError

    client = genai.Client(api_key=GEMINI_API_KEY)
    models = list(dict.fromkeys(
        model for model in (GEMINI_MODEL, GEMINI_FALLBACK_MODEL) if model
    ))
    started_at = time.perf_counter()
    attempts = 0

    for model in models:
        for retry_index in range(GEMINI_503_RETRIES + 1):
            attempts += 1
            try:
                response = client.models.generate_content(
                    model=model,
                    contents=contents,
                    config=config,
                )
                latency_ms = round((time.perf_counter() - started_at) * 1000)
                app.logger.info(
                    "Gemini request completed: model=%s latency_ms=%d attempts=%d",
                    model,
                    latency_ms,
                    attempts,
                )
                return response, model, latency_ms, attempts
            except APIError as exc:
                if exc.code != 503:
                    latency_ms = round((time.perf_counter() - started_at) * 1000)
                    app.logger.warning(
                        "Gemini request failed: model=%s status=%s latency_ms=%d",
                        model,
                        exc.code,
                        latency_ms, 
                        
                    )
                    raise

                app.logger.warning(
                    "Gemini model %s returned 503 (attempt %d).",
                    model,
                    retry_index + 1,
                )
                if retry_index < GEMINI_503_RETRIES:
                    time.sleep(
                        GEMINI_RETRY_BACKOFF_SECONDS * (2**retry_index)
                    )

    latency_ms = round((time.perf_counter() - started_at) * 1000)
    app.logger.error(
        "Gemini unavailable after fallback: models=%s attempts=%d latency_ms=%d",
        ",".join(models),
        attempts,
        latency_ms,
    )
    raise GeminiUnavailableError(
        "Gemini sedang sibuk dan model alternatif juga belum tersedia. "
        "Permintaan sudah dicoba ulang; silakan coba lagi sebentar.",
        latency_ms,
        attempts,
    )


def chunk_text(
    text,
    page_number,
    document_id,
    filename,
    chunk_size=900,
    overlap=150,
    location=None,
):
    chunks = []
    start = 0
    while start < len(text):
        end = min(start + chunk_size, len(text))
        chunk = text[start:end].strip()
        if chunk:
            chunks.append(
                {
                    "id": f"{document_id}-p{page_number or 'doc'}-{start}",
                    "text": chunk,
                    "metadata": {
                        "document_id": document_id,
                        "document": filename,
                        "page": page_number,
                        "location": location or (
                            f"Halaman {page_number}" if page_number else "Dokumen"
                        ),
                    },
                }
            )
        if end == len(text):
            break
        start = end - overlap
    return chunks


def ocr_image(image):
    try:
        import pytesseract
    except ImportError as exc:
        raise RuntimeError(
            "OCR belum siap. Pasang dependensi backend dari requirements.txt."
        ) from exc

    try:
        tesseract_executable = find_tesseract()
        if tesseract_executable:
            pytesseract.pytesseract.tesseract_cmd = tesseract_executable
        if OCR_TESSDATA_DIR_SETTING and not OCR_TESSDATA_DIR.is_dir():
            raise RuntimeError(
                f"Folder data OCR tidak ditemukan: {OCR_TESSDATA_DIR}"
            )
        if OCR_TESSDATA_DIR.is_dir():
            os.environ["TESSDATA_PREFIX"] = str(OCR_TESSDATA_DIR)
        return pytesseract.image_to_string(
            image,
            lang=OCR_LANG,
        ).strip()
    except pytesseract.TesseractNotFoundError as exc:
        raise RuntimeError(
            "Tesseract OCR belum terpasang atau belum ada di PATH. "
            "Pasang Tesseract beserta data bahasa Indonesia dan Inggris."
        ) from exc
    except pytesseract.TesseractError as exc:
        raise RuntimeError(
            f"OCR gagal. Periksa instalasi Tesseract dan data bahasa "
            f"'{OCR_LANG}': {exc}"
        ) from exc


def find_tesseract():
    program_files = Path(os.getenv("ProgramFiles") or r"C:\Program Files")
    program_files_x86 = Path(
        os.getenv("ProgramFiles(x86)") or r"C:\Program Files (x86)"
    )
    candidates = [
        OCR_TESSERACT_CMD,
        shutil.which("tesseract"),
        str(program_files / "Tesseract-OCR" / "tesseract.exe"),
        str(program_files_x86 / "Tesseract-OCR" / "tesseract.exe"),
    ]
    return next(
        (candidate for candidate in candidates if candidate and Path(candidate).is_file()),
        None,
    )


def extract_pdf(path, document_id, filename):
    from PIL import Image

    chunks = []
    with fitz.open(path) as pdf:
        if pdf.page_count == 0:
            raise ValueError("PDF tidak memiliki halaman")
        page_count = pdf.page_count
        for page_number in range(1, pdf.page_count + 1):
            page = pdf[page_number - 1]
            page_text = page.get_text("text").strip()
            if len(page_text) < 30 and page.get_images(full=True):
                pixmap = page.get_pixmap(dpi=200, alpha=False)
                with Image.open(io.BytesIO(pixmap.tobytes("png"))) as image:
                    scanned_text = ocr_image(image)
                page_text = "\n".join(part for part in (page_text, scanned_text) if part)
            if page_text:
                chunks.extend(
                    chunk_text(page_text, page_number, document_id, filename)
                )
    if not chunks:
        raise ValueError("Dokumen tidak memiliki teks yang dapat dibaca.")
    return chunks, page_count


def extract_docx(path, document_id, filename):
    from docx import Document
    from PIL import Image

    document = Document(path)
    text_parts = [
        paragraph.text.strip()
        for paragraph in document.paragraphs
        if paragraph.text.strip()
    ]
    for table in document.tables:
        for row in table.rows:
            row_text = " | ".join(
                cell.text.strip() for cell in row.cells if cell.text.strip()
            )
            if row_text:
                text_parts.append(row_text)

    image_extensions = {".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp"}
    with zipfile.ZipFile(path) as archive:
        media_files = sorted(
            name
            for name in archive.namelist()
            if name.startswith("word/media/")
            and Path(name).suffix.lower() in image_extensions
        )
        for image_number, media_file in enumerate(media_files, start=1):
            image_bytes = archive.read(media_file)
            with Image.open(io.BytesIO(image_bytes)) as image:
                image_text = ocr_image(image.convert("RGB"))
            if image_text:
                text_parts.append(
                    f"[Teks dari gambar Word {image_number}]\n{image_text}"
                )

    text = "\n".join(text_parts)
    if not text:
        raise ValueError("Dokumen Word tidak memiliki teks yang dapat dibaca.")
    return chunk_text(
        text,
        None,
        document_id,
        filename,
        location="Dokumen Word",
    ), None


def find_libreoffice():
    candidates = [
        os.getenv("LIBREOFFICE_PATH"),
        shutil.which("soffice"),
        shutil.which("soffice.com"),
        shutil.which("soffice.exe"),
        r"C:\Program Files\LibreOffice\program\soffice.com",
        r"C:\Program Files\LibreOffice\program\soffice.exe",
        r"C:\Program Files (x86)\LibreOffice\program\soffice.com",
    ]
    return next(
        (candidate for candidate in candidates if candidate and Path(candidate).is_file()),
        None,
    )


def extract_legacy_doc(path):
    libreoffice = find_libreoffice()
    if not libreoffice:
        raise RuntimeError(
            "File .doc memerlukan LibreOffice. Pasang LibreOffice atau simpan "
            "dokumen sebagai .docx."
        )

    with tempfile.TemporaryDirectory(prefix="doculens-doc-") as temp_dir:
        output_dir = Path(temp_dir) / "output"
        profile_dir = Path(temp_dir) / "profile"
        output_dir.mkdir()
        result = subprocess.run(
            [
                libreoffice,
                f"-env:UserInstallation={profile_dir.as_uri()}",
                "--headless",
                "--nologo",
                "--nodefault",
                "--nolockcheck",
                "--convert-to",
                "txt:Text",
                "--outdir",
                str(output_dir),
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=90,
            check=False,
        )
        text_path = output_dir / f"{Path(path).stem}.txt"
        if result.returncode != 0 or not text_path.is_file():
            detail = result.stderr.strip() or result.stdout.strip()
            raise RuntimeError(
                f"Gagal membaca file Word .doc dengan LibreOffice: "
                f"{detail or 'konversi teks tidak menghasilkan file.'}"
            )
        return text_path.read_text(encoding="utf-8", errors="replace")


def extract_document(path, document_id, filename):
    extension = Path(filename).suffix.lower()
    if extension == ".pdf":
        return extract_pdf(path, document_id, filename)
    if extension == ".docx":
        return extract_docx(path, document_id, filename)
    if extension == ".doc":
        text = extract_legacy_doc(path)
        if not text.strip():
            raise ValueError("Dokumen Word tidak memiliki teks yang dapat dibaca.")
        return chunk_text(
            text,
            None,
            document_id,
            filename,
            location="Dokumen Word",
        ), None

    if extension in SUPPORTED_EXTENSIONS:
        from PIL import Image

        with Image.open(path) as image:
            text = ocr_image(image.convert("RGB"))
        if not text:
            raise ValueError("Gambar tidak memiliki teks yang dapat dibaca.")
        return chunk_text(
            text,
            1,
            document_id,
            filename,
            location="Gambar",
        ), None

    raise ValueError(
        "Format file belum didukung. Gunakan PDF, DOC/DOCX, atau gambar "
        "PNG, JPG, TIFF, BMP, dan WEBP."
    )


def gemini_answer(question, context):
    if not GEMINI_API_KEY:
        raise RuntimeError(
            "Gemini API belum dikonfigurasi. Tambahkan GEMINI_API_KEY "
            "ke backend/.env dan restart backend."
        )

    try:
        from google.genai import types

        context_text = "\n\n".join(
            f"[Dokumen: {item['document']} | {item['location']}]\n{item['text']}"
            for item in context
        )
        response, model, latency_ms, attempts = generate_gemini(
            contents=f"Konteks:\n{context_text}\n\nPertanyaan:\n{question}",
            config=types.GenerateContentConfig(
                max_output_tokens=800,
                system_instruction=(
                    "Jawab hanya berdasarkan konteks dokumen yang diberikan. "
                    "Jika jawabannya tidak tersedia dalam konteks, katakan secara "
                    "jelas bahwa informasi tersebut tidak tersedia. Jangan mengarang. "
                    "Jawab secara ringkas dan tepat, sertakan nilai atau fakta yang "
                    "ditanyakan beserta konteksnya. Jika menggunakan informasi dari "
                    "dokumen, sebutkan nama dokumen dan lokasi sumbernya."
                ),
            ),
        )
        answer = (response.text or "").strip()
        if not answer:
            raise RuntimeError("Gemini mengembalikan jawaban kosong.")
        return {
            "answer": answer,
            "model": model,
            "gemini_latency_ms": latency_ms,
            "gemini_attempts": attempts,
        }
    except GeminiUnavailableError:
        raise
    except Exception as exc:
        raise RuntimeError(f"Gagal memanggil Gemini API: {exc}") from exc


@app.get("/api/health")
def health():
    return jsonify(
        {
            "status": "ok",
            "rag_ready": collection is not None,
            "gemini_configured": bool(GEMINI_API_KEY),
            "gemini_model": GEMINI_MODEL,
        }
    )


@app.post("/api/gemini/test")
def test_gemini():
    api_key = GEMINI_API_KEY
    if not api_key:
        return jsonify(
            {
                "connected": False,
                "error": "GEMINI_API_KEY belum ditambahkan.",
            }
        ), 503

    try:
        from google.genai import types

        response, model, latency_ms, attempts = generate_gemini(
            contents="Reply with exactly OK and no explanation.",
            config=types.GenerateContentConfig(max_output_tokens=128),
        )
        text = (response.text or "").strip()
        return jsonify(
            {
                "connected": True,
                "model": model,
                "response": text,
                "gemini_latency_ms": latency_ms,
                "attempts": attempts,
                "warning": (
                    "Gemini menerima permintaan, tetapi tidak mengembalikan teks."
                    if not text
                    else None
                ),
            }
        )
    except GeminiUnavailableError as exc:
        return jsonify(
            {
                "connected": False,
                "error": str(exc),
                "gemini_latency_ms": exc.api_latency_ms,
                "attempts": exc.attempts,
            }
        ), 503
    except Exception as exc:
        return jsonify({"connected": False, "error": str(exc)}), 502


@app.post("/api/documents/upload")
def upload_document():
    if embedding_model is None or collection is None:
        return jsonify({"error": "Model dokumen masih dimuat. Coba lagi sebentar."}), 503

    if "file" not in request.files:
        return jsonify({"error": "Pilih file yang ingin dianalisis."}), 400

    file = request.files["file"]
    if not file.filename:
        return jsonify({"error": "Nama file tidak valid"}), 400
    extension = Path(file.filename).suffix.lower()
    if extension not in SUPPORTED_EXTENSIONS:
        return jsonify(
            {
                "error": (
                    "Format file belum didukung. Gunakan PDF, DOC/DOCX, atau "
                    "gambar PNG, JPG, TIFF, BMP, dan WEBP."
                )
            }
        ), 400

    document_id = f"doc_{uuid.uuid4().hex[:12]}"
    filename = secure_filename(file.filename)
    if not filename:
        return jsonify({"error": "Nama file tidak valid"}), 400
    path = UPLOAD_DIR / f"{document_id}_{filename}"
    file.save(path)

    documents[document_id] = {
        "id": document_id,
        "name": filename,
        "file_type": extension[1:].upper(),
        "status": "processing",
        "page_count": None,
    }

    try:
        chunks, page_count = extract_document(path, document_id, filename)
        if collection is None:
            raise RuntimeError("Embedding dan ChromaDB belum siap")

        embeddings = [embed(chunk["text"]) for chunk in chunks]
        collection.add(
            ids=[chunk["id"] for chunk in chunks],
            embeddings=embeddings,
            documents=[chunk["text"] for chunk in chunks],
            metadatas=[chunk["metadata"] for chunk in chunks],
        )

        documents[document_id].update(
            {"status": "ready", "page_count": page_count}
        )
        return jsonify(documents[document_id]), 201
    except Exception as exc:
        documents[document_id]["status"] = "failed"
        path.unlink(missing_ok=True)
        return jsonify({"error": str(exc), "document": documents[document_id]}), 400


@app.get("/api/documents")
def list_documents():
    return jsonify(list(documents.values()))


@app.get("/api/documents/<document_id>")
def get_document(document_id):
    document = documents.get(document_id)
    if not document:
        return jsonify({"error": "Dokumen tidak ditemukan"}), 404
    return jsonify(document)


@app.delete("/api/documents/<document_id>")
def delete_document(document_id):
    document = documents.pop(document_id, None)
    if not document:
        return jsonify({"error": "Dokumen tidak ditemukan"}), 404

    if collection is not None:
        try:
            collection.delete(where={"document_id": document_id})
        except Exception:
            pass

    for path in UPLOAD_DIR.glob(f"{document_id}_*"):
        path.unlink(missing_ok=True)
    return "", 204


@app.post("/api/chat")
def chat():
    data = request.get_json(silent=True) or {}
    requested_ids = data.get("document_ids")
    if requested_ids is None:
        requested_ids = [data.get("document_id")]
    question = (data.get("question") or "").strip()
    if (
        not isinstance(requested_ids, list)
        or not requested_ids
        or any(not isinstance(document_id, str) or not document_id for document_id in requested_ids)
    ):
        return jsonify({"error": "Pilih minimal satu dokumen untuk dianalisis."}), 400
    if len(requested_ids) > MAX_DOCUMENTS_PER_QUESTION:
        return jsonify(
            {"error": "Maksimal 5 dokumen dapat dianalisis sekaligus."}
        ), 400
    document_ids = list(dict.fromkeys(requested_ids))
    if not question:
        return jsonify({"error": "Pertanyaan wajib diisi."}), 400
    if any(document_id not in documents for document_id in document_ids):
        return jsonify({"error": "Dokumen tidak ditemukan"}), 404
    if any(documents[document_id]["status"] != "ready" for document_id in document_ids):
        return jsonify({"error": "Semua dokumen harus selesai diproses."}), 409
    if collection is None:
        return jsonify({"error": "Embedding dan ChromaDB belum siap"}), 503

    try:
        query_embedding = embed(question)
        context = []
        sources = []
        for document_id in document_ids:
            results = collection.query(
                query_embeddings=[query_embedding],
                n_results=4,
                where={"document_id": document_id},
            )
            documents_found = results["documents"][0]
            metadatas = results["metadatas"][0]
            distances = results["distances"][0]
            for text, metadata, distance in zip(
                documents_found, metadatas, distances
            ):
                if not text:
                    continue
                location = metadata.get("location") or (
                    f"Halaman {metadata['page']}"
                    if metadata.get("page")
                    else "Dokumen"
                )
                context.append(
                    {
                        "text": text,
                        "document": metadata["document"],
                        "page": metadata.get("page"),
                        "location": location,
                        "distance": distance,
                    }
                )
                sources.append(
                    {
                        "document": metadata["document"],
                        "page": metadata.get("page"),
                        "location": location,
                        "excerpt": text,
                    }
                )

        if not context:
            answer_data = {
                "answer": "Informasi tersebut tidak tersedia dalam dokumen.",
                "model": None,
                "gemini_latency_ms": 0,
                "gemini_attempts": 0,
            }
        else:
            answer_data = gemini_answer(question, context)

        return jsonify({**answer_data, "sources": sources})
    except GeminiUnavailableError as exc:
        return jsonify(
            {
                "error": str(exc),
                "gemini_latency_ms": exc.api_latency_ms,
                "gemini_attempts": exc.attempts,
            }
        ), 503
    except RuntimeError as exc:
        return jsonify({"error": str(exc)}), 503
    except Exception as exc:
        return jsonify({"error": f"Gagal memproses pertanyaan: {exc}"}), 500


def start_rag_initialization():
    threading.Thread(target=init_rag, daemon=True).start()


if __name__ == "__main__":
    start_rag_initialization()
    app.run(host="127.0.0.1", port=BACKEND_PORT, debug=False, use_reloader=False)
