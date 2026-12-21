import React, { useEffect, useRef, useState } from "react";
import axios from "axios";

const MAX_SELECTED_DOCUMENTS = 5;
const ACCEPTED_FILE_TYPES =
  ".pdf,.doc,.docx,.png,.jpg,.jpeg,.tif,.tiff,.bmp,.webp";

function renderInlineMarkdown(text) {
  return text.split(/(\*\*[^*]+\*\*|\*[^*]+\*)/g).map((part, index) => {
    if (part.startsWith("**") && part.endsWith("**")) {
      return <strong key={index}>{part.slice(2, -2)}</strong>;
    }
    if (part.startsWith("*") && part.endsWith("*")) {
      return <em key={index}>{part.slice(1, -1)}</em>;
    }
    return <React.Fragment key={index}>{part}</React.Fragment>;
  });
}

function AssistantText({ text }) {
  const blocks = [];
  let listItems = [];

  const flushList = () => {
    if (listItems.length === 0) return;
    blocks.push(
      <ul className="message-list" key={`list-${blocks.length}`}>
        {listItems.map((item, index) => (
          <li key={index}>{renderInlineMarkdown(item)}</li>
        ))}
      </ul>,
    );
    listItems = [];
  };

  text.split(/\r?\n/).forEach((line, index) => {
    const bullet = line.match(/^\s*[*+-]\s+(.+)$/);
    if (bullet) {
      listItems.push(bullet[1]);
      return;
    }

    flushList();
    if (line.trim()) {
      blocks.push(
        <p key={`paragraph-${index}`}>{renderInlineMarkdown(line)}</p>,
      );
    }
  });
  flushList();
  return blocks;
}

export default function Workspace({ onNavigateHome }) {
  const [documents, setDocuments] = useState([]);
  const [selectedIds, setSelectedIds] = useState([]);
  const [uploading, setUploading] = useState(false);
  const [question, setQuestion] = useState("");
  const [messages, setMessages] = useState([]);
  const [loading, setLoading] = useState(false);
  const [notice, setNotice] = useState("");
  const bottomRef = useRef(null);

  const loadDocuments = async () => {
    try {
      const response = await axios.get("/api/documents");
      setDocuments(response.data);
    } catch {
      setNotice("Backend belum dapat dijangkau.");
    }
  };

  useEffect(() => {
    loadDocuments();
  }, []);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages, loading]);

  const upload = async (event) => {
    const files = Array.from(event.target.files || []);
    if (files.length === 0) return;
    if (files.length > MAX_SELECTED_DOCUMENTS) {
      setNotice("Pilih maksimal 5 file dalam satu kali unggah.");
      event.target.value = "";
      return;
    }

    setUploading(true);
    setNotice("");
    const uploaded = [];
    const failures = [];
    try {
      for (const file of files) {
        const formData = new FormData();
        formData.append("file", file);
        try {
          const response = await axios.post("/api/documents/upload", formData);
          uploaded.push(response.data);
        } catch (error) {
          failures.push(
            `${file.name}: ${error.response?.data?.error || "gagal diunggah."}`,
          );
        }
      }

      await loadDocuments();
      if (uploaded.length > 0) {
        setSelectedIds(uploaded.map((document) => document.id));
        setMessages([]);
      }
      if (failures.length > 0) {
        setNotice(
          `${uploaded.length} dokumen berhasil. ${failures.join(" ")}`,
        );
      } else {
        setNotice(
          `${uploaded.length} dokumen berhasil diproses dan siap dianalisis.`,
        );
      }
    } finally {
      setUploading(false);
      event.target.value = "";
    }
  };

  const removeDocument = async (documentId) => {
    try {
      await axios.delete(`/api/documents/${documentId}`);
      await loadDocuments();
      setSelectedIds((current) =>
        current.filter((selectedId) => selectedId !== documentId),
      );
      setMessages([]);
    } catch (error) {
      setNotice(error.response?.data?.error || "Gagal menghapus dokumen.");
    }
  };

  const toggleDocument = (document) => {
    if (document.status !== "ready") return;
    if (selectedIds.includes(document.id)) {
      setSelectedIds(selectedIds.filter((id) => id !== document.id));
    } else if (selectedIds.length >= MAX_SELECTED_DOCUMENTS) {
      setNotice("Maksimal 5 dokumen dapat dianalisis sekaligus.");
      return;
    } else {
      setSelectedIds([...selectedIds, document.id]);
      setNotice("");
    }
    setMessages([]);
  };

  const sendQuestion = async (event) => {
    event.preventDefault();
    const trimmed = question.trim();
    if (!trimmed || selectedIds.length === 0) return;

    setMessages((current) => [...current, { role: "user", text: trimmed }]);
    setQuestion("");
    setLoading(true);
    setNotice("");
    try {
      const response = await axios.post("/api/chat", {
        document_ids: selectedIds,
        question: trimmed,
      });
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: response.data.answer,
          sources: response.data.sources,
          model: response.data.model,
          apiLatencyMs: response.data.gemini_latency_ms,
          attempts: response.data.gemini_attempts,
        },
      ]);
    } catch (error) {
      setMessages((current) => [
        ...current,
        {
          role: "assistant",
          text: error.response?.data?.error || "Gagal mendapatkan jawaban.",
          apiLatencyMs: error.response?.data?.gemini_latency_ms,
          attempts: error.response?.data?.gemini_attempts,
        },
      ]);
    } finally {
      setLoading(false);
    }
  };

  const selectedDocuments = documents.filter((document) =>
    selectedIds.includes(document.id),
  );
  const allSelectedDocumentsReady =
    selectedDocuments.length === selectedIds.length &&
    selectedDocuments.length > 0 &&
    selectedDocuments.every((document) => document.status === "ready");
  const selectedDocumentTitle =
    selectedDocuments.length === 0
      ? ""
      : selectedDocuments.length === 1
        ? selectedDocuments[0].name
        : `${selectedDocuments.length} dokumen dipilih`;

  return (
    <main className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <img className="brand-mark" src="/doculens-icon.png" alt="" />
          <div>
            <h1>DocuLens</h1>
            <p>ASISTEN DOKUMEN AI</p>
          </div>
        </div>
        <button
          className="workspace-home"
          type="button"
          onClick={onNavigateHome}
        >
          <span aria-hidden="true">←</span> Kembali ke beranda
        </button>

        <label className={`upload-button ${uploading ? "disabled" : ""}`}>
          <input
            type="file"
            accept={ACCEPTED_FILE_TYPES}
            multiple
            onChange={upload}
            disabled={uploading}
          />
          <span className="upload-symbol">{uploading ? "…" : "+"}</span>
          {uploading ? "Memproses dokumen..." : "Unggah hingga 5 file"}
        </label>

        <div className="document-heading">
          <span>DOKUMEN</span>
          <span className="document-count">{documents.length}</span>
        </div>
        <div className="document-list">
          {documents.map((document) => (
            <div
              key={document.id}
              className={`document-card ${selectedIds.includes(document.id) ? "active" : ""}`}
            >
              <button
                type="button"
                className="document-select"
                aria-pressed={selectedIds.includes(document.id)}
                aria-label={`${selectedIds.includes(document.id) ? "Hapus dari" : "Tambahkan ke"} analisis: ${document.name}`}
                disabled={document.status !== "ready"}
                onClick={() => toggleDocument(document)}
              >
                <span className="document-icon">{document.file_type || "FILE"}</span>
                <span className="document-info">
                  <strong>{document.name}</strong>
                  <span className={`status ${document.status}`}>
                    {document.status === "ready"
                      ? document.page_count
                        ? `${document.page_count} halaman`
                        : document.file_type
                      : document.status === "failed"
                        ? "gagal diproses"
                        : "sedang diproses"}
                  </span>
                </span>
                {selectedIds.includes(document.id) && (
                  <span className="selected-check" aria-hidden="true">✓</span>
                )}
              </button>
              <button
                type="button"
                className="delete-button"
                aria-label={`Hapus ${document.name}`}
                title="Hapus dokumen"
                onClick={(event) => {
                  event.stopPropagation();
                  removeDocument(document.id);
                }}
              >
                <span aria-hidden="true">×</span>
              </button>
            </div>
          ))}
          {documents.length === 0 && (
            <div className="empty-documents">
              <span className="empty-document-icon">DOC</span>
              <p>PDF, Word, dan gambar yang diunggah akan muncul di sini.</p>
            </div>
          )}
        </div>
        <p className="selection-hint">
          Pilih hingga {MAX_SELECTED_DOCUMENTS} dokumen untuk satu analisis.
        </p>

        <div className="sidebar-footer">
          <span className="footer-orb">✦</span>
          <div>
            <strong>Ruang dokumen Anda</strong>
            <p>Gabungkan beberapa dokumen dalam satu pertanyaan.</p>
          </div>
        </div>
      </aside>

      <section className="chat-panel">
        {notice && <div className="notice" role="status">{notice}</div>}
        <header className="chat-header">
          <div className="header-document">
            <span className="header-document-icon">
              {selectedDocuments.length > 1 ? selectedDocuments.length : selectedDocuments[0]?.file_type || "DOC"}
            </span>
            <div className="header-document-copy">
              <p>KONTEKS ANALISIS</p>
              <h2>{selectedDocumentTitle || "Pilih dokumen untuk dianalisis"}</h2>
            </div>
          </div>
          <div className={`header-status ${allSelectedDocumentsReady ? "ready" : ""}`}>
            <span />
            {allSelectedDocumentsReady
              ? `${selectedDocuments.length}/5 siap`
              : "Pilih dokumen"}
          </div>
        </header>

        <div className="messages">
          {messages.length === 0 ? (
            <div className="welcome">
              <div className="welcome-icon"><span>✦</span></div>
              <span className="welcome-eyebrow">DOCULENS AI</span>
              <h2>Dokumen Anda,<br />lebih mudah dipahami.</h2>
              <p>
                Ajukan pertanyaan dan temukan jawaban berdasarkan isi dokumen Anda.
              </p>
              {selectedIds.length > 0 && (
                <div className="suggestions">
                  <span>Coba tanyakan</span>
                  <div>
                    {[
                      "Apa isi utama dokumen ini?",
                      "Siapa nama yang tercantum?",
                      "Ringkas poin-poin penting",
                    ].map((suggestion) => (
                      <button
                        key={suggestion}
                        type="button"
                        onClick={() => setQuestion(suggestion)}
                      >
                        {suggestion}<span aria-hidden="true">↗</span>
                      </button>
                    ))}
                  </div>
                </div>
              )}
            </div>
          ) : (
            messages.map((message, index) => (
              <div key={index} className={`message-row ${message.role}`}>
                <div className="message-avatar">
                  {message.role === "user" ? "A" : "✦"}
                </div>
                <div className={`message-content ${message.role}`}>
                  {message.role === "assistant" && (
                    <div className="message-author">DocuLens <span>AI</span></div>
                  )}
                  <div className="message-text">
                    {message.role === "assistant"
                      ? <AssistantText text={message.text} />
                      : message.text}
                  </div>
                  {message.apiLatencyMs != null && (
                    <div className="response-meta">
                      {message.model ? `${message.model} · ` : ""}
                      {(message.apiLatencyMs / 1000).toFixed(2)} dtk
                      {message.attempts > 1 && ` · ${message.attempts} percobaan`}
                    </div>
                  )}
                  {/* {message.sources?.length > 0 && (
                    <div className="sources">
                      <strong>Sumber</strong>
                      {message.sources.map((source, sourceIndex) => (
                        <details key={sourceIndex}>
                          <summary>
                            {source.document} — {source.location || `Halaman ${source.page}`}
                          </summary>
                          <p>{source.excerpt}</p>
                        </details>
                      ))}
                    </div>
                  )} */}
                </div>
              </div>
            ))
          )}
          {loading && (
            <div className="message-row assistant">
              <div className="message-avatar">✦</div>
              <div className="typing-card">
                <span>DocuLens sedang menyusun jawaban</span>
                <div className="typing"><i /><i /><i /></div>
              </div>
            </div>
          )}
          <div ref={bottomRef} />
        </div>

        <form className="composer" onSubmit={sendQuestion}>
          <div className="composer-box">
            <input
              value={question}
              onChange={(event) => setQuestion(event.target.value)}
              placeholder={
                selectedIds.length > 0
                  ? `Tanyakan tentang ${selectedIds.length} dokumen terpilih...`
                  : "Unggah atau pilih dokumen terlebih dahulu"
              }
              disabled={!allSelectedDocumentsReady || loading}
              aria-label="Pertanyaan tentang dokumen"
            />
            <button
              type="submit"
              aria-label="Kirim pertanyaan"
              disabled={!allSelectedDocumentsReady || !question.trim() || loading}
            >
              <span aria-hidden="true">↑</span>
            </button>
          </div>
          <p>Jawaban dibuat berdasarkan konteks dokumen yang Anda unggah.</p>
        </form>
      </section>
    </main>
  );
}
