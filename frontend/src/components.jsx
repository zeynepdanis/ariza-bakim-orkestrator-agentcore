import { useState } from 'react'
import { api } from './api.js'

const fmt = (n, d = 2) => (typeof n === 'number' ? n.toFixed(d) : '-')

function CardHead({ eyebrow, title, sub }) {
  return (
    <div className="card-head">
      {eyebrow && <span className="card-eyebrow">{eyebrow}</span>}
      <h3>{title}</h3>
      {sub && <p className="muted">{sub}</p>}
    </div>
  )
}

// --------------------------------------------------------------- ust metrikler
export function Metrics({ state, record, threshold }) {
  const rc = state.root_cause || {}
  const wo = state.work_order || {}
  const conf = state.confidence ?? 0
  const procStatus = record.procurement_status
  const tedarik = procStatus === 'submitted' ? 'Onaylandı (PO)'
    : procStatus === 'draft' ? 'Onay bekliyor' : 'Gerekmedi'
  return (
    <div className="metrics">
      <Metric label="Sensör Güven Skoru" value={fmt(conf)}
        sub={`Eşik ${threshold ?? '-'}`} tone={conf < (threshold ?? 0.65) ? 'warn' : 'ok'} />
      <Metric label="Hata Kodu" value={rc.fault_code || '-'} sub={rc.priority || ''} />
      <Metric label="İş Emri" value={wo.work_order_id || '-'} sub={wo.status || ''} tone="ok" />
      <Metric label="Tedarik" value={tedarik}
        tone={procStatus === 'submitted' ? 'ok' : procStatus === 'draft' ? 'warn' : 'mute'} />
      <Metric label="E-posta" value={record.email_status === 'sent' ? 'Gönderildi' : 'Taslak'}
        tone={record.email_status === 'sent' ? 'ok' : 'mute'} />
    </div>
  )
}
function Metric({ label, value, sub, tone }) {
  return (
    <div className={`metric tone-${tone || 'mute'}`}>
      <div className="mlabel">{label}</div>
      <div className="mvalue">{value}</div>
      {sub ? <div className="msub">{sub}</div> : null}
    </div>
  )
}

// --------------------------------------------------- DUSUK GUVEN: kullanici foto yukler
export function ImageUploadPanel({ record, onUpload, uploading }) {
  const [file, setFile] = useState(null)
  const [preview, setPreview] = useState(null)

  function pick(e) {
    const f = e.target.files?.[0] || null
    setFile(f)
    setPreview(f ? URL.createObjectURL(f) : null)
  }

  return (
    <section className="card upload">
      <div className="alertbar">
        <span className="alert-ic">!</span>
        <div>
          <b>Sensör güveni düşük — {fmt(record.confidence)} &lt; {record.threshold}</b>
          <p>{record.message}</p>
        </div>
      </div>

      <CardHead eyebrow="Multimodal Teşhis" title="Operatör Fotoğrafı Yükleyin" />

      <div className="sensorstrip">
        <span><b>RMS</b> {record.sensor?.rms_vibration_mm_s} mm/s</span>
        <span><b>Baskın</b> {record.sensor?.dominant_freq_hz} Hz</span>
        <span><b>Maks. Sıcaklık</b> {record.sensor?.temp_max_c}°C</span>
        <span><b>Baskınlık</b> {record.sensor?.spectral_dominance}</span>
      </div>

      <label className="dropzone">
        <input type="file" accept="image/*" onChange={pick} />
        <span className="dz-ic">＋</span>
        <span className="dz-main">{file ? file.name : 'Arızalı ekipmanın fotoğrafını seçin'}</span>
        <span className="dz-sub">PNG · JPG · WEBP — sürükleyin veya tıklayın</span>
      </label>

      {preview && <img className="vimg preview" src={preview} alt="önizleme" />}

      <div className="actionrow">
        <button className="btn primary" disabled={!file || uploading} onClick={() => onUpload(file)}>
          {uploading ? 'Yükleniyor ve analiz ediliyor…' : 'Fotoğrafı Yükle ve Teşhise Devam Et'}
        </button>
        <span className="hint">Demo görselleri: <code>data/images/</code></span>
      </div>
    </section>
  )
}

// --------------------------------------------------------------- kosullu akis (stepper)
export function FlowPanel({ state, threshold }) {
  const visionRan = state.vision_result != null
  const invRan = Array.isArray(state.inventory_result) && state.inventory_result.length > 0
  const conf = state.confidence ?? 0
  const steps = [
    ['Sensör Analizi', true, 'Anomali + güven skoru'],
    ['Görüntü Analizi', visionRan,
      visionRan ? `Güven ${fmt(conf)} < ${threshold}` : `Güven ${fmt(conf)} ≥ ${threshold} — atlandı`],
    ['Kök Neden (RAG)', true, 'docs MCP · manuel + geçmiş'],
    ['Stok / Tedarik', invRan, invRan ? 'Çözüm parça gerektiriyor' : 'Parça gerekmiyor — atlandı'],
    ['Aksiyon', true, 'workorder MCP · iş emri + atama'],
    ['Rapor', true, 'PDF üretimi'],
    ['Bildirim', true, 'Taslak → onayla gönder'],
  ]
  return (
    <ol className="stepper">
      {steps.map(([name, ran, note], i) => (
        <li key={name} className={ran ? 'ran' : 'skip'}>
          <span className="dot">{ran ? i + 1 : '–'}</span>
          <div className="stepbody">
            <div className="stepname">{name}
              <span className={`badge ${ran ? 'b-ok' : 'b-skip'}`}>{ran ? 'çalıştı' : 'atlandı'}</span>
            </div>
            <div className="stepnote">{note}</div>
          </div>
        </li>
      ))}
    </ol>
  )
}

// --------------------------------------------------------------- vision
export function VisionPanel({ state, runId }) {
  const vision = state.vision_result
  if (!vision) {
    return (
      <>
        <CardHead eyebrow="Multimodal" title="Görüntü Analizi" />
        <div className="skipnote">Atlandı — sensör güveni eşiğin üzerinde olduğu için fotoğraf gerekmedi.</div>
      </>
    )
  }
  return (
    <>
      <CardHead eyebrow="Multimodal · Vision" title="Görüntü Analizi" />
      <img className="vimg" src={api.imageUrl(runId)} alt="operatör fotoğrafı" />
      <div className="finding"><b>Bulgu:</b> {vision.finding}</div>
    </>
  )
}

// --------------------------------------------------------------- kok neden + RAG
export function RootCausePanel({ state }) {
  const rc = state.root_cause || {}
  const [open, setOpen] = useState(false)
  return (
    <section className="card">
      <CardHead eyebrow="Teşhis · RAG / docs MCP" title="Kök Neden Analizi" />
      <div className="kv">
        <div><dt>Birim</dt><dd>{rc.unit || '-'}</dd></div>
        <div><dt>Hata Kodu</dt><dd><code>{rc.fault_code || '-'}</code></dd></div>
        <div><dt>Öncelik</dt><dd><span className={`sev sev-${(rc.priority || '').toLowerCase()}`}>{rc.priority || '-'}</span></dd></div>
      </div>
      <div className="rcblock"><span className="rclabel">Kök Neden</span><p>{rc.cause || '-'}</p></div>
      <div className="rcblock"><span className="rclabel">Çözüm</span><p>{rc.solution || '-'}</p></div>
      {rc.explanation && (
        <div className="rcblock llm"><span className="rclabel">Mühendis Açıklaması (LLM)</span><p>{rc.explanation}</p></div>
      )}
      <button className="link" onClick={() => setOpen((o) => !o)}>
        {open ? '▾ RAG isabetlerini gizle' : '▸ RAG isabetlerini göster (lokal embedding)'}
      </button>
      {open && (
        <ul className="hits">
          {(state.rag_hits || []).map((h, i) => (
            <li key={i}><b>{h.title}</b> <span className="muted">skor {fmt(h.score, 3)} · <code>{h.source}</code></span></li>
          ))}
        </ul>
      )}
    </section>
  )
}

// --------------------------------------------------------------- stok + tedarik ONAY
export function InventoryPanel({ record, onApproved, setError }) {
  const state = record.state
  const inv = state.inventory_result || []
  const proc = state.procurement
  const [busy, setBusy] = useState(false)
  if (!inv.length) return null

  async function approve() {
    setBusy(true); setError(null)
    try {
      const res = await api.approveProcurement(record.run_id, 'operator')
      onApproved({ procurement_status: 'submitted', stateMerge: { procurement: res.procurement } })
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  const submitted = record.procurement_status === 'submitted'
  return (
    <section className="card">
      <CardHead eyebrow="Tedarik Zinciri · inventory MCP" title="Stok / Tedarik" />
      <table className="tbl">
        <thead><tr><th>Parça Kodu</th><th>Ad</th><th>Stok</th><th>Durum</th><th>Konum</th></tr></thead>
        <tbody>
          {inv.map((i, k) => (
            <tr key={k}>
              <td><code>{i.part_code}</code></td><td>{i.name}</td><td>{i.qty_on_hand}</td>
              <td><span className={`tag ${i.in_stock ? 't-ok' : 't-bad'}`}>{i.in_stock ? 'Stokta' : 'Yok (0)'}</span></td>
              <td>{i.location}</td>
            </tr>
          ))}
        </tbody>
      </table>

      {proc && (
        <div className={`approvebox ${submitted ? 'done' : ''}`}>
          {submitted ? (
            <div className="ab-row">
              <span className="ab-ic ok">✓</span>
              <div><b>Tedarik talebi onaylandı.</b>
                <p className="muted">{proc.po_id} · {proc.part_code} × {proc.qty} · ≈{proc.estimated_total_try} TL ·
                  ~{proc.estimated_lead_time_days} gün · onaylayan: {proc.approved_by}</p></div>
            </div>
          ) : (
            <>
              <div className="ab-row">
                <span className="ab-ic warn">!</span>
                <div><b>Taslak tedarik talebi — onay bekliyor</b>
                  <p className="muted">{proc.part_code} × {proc.qty} · ~{proc.estimated_lead_time_days} gün ·
                    ≈{proc.estimated_total_try} TL · otomatik sipariş verilmez</p></div>
              </div>
              <button className="btn ok" disabled={busy} onClick={approve}>
                {busy ? 'Onaylanıyor…' : '✓ Tedarik Talebini Onayla ve PO Aç'}
              </button>
            </>
          )}
        </div>
      )}
    </section>
  )
}

// --------------------------------------------------------------- is emri
export function WorkOrderPanel({ state }) {
  const wo = state.work_order || {}
  const who = (wo.assigned_to || {}).name || 'atanmadı'
  return (
    <section className="card">
      <CardHead eyebrow="Saha Operasyon · workorder MCP" title="İş Emri" />
      <div className="kv wide">
        <div><dt>İş Emri No</dt><dd><code>{wo.work_order_id || '-'}</code></dd></div>
        <div><dt>Durum</dt><dd><span className="tag t-ok">{wo.status || '-'}</span></dd></div>
        <div><dt>Öncelik</dt><dd><span className={`sev sev-${(wo.priority || '').toLowerCase()}`}>{wo.priority || '-'}</span></dd></div>
        <div><dt>Gereken Yetkinlik</dt><dd>{wo.required_skill || '-'}</dd></div>
        <div><dt>Atanan Teknisyen</dt><dd>{who}</dd></div>
        <div><dt>Tahmini Süre</dt><dd>{wo.estimated_minutes ?? '-'} dk</dd></div>
      </div>
    </section>
  )
}

// --------------------------------------------------------------- bildirim + GONDER ONAY
export function NotificationPanel({ record, smtp, onSent, setError }) {
  const notif = record.state.notifications || {}
  const email = notif.email || {}
  const slack = notif.slack || {}
  const [busy, setBusy] = useState(false)
  const sent = record.email_status === 'sent'

  async function send() {
    setBusy(true); setError(null)
    try {
      const res = await api.sendEmail(record.run_id, 'operator')
      onSent({ email_status: res.email_status, stateMerge: { notifications: { ...notif, email: res.email } } })
      if (res.email_status === 'not_configured') {
        setError('SMTP yapılandırılmadı — e-posta gönderilemedi. SMTP_HOST/USER/PASS ayarlayın.')
      }
    } catch (e) { setError(e.message) } finally { setBusy(false) }
  }

  return (
    <section className="card">
      <CardHead eyebrow="Bildirim · notification MCP"
        title={sent ? 'Bildirimler — E-posta Gönderildi' : 'Bildirimler — Taslak'} />

      <div className="msgcard email">
        <div className="msg-head">
          <span className="msg-ic">✉</span>
          <div>
            <div className="msg-to">{email.to}</div>
            <div className="msg-subj">{email.subject}</div>
          </div>
          <span className={`tag ${sent ? 't-ok' : 't-mute'}`}>{sent ? 'gönderildi' : 'taslak'}</span>
        </div>
        <pre className="msg-body">{email.body}</pre>
        {sent && email.message_id && <div className="msg-meta">ID: {email.message_id}</div>}
      </div>

      {!sent ? (
        <button className="btn primary" disabled={busy} onClick={send}>
          {busy ? 'Gönderiliyor…' : (smtp ? '✉ E-postayı Onayla ve Gönder' : '✉ Gönder (SMTP pasif → taslak kalır)')}
        </button>
      ) : (
        <p className="okline">✓ {email.note}</p>
      )}

      <div className="msgcard slack">
        <div className="msg-head">
          <span className="msg-ic slackic">#</span>
          <div><div className="msg-to">{slack.slack_channel}</div><div className="msg-subj">Slack taslağı</div></div>
          <span className="tag t-mute">gönderilmedi</span>
        </div>
        <pre className="msg-body">{slack.body}</pre>
      </div>
    </section>
  )
}

// --------------------------------------------------------------- log
export function LogPanel({ state }) {
  const [open, setOpen] = useState(false)
  return (
    <section className="card">
      <button className="link logtoggle" onClick={() => setOpen((o) => !o)}>
        {open ? '▾' : '▸'}  Çalışma Günlüğü — hangi ajan / hangi MCP aracı
      </button>
      {open && <pre className="log">{(state.log || []).join('\n')}</pre>}
    </section>
  )
}
