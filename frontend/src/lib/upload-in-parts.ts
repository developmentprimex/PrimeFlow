/** Large files go to the server in parts: the gateway takes about 32 MB per request. */
type ApiFetch = (path: string, init?: RequestInit) => Promise<Response>

export const MAX_RETRIES = 8

const sleep = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))

/** Wait a little longer after each failed try. */
export const pause = (failures: number) => sleep(Math.min(2000 * failures, 15000))

export async function responseDetail(response: Response, fallback: string) {
  const body = await response.json().catch(() => null)
  return typeof body?.detail === "string" ? body.detail : fallback
}

/** A status worth trying again: the connection, the server or the gateway was busy. */
export function retryable(response: Response | null) {
  return !response || response.status >= 500 || [408, 429].includes(response.status)
}

/** Send file to url in parts of chunk bytes (PUT url?offset=N); a lost answer resumes from what the server holds. */
export async function sendParts({ apiFetch, url, file, chunk, onProgress, stopped }: {
  apiFetch: ApiFetch
  url: string
  file: File
  chunk: number
  onProgress?: (sent: number) => void
  stopped?: () => boolean
}) {
  let offset = 0
  let failures = 0
  while (offset < file.size) {
    if (stopped?.()) throw new Error("U ndal.")
    const response = await apiFetch(`${url}?offset=${offset}`, {
      method: "PUT", headers: { "Content-Type": "application/octet-stream" },
      body: file.slice(offset, Math.min(offset + chunk, file.size)),
    }).catch(() => null)
    const body = response ? await response.clone().json().catch(() => null) : null
    if (response && (response.ok || response.status === 409) && typeof body?.received === "number") {
      // 409: the server already holds more (a lost answer); continue from what it has.
      offset = body.received
      failures = 0
      onProgress?.(offset)
      continue
    }
    if (!retryable(response)) throw new Error(await responseDetail(response!, "Pjesa e skedarit nuk u pranua."))
    failures += 1
    if (failures > MAX_RETRIES) throw new Error("Lidhja u ndërpre disa herë. Provo përsëri.")
    await pause(failures)
  }
}
