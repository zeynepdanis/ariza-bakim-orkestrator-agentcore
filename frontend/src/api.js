// Backend (FastAPI) ile konusan ince istemci. /api istekleri Vite proxy ile :8000'e gider.

async function jsonOrThrow(res) {
  if (!res.ok) {
    let detail
    try { detail = (await res.json()).detail } catch { detail = res.statusText }
    throw new Error(typeof detail === 'string' ? detail : JSON.stringify(detail))
  }
  return res.json()
}

export const api = {
  health: () => fetch('/api/health').then(jsonOrThrow),
  cases: () => fetch('/api/cases').then(jsonOrThrow),
  run: (caseKey, mode) =>
    fetch('/api/run', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ case: caseKey, mode }),
    }).then(jsonOrThrow),
  uploadImage: (runId, file) => {
    const fd = new FormData()
    fd.append('file', file)
    return fetch(`/api/runs/${runId}/upload-image`, { method: 'POST', body: fd }).then(jsonOrThrow)
  },
  approveProcurement: (runId, approver) =>
    fetch(`/api/runs/${runId}/procurement/approve`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approver }),
    }).then(jsonOrThrow),
  sendEmail: (runId, approver) =>
    fetch(`/api/runs/${runId}/notifications/send`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ approver }),
    }).then(jsonOrThrow),
  reportUrl: (runId) => `/api/runs/${runId}/report`,
  imageUrl: (runId) => `/api/runs/${runId}/image`,
}
