"use client"

import { useEffect, useRef, useState } from "react"
import { CheckCircle2, Film, Upload } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

export const VIDEO_EXTENSIONS = [".mp4", ".mov", ".m4v", ".webm", ".avi", ".mkv", ".wmv", ".mpg", ".mpeg"]
const MAX_VIDEO_BYTES = 8 * 1024 ** 3
const TRAINING_FOLDER = "04_TRAJNIME"
const VIDEO_FOLDER = "VIDEO"
const MAX_RETRIES = 8

export function isVideo(name: string) {
  const lower = name.toLowerCase()
  return VIDEO_EXTENSIONS.some((extension) => lower.endsWith(extension))
}

/** PX, the project or the department that a folder belongs to. */
function unitOf(path: string) {
  const parts = path.split("/")
  return parts.slice(0, parts[0] === "00_PX_BASICS" ? 1 : 2).join("/")
}

/** Videos of a unit go to its training folder, in VIDEO, unless the user is already inside training. */
export function suggestedVideoFolder(path: string) {
  const training = `${unitOf(path)}/${TRAINING_FOLDER}`
  return path.toLowerCase().startsWith(training.toLowerCase()) ? path : `${training}/${VIDEO_FOLDER}`
}

function formatSize(bytes: number) {
  if (bytes >= 1024 ** 3) return `${(bytes / 1024 ** 3).toFixed(1)} GB`
  if (bytes >= 1024 ** 2) return `${(bytes / 1024 ** 2).toFixed(1)} MB`
  return `${Math.max(1, Math.round(bytes / 1024))} KB`
}

const sleep = (ms: number) => new Promise((resolve) => window.setTimeout(resolve, ms))

type Row = { file: File; sent: number; status: "waiting" | "sending" | "done" | "error"; error?: string }

/** Closing reports the folder that received at least one video, so the caller can open it. */
export function VideoUpload({ files, path, structurePath, onClose }: {
  files: File[]; path: string; structurePath: string; onClose: (saved: string | null) => void
}) {
  const { apiFetch } = useAuth()
  const suggested = suggestedVideoFolder(path)
  const [target, setTarget] = useState(suggested)
  const [rows, setRows] = useState<Row[]>(() => files.map((file) => ({
    file, sent: 0,
    status: file.size > MAX_VIDEO_BYTES || !file.size ? "error" : "waiting",
    error: file.size > MAX_VIDEO_BYTES ? "Kalon kufirin prej 8 GB." : !file.size ? "Skedari është bosh." : undefined,
  })))
  const [running, setRunning] = useState(false)
  const [finished, setFinished] = useState<string | null>(null)
  const [error, setError] = useState("")
  const stopped = useRef(false)

  useEffect(() => {
    if (!running) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [running])

  const update = (index: number, change: Partial<Row>) =>
    setRows((current) => current.map((row, i) => (i === index ? { ...row, ...change } : row)))

  async function detail(response: Response, fallback: string) {
    const body = await response.json().catch(() => null)
    return typeof body?.detail === "string" ? body.detail : fallback
  }

  async function folders(folder: string): Promise<string[] | null> {
    const response = await apiFetch(`${structurePath}/files?${new URLSearchParams({ path: folder })}`, { cache: "no-store" })
    if (response.status === 404) return null
    if (!response.ok) throw new Error("Dosja nuk u lexua.")
    return ((await response.json()).folders ?? []) as string[]
  }

  async function createFolder(parent: string, name: string) {
    const response = await apiFetch(`${structurePath}/folders`, {
      method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ path: parent, name }),
    })
    if (!response.ok && response.status !== 409) throw new Error(await detail(response, `Dosja ${name} nuk u krijua.`))
  }

  /** Make sure unit/04_TRAJNIME/VIDEO exists and return its real path. */
  async function prepareFolder(folder: string) {
    if (folder !== suggested || folder === path) return folder
    const parent = folder.slice(0, folder.lastIndexOf("/"))
    const name = folder.slice(folder.lastIndexOf("/") + 1)
    let siblings = await folders(parent)
    if (siblings === null) {
      await createFolder(parent.slice(0, parent.lastIndexOf("/")), parent.slice(parent.lastIndexOf("/") + 1))
      siblings = await folders(parent) ?? []
    }
    const existing = siblings.find((item) => item.toLowerCase() === name.toLowerCase())
    if (existing) return `${parent}/${existing}`
    await createFolder(parent, name)
    return folder
  }

  async function sendVideo(index: number, file: File, folder: string) {
    const start = await apiFetch(`${structurePath}/videos`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ path: folder, name: file.name, size: file.size }),
    })
    if (!start.ok) throw new Error(await detail(start, "Ngarkimi nuk filloi."))
    const { id, chunk_size: chunk } = await start.json() as { id: string; chunk_size: number }
    const url = `${structurePath}/videos/${id}`
    try {
      let offset = 0
      let failures = 0
      const retry = async (message: string) => {
        failures += 1
        if (failures > MAX_RETRIES) throw new Error(message)
        await sleep(Math.min(2000 * failures, 15000))
      }
      while (offset < file.size) {
        if (stopped.current) throw new Error("U ndal.")
        const response = await apiFetch(`${url}?offset=${offset}`, {
          method: "PUT", headers: { "Content-Type": "application/octet-stream" },
          body: file.slice(offset, Math.min(offset + chunk, file.size)),
        }).catch(() => null)
        const body = response ? await response.clone().json().catch(() => null) : null
        if (response && (response.ok || response.status === 409) && typeof body?.received === "number") {
          // 409: the server already holds more (a lost answer); continue from what it has.
          offset = body.received
          failures = 0
          update(index, { sent: offset })
          continue
        }
        if (response && response.status < 500 && ![408, 429].includes(response.status)) {
          throw new Error(await detail(response, "Pjesa e videos nuk u pranua."))
        }
        await retry("Lidhja u ndërpre disa herë. Provo përsëri.")
      }
      for (let attempt = 0; ; attempt += 1) {
        const done = await apiFetch(`${url}/finish`, { method: "POST" }).catch(() => null)
        if (done?.ok) return
        // After a lost answer the upload may already be saved; then it is no longer open.
        if (done?.status === 404 && attempt > 0) return
        if (done && done.status < 500) throw new Error(await detail(done, "Videoja nuk u ruajt."))
        await retry("Videoja nuk u ruajt. Provo përsëri.")
      }
    } catch (failure) {
      void apiFetch(url, { method: "DELETE" }).catch(() => null)
      throw failure
    }
  }

  async function start() {
    stopped.current = false
    setRunning(true)
    setError("")
    let folder: string
    try {
      folder = await prepareFolder(target)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Dosja nuk u përgatit.")
      setRunning(false)
      return
    }
    let saved = 0
    for (const [index, row] of rows.entries()) {
      if (row.status === "done" || (row.status === "error" && row.file.size > MAX_VIDEO_BYTES) || !row.file.size) continue
      if (stopped.current) break
      update(index, { status: "sending", sent: 0, error: undefined })
      try {
        await sendVideo(index, row.file, folder)
        update(index, { status: "done", sent: row.file.size })
        saved += 1
      } catch (failure) {
        update(index, { status: "error", error: failure instanceof Error ? failure.message : "Videoja nuk u ruajt." })
      }
    }
    setRunning(false)
    if (saved) setFinished(folder)
  }

  const pending = rows.filter((row) => row.status === "waiting" || (row.status === "error" && row.file.size && row.file.size <= MAX_VIDEO_BYTES)).length
  const choices = suggested === path ? [path] : [suggested, path]

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !running) onClose(finished) }}>
      <DialogContent className="max-w-2xl">
        <DialogHeader>
          <DialogTitle>Ngarko video</DialogTitle>
          <DialogDescription>
            Videot ruhen ashtu siç janë: pa transkript dhe pa ndryshime. Deri në 8 GB secila.
          </DialogDescription>
        </DialogHeader>
        <fieldset className="space-y-2" disabled={running || Boolean(finished)}>
          <legend className="mb-1 text-sm font-medium">Ku të ruhen?</legend>
          {choices.map((choice) => (
            <label key={choice} className={cn("flex cursor-pointer items-start gap-2 rounded-md border p-2 text-sm",
              target === choice && "border-primary bg-primary/5")}>
              <input type="radio" name="video-folder" className="mt-1" checked={target === choice} onChange={() => setTarget(choice)} />
              <span className="min-w-0">
                <span className="block break-all font-mono text-xs">{choice}</span>
                <span className="block text-xs text-muted-foreground">
                  {choice === suggested
                    ? `Propozim: te trajnimet${choice.endsWith(`/${VIDEO_FOLDER}`) ? "; dosja VIDEO krijohet nëse mungon" : ""}`
                    : "Dosja që ke hapur"}
                </span>
              </span>
            </label>
          ))}
        </fieldset>
        <ul className="max-h-72 divide-y overflow-y-auto rounded-md border">
          {rows.map((row) => (
            <li key={`${row.file.name}-${row.file.size}-${row.file.lastModified}`} className="space-y-1 px-3 py-2">
              <div className="flex items-center gap-2 text-sm">
                {row.status === "done"
                  ? <CheckCircle2 className="size-4 shrink-0 text-emerald-600" aria-hidden />
                  : <Film className="size-4 shrink-0 text-muted-foreground" aria-hidden />}
                <span className="min-w-0 flex-1 break-all">{row.file.name}</span>
                <span className="shrink-0 text-xs tabular-nums text-muted-foreground">
                  {row.status === "sending" ? `${formatSize(row.sent)} / ` : ""}{formatSize(row.file.size)}
                </span>
              </div>
              {(row.status === "sending" || row.status === "done") && (
                <div className="h-1.5 overflow-hidden rounded bg-muted" role="progressbar" aria-label={row.file.name}
                  aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round((row.sent / row.file.size) * 100)}>
                  <div className="h-full bg-primary transition-all" style={{ width: `${(row.sent / row.file.size) * 100}%` }} />
                </div>
              )}
              {row.error && <p role="alert" className="text-xs text-destructive">{row.error}</p>}
            </li>
          ))}
        </ul>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {running && <p role="status" className="text-xs text-muted-foreground">Mos e mbyll faqen derisa të përfundojë ngarkimi.</p>}
        {finished && <p role="status" className="break-all text-sm">U ruajt te {finished}.</p>}
        <div className="flex justify-end gap-2">
          {running
            ? <Button type="button" variant="outline" onClick={() => { stopped.current = true }}>Ndalo</Button>
            : <Button type="button" variant="outline" onClick={() => onClose(finished)}>{finished ? "Mbyll" : "Anulo"}</Button>}
          {(!finished || pending > 0) && (
            <Button type="button" disabled={running || !pending} onClick={() => void start()}>
              <Upload /> {running ? "Po ngarkohet…" : `Ngarko (${pending})`}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
