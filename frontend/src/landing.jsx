export default function LandingPage({ onStart }) {
  return (
    <main className="landing-page">
      <nav className="landing-nav">
        <div className="landing-brand">
          <img className="brand-mark" src="/doculens-icon.png" alt="" />
          <div>
            <strong>DocuLens</strong>
            <span>ASISTEN DOKUMEN AI</span>
          </div>
        </div>
        <button className="landing-nav-button" type="button" onClick={onStart}>
          Buka aplikasi <span aria-hidden="true">↗</span>
        </button>
      </nav>

      <section className="landing-hero">
        <div className="landing-copy">
          <div className="landing-eyebrow">
            <span /> ASISTEN DOKUMEN BERBASIS AI
          </div>
          <h1>
            Pahami dokumen,
            <span> tanpa membaca semuanya.</span>
          </h1>
          <p>
            Unggah PDF, Word, atau gambar. Tanyakan apa saja dan temukan
            jawabannya lengkap dengan sumber dari dokumen Anda.
          </p>
          <button className="landing-cta" type="button" onClick={onStart}>
            Mulai analisis <span aria-hidden="true">→</span>
          </button>
          <div className="landing-note">
            <span aria-hidden="true">✦</span>
            Pilih hingga 5 dokumen untuk dianalisis sekaligus
          </div>
        </div>

        <div className="landing-preview" aria-label="Pratinjau DocuLens">
          <div className="preview-window">
            <div className="preview-topbar">
              <div className="preview-dots"><i /><i /><i /></div>
              <span>Ruang analisis</span>
              <span className="preview-ready"><i /> Siap</span>
            </div>
            <div className="preview-body">
              <div className="preview-files">
                <span><b>PDF</b> Laporan.pdf</span>
                <span><b>DOCX</b> Ringkasan.docx</span>
                <span className="preview-more">+3</span>
              </div>
              <div className="preview-question">
                Apa poin utama dari dokumen-dokumen ini?
              </div>
              <div className="preview-answer">
                <div className="preview-ai-icon">✦</div>
                <div>
                  <span className="preview-label">DOCULENS AI</span>
                  <p>
                    Kelima dokumen membahas <strong>rencana proyek</strong>,
                    target waktu, dan kebutuhan sumber daya.
                  </p>
                  <div className="preview-source">
                    <span>SUMBER DOKUMEN</span>
                    <b>Laporan.pdf · Halaman 2</b>
                    <b>Ringkasan.docx · Bagian 1</b>
                  </div>
                </div>
              </div>
            </div>
          </div>
          <div className="preview-float">
            <span>✓</span>
            Jawaban dengan sumber yang jelas
          </div>
        </div>
      </section>

      <section className="landing-features" aria-label="Fitur DocuLens">
        <article className="landing-feature">
          <span className="feature-icon purple">▤</span>
          <div>
            <h2>Analisis lintas dokumen</h2>
            <p>Bandingkan hingga lima dokumen dalam satu pertanyaan.</p>
          </div>
        </article>
        <article className="landing-feature">
          <span className="feature-icon coral">⌕</span>
          <div>
            <h2>PDF, Word, dan gambar</h2>
            <p>Termasuk dokumen hasil scan dengan bantuan OCR.</p>
          </div>
        </article>
        <article className="landing-feature">
          <span className="feature-icon green">↗</span>
          <div>
            <h2>Jawaban mudah diverifikasi</h2>
            <p>Lihat nama dokumen dan halaman sumber jawaban.</p>
          </div>
        </article>
      </section>
      <footer className="landing-footer">
        DocuLens <span>·</span> Asisten dokumen AI
      </footer>
    </main>
  );
}
