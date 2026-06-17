import { useEffect, useState } from 'react'
import { api } from './api.js'
import {
  FlowPanel, Metrics, VisionPanel, RootCausePanel,
  InventoryPanel, WorkOrderPanel, NotificationPanel, LogPanel, ImageUploadPanel,
} from './components.jsx'

const CASE_META = {
  A: { tag: 'Konveyör', sev: 'orta' },
  B: { tag: 'Robot Hücresi', sev: 'yüksek' },
  C: { tag: 'Pres Hattı', sev: 'kritik' },
}

function BrandMark() {
  return (
    <svg className="brandmark" viewBox="0 0 40 40" aria-hidden="true">
      <rect width="40" height="40" rx="9" fill="url(#g)" />
      <path d="M20 10.5l2.1 3.9 4.4.8-3.1 3.2.6 4.4-3.9-2-3.9 2 .6-4.4-3.1-3.2 4.4-.8L20 10.5z"
        fill="#fff" opacity=".95" />
      <circle cx="20" cy="19.5" r="2.4" fill="url(#g)" />
      <defs>
        <linearGradient id="g" x1="0" y1="0" x2="40" y2="40">
          <stop stopColor="#2563eb" /><stop offset="1" stopColor="#0ea5e9" />
        </linearGradient>
      </defs>
    </svg>
  )
}

export default function App() {
  const [meta, setMeta] = useState(null)
  const [health, setHealth] = useState(null)
  const [caseKey, setCaseKey] = useState('A')
  const [mode, setMode] = useState('react')
  const [record, setRecord] = useState(null)
  const [running, setRunning] = useState(false)
  const [uploading, setUploading] = useState(false)
  const [error, setError] = useState(null)

  useEffect(() => {
    api.cases().then((m) => { setMeta(m); setCaseKey(m.cases[0].key) }).catch((e) => setError(e.message))
    api.health().then((h) => { setHealth(h); setMode(h.agent_mode || 'react') }).catch(() => {})
  }, [])

  async function run() {
    setRunning(true); setError(null); setRecord(null)
    try {
      setRecord(await api.run(caseKey, mode))
    } catch (e) {
      setError(e.message)
    } finally {
      setRunning(false)
    }
  }

  async function uploadImage(file) {
    setUploading(true); setError(null)
    try {
      setRecord(await api.uploadImage(record.run_id, file))
    } catch (e) {
      setError(e.message)
    } finally {
      setUploading(false)
    }
  }

  function patchState(patch) {
    setRecord((r) => r && ({ ...r, ...patch, state: { ...r.state, ...(patch.stateMerge || {}) } }))
  }

  const awaiting = record?.status === 'awaiting_image'
  const state = record?.state
  const activeCase = meta?.cases.find((c) => c.key === caseKey)

  return (
    <div className="app">
      {/* ---------------------------------------------------------- üst bar */}
      <header className="topbar">
        <div className="brand">
          <BrandMark />
          <div className="brandtext">
            <div className="org">OTOMOTİV ÜRETİM · BAKIM PLATFORMU</div>
            <div className="product">Arıza &amp; Bakım Orkestratörü</div>
          </div>
        </div>
        <div className="topstatus">
          <span className="envchip">Hat-1 · Demo Ortamı</span>
          <span className={`tpill ${health?.bedrock ? 'ok' : 'bad'}`}><i />
            {health?.bedrock ? 'Bedrock bağlı' : 'Bedrock yok'}</span>
          <span className={`tpill ${health?.smtp_configured ? 'ok' : 'warn'}`}><i />
            {health?.smtp_configured ? 'SMTP aktif' : 'SMTP pasif'}</span>
        </div>
      </header>

      <div className="layout">
        {/* -------------------------------------------------------- kenar panel */}
        <aside className="sidebar">
          <div className="panel">
            <div className="panel-eyebrow">Vaka Seçimi</div>
            <div className="caselist">
              {meta?.cases.map((c) => {
                const m = CASE_META[c.key] || {}
                return (
                  <button key={c.key}
                    className={`case ${caseKey === c.key ? 'on' : ''}`}
                    onClick={() => setCaseKey(c.key)}>
                    <span className="case-key">{c.key}</span>
                    <span className="case-body">
                      <span className="case-title">{c.title}</span>
                      <span className="case-meta">
                        <span className="case-tag">{m.tag}</span>
                        <span className={`sev sev-${m.sev}`}>{m.sev}</span>
                      </span>
                    </span>
                  </button>
                )
              })}
            </div>
          </div>

          <div className="panel">
            <div className="panel-eyebrow">Çalışma Modu</div>
            <div className="segmented">
              {(meta?.modes || ['react', 'direct']).map((m) => (
                <button key={m} className={`seg ${mode === m ? 'on' : ''}`} onClick={() => setMode(m)}>
                  {m === 'react' ? 'ReAct' : 'Direct'}
                </button>
              ))}
            </div>
            <p className="seg-help">
              {mode === 'react'
                ? 'LLM, MCP araçlarını ReAct döngüsünde kendisi çağırır.'
                : 'Araçlar deterministik (kod akışı) çağrılır.'}
            </p>
          </div>

          <div className="panel">
            <div className="panel-eyebrow">AWS Bedrock Modelleri</div>
            <dl className="speclist">
              <div><dt>Sohbet</dt><dd>{health?.chat_model || '—'}</dd></div>
              <div><dt>Görüntü</dt><dd>{health?.vision_model || '—'}</dd></div>
              <div><dt>Embedding</dt><dd>{health?.embed_model || '—'}</dd></div>
              <div><dt>Bölge</dt><dd>{health?.region || '—'}</dd></div>
              <div><dt>Güven eşiği</dt><dd>{health?.confidence_threshold ?? '—'}</dd></div>
            </dl>
          </div>

          <button className="run" disabled={running} onClick={run}>
            {running ? 'Çalışıyor…' : `▶  Vaka ${caseKey} · Çalıştır`}
          </button>
          <p className="sidefoot">Tamamen lokal · MCP araçları · insan-onaylı aksiyon</p>
        </aside>

        {/* -------------------------------------------------------- içerik */}
        <main className="main">
          <div className="pagehead">
            <div>
              <h1>{activeCase ? activeCase.title : 'Arıza & Bakım Orkestratörü'}</h1>
              <p className="crumbs">
                Üretim Bakım · Hat-1 · <b>Vaka {caseKey}</b> · mod: {mode === 'react' ? 'ReAct' : 'Direct'}
              </p>
            </div>
            {state && (
              <span className={`runbadge ${record.email_status === 'sent' ? 'done' : ''}`}>
                {record.email_status === 'sent' ? '● Tamamlandı' : '● İşlem akışı hazır'}
              </span>
            )}
          </div>

          {error && <div className="banner err">⚠ {error}</div>}
          {running && <div className="banner info">Vaka {caseKey} çalışıyor — lokal modeller değerlendiriliyor…</div>}
          {!record && !running && !error && (
            <div className="empty">
              <BrandMark />
              <h2>Bir vaka seçip çalıştırın</h2>
              <p>Soldaki panelden bir üretim hattı vakası ve çalışma modu seçip <b>Çalıştır</b>’a basın.
                Sistem sensör verisini değerlendirir, gerekirse operatör fotoğrafı ister ve teşhisten
                iş emrine kadar tüm akışı yürütür.</p>
            </div>
          )}

          {awaiting && (
            <ImageUploadPanel record={record} onUpload={uploadImage} uploading={uploading} />
          )}

          {state && (
            <>
              <Metrics state={state} record={record} threshold={health?.confidence_threshold} />
              <div className="grid">
                <section className="card">
                  <div className="card-head"><span className="card-eyebrow">Orkestrasyon</span>
                    <h3>Koşullu Akış</h3></div>
                  <FlowPanel state={state} threshold={health?.confidence_threshold} />
                </section>
                <section className="card">
                  <VisionPanel state={state} runId={record.run_id} />
                </section>
              </div>

              <RootCausePanel state={state} />
              <InventoryPanel record={record} onApproved={patchState} setError={setError} />
              <WorkOrderPanel state={state} />
              <NotificationPanel record={record} smtp={health?.smtp_configured}
                onSent={patchState} setError={setError} />

              <section className="card report-card">
                <div>
                  <div className="card-eyebrow">Belge</div>
                  <h3>Bakım Raporu (PDF)</h3>
                  <p className="muted">Tüm teşhis, stok, iş emri ve bildirim özetini içerir.</p>
                </div>
                <a className="dl" href={api.reportUrl(record.run_id)} target="_blank" rel="noreferrer">
                  ⬇ Raporu Aç / İndir
                </a>
              </section>

              <LogPanel state={state} />
            </>
          )}
        </main>
      </div>
    </div>
  )
}
