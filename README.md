<div align="center">
  <img src="frontend/public/doculens-icon.png" alt="DocuLens Logo" width="100" />
  <h1>DocuLens</h1>
  <p><strong>Asisten dokumen AI untuk menemukan jawaban di dalam file Anda.</strong></p>
  <p>Unggah hingga lima dokumen, ajukan pertanyaan, dan pahami isinya tanpa membaca semuanya.</p>
</div>

<p align="center">
  <img src="assets/landing.png" alt="Tampilan landing page DocuLens" width="100%">
</p>

## ✨ Fitur

| Fitur | Deskripsi |
| --- | --- |
| Analisis multi-dokumen | Pilih hingga lima dokumen untuk dianalisis dalam satu pertanyaan. |
| Beragam format | Mendukung PDF, DOCX, DOC, serta gambar PNG, JPG, TIFF, BMP, dan WEBP. |
| OCR dokumen scan | Tesseract mengekstrak teks dari gambar dan PDF hasil pemindaian dalam bahasa Indonesia dan Inggris. |
| Jawaban berbasis dokumen | RAG mencari bagian dokumen yang relevan sebelum konteks dikirim ke Gemini. |
| Model cadangan | Mendukung fallback ke model Gemini alternatif saat model utama mengalami gangguan 503. |
| Antarmuka responsif | Landing page dan ruang analisis dirancang untuk desktop maupun ponsel. |

## 🧩 Stack

| Komponen | Teknologi |
| --- | --- |
| Frontend | React, Vite, Axios |
| Backend | Python, Flask |
| LLM | Google Gemini API (`google-genai`) |
| RAG dan vector store | Sentence Transformers (`all-MiniLM-L6-v2`), ChromaDB |
| OCR | Tesseract OCR (`ind` + `eng`), `pytesseract`, Pillow |
| Ekstraksi dokumen | PyMuPDF (PDF), `python-docx` (DOCX), LibreOffice (DOC) |
