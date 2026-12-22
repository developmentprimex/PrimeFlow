import { test, expect, type Page } from "@playwright/test"
import { execFileSync } from "node:child_process"
import fs from "node:fs"
import path from "node:path"
import ts from "typescript"

const fixture = JSON.parse(fs.readFileSync(process.env.RECORDINGS_TEST_FIXTURE_FILE || path.resolve(__dirname, "../../../tmp/recorder-fixture.json"), "utf8"))
const source = (name: string) => ts.transpileModule(fs.readFileSync(path.resolve(__dirname, `../../src/lib/${name}.ts`), "utf8"), { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText
  .replace(/^export /gm, "")

async function login(page: Page) {
  await page.addInitScript(({ token, id }) => {
    localStorage.setItem("primex_access_token", token)
    localStorage.setItem("primex_user", JSON.stringify({ id, email: "owner@recorder.invalid", full_name: "owner", role: "STAFF", is_active: true }))
  }, fixture.owner)
  // Only unrelated app-shell data are stubbed. Capture, recording API, storage,
  // remux, playback authorization and HTTP Range all use the implementation.
  await page.route("http://127.0.0.1:8012/api/**", async route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname.startsWith("/api/meeting-recordings") || pathname === "/api/auth/me" || pathname === "/api/meetings") return route.continue()
    return route.fulfill({ json: pathname.includes("count") ? { count: 0 } : [] })
  })
  await page.goto("/meeting-recordings")
  await expect(page.getByRole("heading", { name: "Regjistrimet e takimeve", exact: true })).toBeVisible()
}

test("external session summary reviews transcript answers before saving", async ({ page }) => {
  await login(page)
  const day = "2025-12-08"
  const meeting = { id: "frg", title: "FRG review", meeting_type: "external" }
  const recordingId = "rec-frg"
  let note = { id: "note-logistics", meeting_id: meeting.id, occurrence_date: day, kind: "QUESTION",
    content: "Which logistics centers cover complaints?", answer: "Waiting for the list.",
    source: "MANUAL", updated_at: "2025-12-08T10:00:00Z", manual_status: "TODO", attachments: [], task_ids: [] }
  let requested = false
  await page.route("**/api/meeting-notes/**", async route => {
    const url = new URL(route.request().url())
    if (url.pathname.endsWith("/clients")) return route.fulfill({ json: [] })
    if (url.pathname.endsWith("/session-summary")) {
      if (route.request().method() === "POST") requested = true
      return route.fulfill({ json: { status: requested ? "READY" : "NONE", configured: true, has_transcript: true,
        partial: false, recordings: [{ id: recordingId, media_status: "READY", analysis_status: "READY" }],
        result: requested ? { topics: [], notes: [{ id: note.id, content: note.content, findings: [
          { topic: "Logistics centers", status: "PARTIAL", discussion: "The client discussed sending a list.",
            answer: "The client will send the list on Friday.", remaining: "Waiting for the list of centers.",
            evidence: [{ recording_id: recordingId, seconds: 120, quote: "We will send the list on Friday." }] },
        ] }] } : null,
      } })
    }
    if (url.pathname.endsWith("/notes")) return route.fulfill({ json: [note] })
    if (url.pathname.endsWith(`/${note.id}`)) {
      const body = route.request().postDataJSON()
      expect(body.expected_updated_at).toBe(note.updated_at)
      note = { ...note, answer: body.answer, updated_at: "2025-12-08T10:01:00Z" }
      return route.fulfill({ json: note })
    }
    return route.fulfill({ json: { meeting, kind: "EXTERNAL", today: day, note_page_id: null, note_pages: [],
      sessions: [{ date: day, status: "held", recordings: [
        { id: recordingId, title: "FRG recording", status: "READY", duration_seconds: 180, mime_type: "audio/webm" },
      ] }],
    } })
  })
  await page.goto(`/meetings/${meeting.id}?date=${day}`)
  await page.getByRole("button", { name: "Generate Session Summary" }).click()
  const panel = page.getByRole("region", { name: "Session Summary" })
  await expect(panel.getByRole("heading", { name: "Open points" })).toBeVisible()
  await expect(panel.getByText(/Which logistics centers cover complaints/)).toBeHidden()
  await panel.getByText("View all 1 question", { exact: true }).click()
  await panel.getByText(/Which logistics centers cover complaints/).click()
  await expect(panel.getByText("Open · Waiting for the list of centers.", { exact: true })).toBeVisible()
  await expect(panel.getByRole("link", { name: /00:02:00/ })).toHaveAttribute("href", `/meeting-recordings/${recordingId}?t=120`)
  await page.getByText("From transcript", { exact: true }).click()
  await expect(page.getByRole("cell").filter({ hasText: "From transcript" }).getByText("The client discussed sending a list.", { exact: true })).toHaveCount(0)
  await page.getByRole("button", { name: "Add to Answer" }).click()
  await expect(page.getByRole("textbox", { name: "Review answer" })).toHaveValue("Waiting for the list.\n\nThe client will send the list on Friday.")
  expect(note.answer).toBe("Waiting for the list.")
  await page.getByRole("button", { name: "Save Answer" }).click()
  await expect.poll(() => note.answer).toContain("will send the list on Friday")
})

test("video upload from meeting details preselects its meeting and session", async ({ page }) => {
  await login(page)
  const day = "2025-12-08"
  const meeting = { id: fixture.meeting_id, title: "FRG review", meeting_type: "external" }
  await page.route(`**/api/meeting-notes/meetings/${meeting.id}`, route => route.fulfill({ json: {
    meeting, today: day, kind: "EXTERNAL", note_page_id: null, note_pages: [],
    sessions: [{ date: day, status: "held", recordings: [] }],
  } }))
  await page.route(`**/api/meeting-notes/meetings/${meeting.id}/session-summary?*`, route => route.fulfill({ json: {
    status: "NONE", configured: true, has_transcript: false, recordings: [], result: null,
  } }))
  await page.goto(`/meetings/${meeting.id}?date=${day}`)
  await page.getByRole("link", { name: "Upload video" }).click()
  await expect(page.getByLabel("Skedari i videos (MP4 ose WebM)")).toBeVisible()
  await expect(page.getByLabel("Titulli", { exact: true })).toHaveValue("FRG review")
  await expect(page.getByLabel("Data e seancës")).toHaveValue(day)
})

test("an existing WebM uploads to history and uses the recording player and analysis panel", async ({ page }) => {
  const video = execFileSync(process.env.MEETING_RECORDINGS_FFMPEG || "ffmpeg", ["-nostdin", "-v", "error",
    "-f", "lavfi", "-i", "color=size=160x90:rate=10", "-f", "lavfi", "-i", "sine=frequency=440",
    "-t", "1.2", "-c:v", "libvpx", "-c:a", "libopus", "-f", "webm", "pipe:1"])
  await login(page)
  await page.getByRole("button", { name: "Ngarko video", exact: true }).click()
  await page.getByLabel("Skedari i videos (MP4 ose WebM)").setInputFiles({ name: "Takimi nga skedari.webm", mimeType: "video/webm", buffer: video })
  await expect(page.getByLabel("Titulli", { exact: true })).toHaveValue("Takimi nga skedari")
  const submit = page.getByRole("button", { name: "Fillo ngarkimin" })
  await expect(submit).toBeDisabled()
  await page.getByLabel("Kam autorizim për ta ngarkuar dhe ndarë këtë video në PrimeFlow.").check()
  await submit.click()
  await expect(page.getByText("Videoja u ruajt.", { exact: false })).toBeVisible()
  await expect(page.getByRole("row").filter({ hasText: "Takimi nga skedari" })).toContainText("Video e ngarkuar")
  await page.getByRole("link", { name: "Hap regjistrimin", exact: true }).click()
  await expect(page.getByText("Takimi nga skedari", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Shfaq videon", exact: true }).click()
  await expect.poll(() => page.locator("video").evaluate((element: HTMLVideoElement) => element.duration)).toBeGreaterThan(0)
  await expect(page.getByRole("button", { name: "Transkripto dhe përmblidh" })).toBeVisible()
  const download = await page.request.get((await page.getByRole("link", { name: "Shkarko regjistrimin" }).getAttribute("href"))!)
  expect(download.status()).toBe(200)
  expect(download.headers()["content-type"]).toContain("video/webm")
})

test("screen capture continues with slow uploads and yields playable video after manual stop", async ({ page, request, context }) => {
  await page.addInitScript(() => {
    const start = MediaRecorder.prototype.start
    MediaRecorder.prototype.start = function () { start.call(this, 250) }
  })
  await login(page)
  await page.getByLabel("Titulli", { exact: true }).fill("Chromium native capture verification")
  await page.getByLabel("Mikrofoni", { exact: true }).selectOption("none")
  await page.getByLabel("Konfirmoj se kam njoftuar", { exact: false }).check()
  await page.getByRole("button", { name: "Zgjidh ekranin", exact: true }).click()
  // Native fake display devices may omit system audio; only that case needs confirmation.
  await expect(page.getByRole("button", { name: "Pauzë", exact: true }).or(page.getByRole("button", { name: "Vazhdo pa audio sistemi", exact: true }))).toBeVisible()
  const continueWithoutAudio = page.getByRole("button", { name: "Vazhdo pa audio sistemi", exact: true })
  if (await continueWithoutAudio.isVisible()) await continueWithoutAudio.click()
  await expect(page.getByRole("button", { name: "Pauzë", exact: true })).toBeVisible()
  await context.setOffline(true)
  await expect(page.getByText(/0\/(1[2-9]|[2-9]\d) fragmente/)).toBeVisible()
  await expect(page.getByText(/Regjistrimi vazhdon\. Ngarkimi do të riprovohet/)).toBeVisible()
  await page.getByRole("button", { name: "Pauzë", exact: true }).click()
  await expect(page.getByRole("button", { name: "Vazhdo", exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Vazhdo", exact: true }).click()
  await context.setOffline(false)
  await expect(page.getByText(/([1-9]\d*)\/\d+ fragmente/)).toBeVisible()
  await page.getByRole("button", { name: "Ndalo", exact: true }).click()
  await expect(page.getByText("Serveri konfirmoi ruajtjen.", { exact: false })).toBeVisible()
  await page.getByRole("link", { name: "Hap regjistrimin", exact: true }).click()
  await page.getByRole("button", { name: "Shfaq videon", exact: true }).click()
  await expect(page.locator("video")).toBeVisible()
  await expect.poll(() => page.locator("video").evaluate((v: HTMLVideoElement) => Number.isFinite(v.duration) && v.duration > 0)).toBe(true)
  const id = new URL(page.url()).pathname.split("/").pop()!
  await page.reload()
  await page.getByRole("button", { name: "Shfaq videon", exact: true }).click()
  await expect(page.locator("video")).toBeVisible()
  await expect.poll(() => page.locator("video").evaluate((v: HTMLVideoElement) => v.readyState)).toBeGreaterThanOrEqual(1)
  const partial = await page.request.get(`/api/meeting-recordings/${id}/stream`, { headers: { Range: "bytes=0-31" } })
  expect(partial.status()).toBe(206); expect((await partial.body()).length).toBe(32)
  const denied = await request.get(`http://127.0.0.1:8012/api/meeting-recordings/${id}/stream`)
  expect(denied.status()).toBe(401)
  const download = await page.request.get(`/api/meeting-recordings/${id}/download`)
  expect(download.status()).toBe(200); expect(download.headers()["content-disposition"]).toContain("attachment")
  await page.screenshot({ path: "test-results/recording-detail.png", fullPage: true })
})

test("microphone-only recording falls back from screen capture and saves after reconnection", async ({ page, context }) => {
  await page.addInitScript(() => {
    Object.defineProperty(navigator.mediaDevices, "getDisplayMedia", { value: undefined })
  })
  await login(page)
  await expect(page.getByLabel("Lloji i regjistrimit")).toHaveValue("audio")
  await expect(page.getByRole("option", { name: "Ekran", exact: true })).toBeDisabled()
  await page.getByLabel("Titulli", { exact: true }).fill("Takim fizik")
  await page.getByLabel("Konfirmoj se kam njoftuar", { exact: false }).check()
  await context.setOffline(true)
  await page.getByRole("button", { name: "Nis regjistrimin audio" }).click()
  await expect(page.getByRole("button", { name: "Pauzë", exact: true })).toBeVisible()

  await expect(page.getByText(/0\/[1-9]\d* fragmente/)).toBeVisible()
  await page.getByRole("button", { name: "Ndalo", exact: true }).click()
  await expect(page.getByText("Ngarkimi do të riprovohet automatikisht.", { exact: true })).toBeVisible()
  await context.setOffline(false)
  await expect(page.getByText("Serveri konfirmoi ruajtjen.", { exact: false })).toBeVisible()

  await page.reload()
  await page.getByRole("link", { name: "Takim fizik", exact: true }).click()
  const audio = page.locator("audio")
  await expect(audio).toBeVisible()
  await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.duration)).toBeGreaterThan(0)
  await audio.evaluate((element: HTMLAudioElement) => element.play())
  await expect.poll(() => audio.evaluate((element: HTMLAudioElement) => element.currentTime)).toBeGreaterThan(0)
  await expect(page.locator("video")).toHaveCount(0)

  const downloadUrl = await page.getByRole("link", { name: "Shkarko regjistrimin" }).getAttribute("href")
  const download = await page.request.get(downloadUrl!)
  expect(download.status()).toBe(200)
  const mime = download.headers()["content-type"]
  expect(["audio/mp4", "audio/webm"]).toContain(mime)
  expect(download.headers()["content-disposition"]).toContain(mime === "audio/mp4" ? ".m4a" : ".webm")
})

test("local storage failure saves the available audio and labels it partial", async ({ page }) => {
  await page.addInitScript(() => {
    const start = MediaRecorder.prototype.start
    MediaRecorder.prototype.start = function () { start.call(this, 1000) }
    const add = IDBObjectStore.prototype.add
    let fragments = 0
    IDBObjectStore.prototype.add = function (value, key) {
      if (this.name === "chunks" && ++fragments === 4) throw new DOMException("Storage exhausted", "QuotaExceededError")
      return add.call(this, value, key)
    }
  })
  await login(page)
  await page.getByLabel("Lloji i regjistrimit").selectOption("audio")
  await page.getByLabel("Titulli", { exact: true }).fill("Audio e pjesshme")
  await page.getByLabel("Konfirmoj se kam njoftuar", { exact: false }).check()
  await page.getByRole("button", { name: "Nis regjistrimin audio" }).click()
  await expect(page.getByText("Serveri ruajti pjesën e disponueshme.", { exact: false })).toBeVisible()
  await expect(page.getByRole("row").filter({ hasText: "Audio e pjesshme" }).getByText("Pjesë e rikuperuar")).toBeVisible()
  await page.getByRole("link", { name: "Hap regjistrimin", exact: true }).click()
  await expect(page.getByText(/Pjesë e rikuperuar nga një regjistrim i ndërprerë/)).toBeVisible()
  await expect.poll(() => page.locator("audio").evaluate((element: HTMLAudioElement) => element.duration)).toBeGreaterThan(0)
})

test("real MediaRecorder mixes two synthetic audio sources and durable IndexedDB retries interrupted uploads", async ({ page }) => {
  await login(page)
  // No MediaRecorder or AudioContext mocks: synthetic sources let us measure
  // the real mixer without claiming that a Teams/OS loopback was verified.
  await page.addScriptTag({ content: source("recording-capture") + "\nwindow.RecordingCapture = RecordingCapture;" })
  await page.addScriptTag({ content: source("recording-outbox") + "\nwindow.IndexedRecordingOutbox=IndexedRecordingOutbox; window.RecordingUploader=RecordingUploader;" })
  const result = await page.evaluate(async ({ token, meetingId }) => {
    const globals = window as unknown as { RecordingCapture: new (events: object) => { prepare: (id: string, type: string) => Promise<void>; start: () => Promise<void>; stop: () => Promise<void>; info: { system: boolean; microphone: boolean } }; IndexedRecordingOutbox: new () => { create: (value: object) => Promise<void>; append: (id: string, blob: Blob) => Promise<void>; stop: (id: string) => Promise<void>; get: (id: string) => Promise<{ count: number; acknowledged: number }>; list: (id: string) => Promise<unknown[]> }; RecordingUploader: new (id: string, outbox: unknown, api: unknown, change: () => void, sleep: () => Promise<void>) => { pump: () => Promise<void>; complete: () => Promise<{ status: string; id: string }> } }
    const originalDisplay = navigator.mediaDevices.getDisplayMedia.bind(navigator.mediaDevices)
    const originalMic = navigator.mediaDevices.getUserMedia.bind(navigator.mediaDevices)
    const canvas = document.createElement("canvas"); canvas.width = 320; canvas.height = 180
    const ctx = canvas.getContext("2d")!
    const timer = setInterval(() => { ctx.fillStyle = `hsl(${Date.now() % 360},80%,50%)`; ctx.fillRect(0, 0, 320, 180) }, 50)
    const sound = new AudioContext(); await sound.resume()
    const makeSound = (frequency: number) => {
      const oscillator = sound.createOscillator(), destination = sound.createMediaStreamDestination()
      oscillator.frequency.value = frequency; oscillator.connect(destination); oscillator.start()
      return destination.stream
    }
    const display = canvas.captureStream(10), system = makeSound(440), mic = makeSound(880)
    display.addTrack(system.getAudioTracks()[0])
    Object.defineProperty(navigator.mediaDevices, "getDisplayMedia", { configurable: true, value: async () => display })
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", { configurable: true, value: async () => mic })
    const api = async (route: string, init: RequestInit = {}) => fetch("http://127.0.0.1:8012/api" + route, { ...init, headers: { ...Object.fromEntries(new Headers(init.headers)), Authorization: "Bearer " + token } })
    const created = await api("/meeting-recordings", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title: "Two synthetic audio inputs", meeting_id: meetingId, mime_type: "video/webm", capture_source_type: "browser", has_microphone_audio: true, has_system_audio: true, consent_acknowledged: true }) })
    const session = await created.json()
    if (!created.ok) throw new Error(JSON.stringify(session))
    const outbox = new globals.IndexedRecordingOutbox()
    await outbox.create({ id: session.id, userId: "synthetic-test", title: "Synthetic", count: 0, acknowledged: 0, bytes: 0, uploadedBytes: 0, stopped: false })
    let tail = Promise.resolve(), captureError = ""
    const capture = new globals.RecordingCapture({ change() {}, chunk(blob: Blob) { tail = tail.then(() => outbox.append(session.id, blob)) }, stopped() {}, error(error: Error) { captureError = error.message } })
    await capture.prepare("", "browser"); await capture.start()
    await new Promise(resolve => setTimeout(resolve, 5100))
    await capture.stop(); await tail; await outbox.stop(session.id)
    const before = await outbox.get(session.id)
    let attempts = 0
    const uploader = new globals.RecordingUploader(session.id, new globals.IndexedRecordingOutbox(), async (route: string, init: RequestInit) => {
      if (route.includes("/chunks/") && attempts++ === 0) return new Response(null, { status: 503 })
      return api(route, init)
    }, () => {}, async () => {})
    const saved = await uploader.complete()
    clearInterval(timer); await sound.close()
    Object.defineProperty(navigator.mediaDevices, "getDisplayMedia", { configurable: true, value: originalDisplay })
    Object.defineProperty(navigator.mediaDevices, "getUserMedia", { configurable: true, value: originalMic })
    return { saved, before, attempts, info: capture.info, captureError, pending: (await outbox.list("synthetic-test")).length }
  }, { token: fixture.owner.token, meetingId: fixture.meeting_id })
  expect(result.captureError).toBe(""); expect(result.info.system).toBe(true); expect(result.info.microphone).toBe(true)
  expect(result.before.count).toBeGreaterThanOrEqual(2); expect(result.before.acknowledged).toBe(0)
  expect(result.saved.status).toBe("READY"); expect(result.attempts).toBeGreaterThan(2); expect(result.pending).toBe(0)
  const media = await page.request.get(`http://127.0.0.1:8012/api/meeting-recordings/${result.saved.id}/download`, { headers: { Authorization: "Bearer " + fixture.owner.token } })
  expect(media.status()).toBe(200)
  await media.body().then(bytes => fs.writeFileSync(path.resolve(__dirname, "../../test-results/two-audio-inputs.webm"), bytes))
})

test("playback cookie rejects cross-origin writes and anonymous media requests", async ({ page }) => {
  await login(page)
  const id = fixture.meeting_id
  const response = await page.request.post(`/api/meeting-recordings/${id}/playback`, { headers: { Origin: "https://untrusted.invalid" }, data: { token: "x".repeat(60) } })
  expect(response.status()).toBe(403)
  expect((await page.request.get(`/api/meeting-recordings/${id}/stream`)).status()).toBe(401)
})

test("IndexedDB enforces fragment and pending-byte limits across outbox instances", async ({ page }) => {
  await login(page)
  await page.addScriptTag({ content: source("recording-outbox") + "\nwindow.IndexedRecordingOutbox=IndexedRecordingOutbox;" })
  const result = await page.evaluate(async () => {
    const globals = window as unknown as { IndexedRecordingOutbox: new () => { create: (m: object) => Promise<void>; append: (id: string, b: Blob) => Promise<void>; get: (id: string) => Promise<{ bytes: number; count: number }>; remove: (id: string) => Promise<void> } }
    const id = crypto.randomUUID(), outbox = new globals.IndexedRecordingOutbox()
    await outbox.create({ id, userId: "bounds-test", title: "Bounds", count: 0, acknowledged: 0, bytes: 0, uploadedBytes: 0, stopped: false })
    const fragment = new Blob([new Uint8Array(32 * 1024 * 1024)])
    let oversized = false, backlog = false
    try { await outbox.append(id, new Blob([fragment, "x"])) } catch { oversized = true }
    for (let n = 0; n < 16; n++) await outbox.append(id, fragment)
    try { await outbox.append(id, new Blob(["x"])) } catch { backlog = true }
    const durable = await new globals.IndexedRecordingOutbox().get(id)
    await outbox.remove(id)
    return { oversized, backlog, durable }
  })
  expect(result.oversized).toBe(true); expect(result.backlog).toBe(true)
  expect(result.durable.bytes).toBe(512 * 1024 * 1024); expect(result.durable.count).toBe(16)
})

test("another tab cannot start or abandon the active browser recording", async ({ page, context }) => {
  await login(page)
  await page.getByLabel("Titulli", { exact: true }).fill("Cross-tab capture guard")
  await page.getByLabel("Mikrofoni", { exact: true }).selectOption("none")
  await page.getByLabel("Konfirmoj se kam njoftuar", { exact: false }).check()
  await page.getByRole("button", { name: "Zgjidh ekranin", exact: true }).click()
  await expect(page.getByRole("button", { name: "Pauzë", exact: true }).or(page.getByRole("button", { name: "Vazhdo pa audio sistemi", exact: true }))).toBeVisible()
  const continueWithoutAudio = page.getByRole("button", { name: "Vazhdo pa audio sistemi", exact: true })
  if (await continueWithoutAudio.isVisible()) await continueWithoutAudio.click()
  await expect(page.getByRole("button", { name: "Pauzë", exact: true })).toBeVisible()
  await page.waitForTimeout(4200)
  const other = await context.newPage()
  await login(other)
  await other.getByLabel("Konfirmoj se kam njoftuar", { exact: false }).check()
  await other.getByRole("button", { name: "Zgjidh ekranin", exact: true }).click()
  await expect(other.getByText("Një skedë tjetër ka një regjistrim aktiv.", { exact: false })).toBeVisible()
  other.once("dialog", dialog => dialog.accept())
  await other.getByRole("button", { name: "Braktis", exact: true }).first().click()
  await expect(other.getByText("Një skedë tjetër ka një regjistrim aktiv.", { exact: false })).toBeVisible()
  await expect(page.getByRole("button", { name: "Pauzë", exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Ndalo", exact: true }).click()
  await expect(page.getByText("Serveri konfirmoi ruajtjen.", { exact: false })).toBeVisible()
  await other.close()
})
