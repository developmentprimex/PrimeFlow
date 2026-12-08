"use client"

import Link from "next/link"
import { useEffect, useRef, useState } from "react"
import { AlertTriangle, CheckCircle2, FileText, Loader2, RotateCcw, Send, Sparkles, Upload, X } from "lucide-react"

import { DocTypeBadge } from "@/components/knowledge/knowledge-name"
import { isVideo } from "@/components/knowledge/knowledge-video-upload"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAuth } from "@/lib/auth"
import { DOC_TYPES, docType, knowledgeFolder, type DocTypeCode } from "@/lib/knowledge-doc-types"
import { MAX_RETRIES, pause, responseDetail, retryable, sendParts } from "@/lib/upload-in-parts"

const originalsPath = "/knowledge/intake/originals"
const maxFiles = 50
const megabyte = 1024 * 1024
const maxFileSize = 8 * 1024 * megabyte
// Above this a file goes in parts: the gateway takes about 32 MB per request.
const partsFrom = 25 * megabyte
const accepted = [".pdf", ".docx", ".xlsx", ".xlsm", ".pptx", ".txt", ".md", ".csv"]
const selectClass = "border-input bg-background focus-visible:ring-ring/50 h-9 w-full rounded-md border px-3 text-sm shadow-xs focus-visible:ring-[3px] focus-visible:outline-none"

type Staged = {
  draft_id: string
  name: string
  title: string
  size: number
  text_chars: number
  suggested_type: DocTypeCode | null
  suggestion_reason: string | null
  warnings: string[]
}
type Row = {
  key: string
  file: File
  state: "waiting" | "uploading" | "ready" | "failed" | "sending" | "sent"
  sent?: number
  staged?: Staged
  title: string
  type: DocTypeCode | ""
  error?: string
}
type SubmitResult = { results: { draft_id: string; ok: boolean; error?: string; status_code?: number }[] }

const submitErrors: Record<number, string> = {
  404: "skedari nuk gjendet më (ruhet 3 ditë pa u dërguar). Hiqe dhe ngarkoje përsëri.",
  422: "kontrollo llojin dhe titullin.",
}

const errorsByStatus: Record<number, string> = {
  401: "Sesioni ka skaduar. Hyr përsëri në PrimeFlow.",
  403: "Llogaria jote nuk ka qasje në këtë projekt.",
  413: "Skedari është bosh ose më i madh se 8 GB.",
  429: "Ka shumë kërkesa. Provo përsëri pas pak.",
  503: "Shërbimi i Knowledge PX nuk është i disponueshëm. Provo përsëri pas pak.",
}

async function readJson<T>(request: Promise<Response>, fallback: string): Promise<{ ok: true; value: T } | { ok: false; error: string }> {
  try {
    const response = await request
    const body = await response.json().catch(() => null)
    if (response.ok && body) return { ok: true, value: body as T }
    const detail = typeof body?.detail === "string" ? body.detail : null
    return { ok: false, error: detail || errorsByStatus[response.status] || fallback }
  } catch {
    return { ok: false, error: "Lidhja me shërbimin dështoi. Provo përsëri." }
  }
}

function prettySize(bytes: number) {
  const size = bytes / 1024
  if (size >= 1024 * 1024) return `${(size / 1024 / 1024).toFixed(1)} GB`
  return size < 1024 ? `${Math.max(1, Math.round(size))} KB` : `${(size / 1024).toFixed(1)} MB`
}

function fileProblem(file: File) {
  const name = file.name.toLowerCase()
  if (isVideo(name)) return "Videot ngarkohen te Dosjet e serverit → Shto video, pa transkript dhe pa ndryshime."
  if (!accepted.some((extension) => name.endsWith(extension))) return "Ky lloj skedari nuk pranohet."
  if (file.size === 0) return "Skedari është bosh."
  if (file.size > maxFileSize) return "Skedari është më i madh se 8 GB."
  return ""
}

function StateBadge({ row }: { row: Row }) {
  if (row.state === "waiting") return <Badge variant="outline">Në radhë</Badge>
  if (row.state === "uploading") {
    const percent = row.file.size > partsFrom && row.sent !== undefined ? ` ${Math.floor((row.sent / row.file.size) * 100)}%` : ""
    return <Badge variant="outline"><Loader2 className="size-3 animate-spin" aria-hidden="true" />Po ngarkohet{percent}</Badge>
  }
  if (row.state === "sending") return <Badge variant="outline"><Loader2 className="size-3 animate-spin" aria-hidden="true" />Po dërgohet</Badge>
  if (row.state === "sent") return <Badge className="bg-emerald-600 text-white"><CheckCircle2 className="size-3" aria-hidden="true" />U dërgua</Badge>
  if (row.state === "failed") return <Badge variant="destructive">Gabim</Badge>
  return <Badge variant="outline">Gati</Badge>
}

/** Many original files at once: each is kept exactly as it is and goes for approval as its own proposal. */
export function BulkUpload() {
  const { apiFetch } = useAuth()
  const [projects, setProjects] = useState<string[]>()
  const [projectsError, setProjectsError] = useState("")
  const [project, setProject] = useState("")
  const [rows, setRows] = useState<Row[]>([])
  const [notice, setNotice] = useState("")
  const [sending, setSending] = useState(false)
  const [dragging, setDragging] = useState(false)
  // Files go up one at a time, so a slow file never blocks the page and each one gets its own result.
  const queue = useRef<{ key: string; file: File; project: string }[]>([])
  const running = useRef(false)
  const removed = useRef(new Set<string>())

  useEffect(() => {
    const controller = new AbortController()
    void readJson<{ projects: string[] }>(apiFetch("/knowledge/intake/projects", { cache: "no-store", signal: controller.signal }),
      "Projektet nuk u ngarkuan.").then((result) => {
      if (controller.signal.aborted) return
      if (result.ok) setProjects(result.value.projects)
      else setProjectsError(result.error)
    })
    return () => controller.abort()
  }, [apiFetch])

  function update(key: string, change: Partial<Row>) {
    setRows((current) => current.map((row) => row.key === key ? { ...row, ...change } : row))
  }

  const uploading = rows.some((row) => row.state === "uploading")
  useEffect(() => {
    if (!uploading) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault() }
    window.addEventListener("beforeunload", warn)
    return () => window.removeEventListener("beforeunload", warn)
  }, [uploading])

  /** A large file goes in parts; the server then reads it like a single upload. Removing the row stops it. */
  async function stageInParts(key: string, file: File, projectId: string): Promise<{ ok: true; value: Staged } | { ok: false; error: string }> {
    const start = await readJson<{ id: string; chunk_size: number }>(apiFetch(`${originalsPath}/uploads`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ project_id: projectId, name: file.name, size: file.size }),
    }), "Ngarkimi nuk filloi.")
    if (!start.ok) return start
    const url = `${originalsPath}/uploads/${start.value.id}`
    try {
      await sendParts({ apiFetch, url, file, chunk: start.value.chunk_size, onProgress: (sent) => update(key, { sent }),
        stopped: () => removed.current.has(key) })
      for (let failures = 0, waits = 0; ;) {
        const response = await apiFetch(`${url}/finish`, { method: "POST" }).catch(() => null)
        if (response?.ok) return { ok: true, value: await response.json() as Staged }
        if (response?.status === 425 && waits < 400) {
          // The server is still reading the file (a large PDF can take a while).
          waits += 1
          await pause(2)
          continue
        }
        if (!retryable(response)) return { ok: false, error: await responseDetail(response!, "Skedari nuk u ruajt.") }
        failures += 1
        if (failures > MAX_RETRIES) return { ok: false, error: "Skedari nuk u ruajt. Provo përsëri." }
        await pause(failures)
      }
    } catch (failure) {
      void apiFetch(url, { method: "DELETE" }).catch(() => null)
      return { ok: false, error: failure instanceof Error ? failure.message : "Skedari nuk u ngarkua." }
    }
  }

  async function upload() {
    if (running.current) return
    running.current = true
    while (queue.current.length) {
      const next = queue.current.shift()!
      if (removed.current.has(next.key)) continue
      update(next.key, { state: "uploading", sent: 0, error: undefined })
      let result: { ok: true; value: Staged } | { ok: false; error: string }
      if (next.file.size > partsFrom) {
        result = await stageInParts(next.key, next.file, next.project)
      } else {
        const form = new FormData()
        form.set("project_id", next.project)
        form.set("file", next.file)
        result = await readJson<Staged>(apiFetch(`${originalsPath}/stage`, { method: "POST", body: form }), "Skedari nuk u ngarkua.")
      }
      if (removed.current.has(next.key)) continue
      if (result.ok) {
        const staged = result.value
        const suggested = docType(staged.suggested_type) ? staged.suggested_type : null
        update(next.key, { state: "ready", staged, title: staged.title, type: suggested ?? "" })
      } else {
        update(next.key, { state: "failed", error: result.error })
      }
    }
    running.current = false
  }

  function enqueue(items: Row[]) {
    queue.current.push(...items.map((row) => ({ key: row.key, file: row.file, project })))
    void upload()
  }

  function remove(key: string) {
    removed.current.add(key)
    setRows((current) => current.filter((item) => item.key !== key))
  }

  function addFiles(selected: File[]) {
    setNotice("")
    if (!selected.length) return
    const room = maxFiles - rows.filter((row) => row.state !== "sent").length
    if (selected.length > room) setNotice(`Mund të ngarkosh deri në ${maxFiles} skedarë njëherësh. U shtuan vetëm ${Math.max(room, 0)} të parët.`)
    const added = selected.slice(0, Math.max(room, 0)).map((file, index): Row => {
      const problem = fileProblem(file)
      return { key: `${Date.now()}-${index}-${file.name}`, file, title: "", type: "", state: problem ? "failed" : "waiting", error: problem || undefined }
    })
    setRows((current) => [...current.filter((row) => row.state !== "sent"), ...added])
    enqueue(added.filter((row) => row.state === "waiting"))
  }

  const ready = rows.filter((row) => row.state === "ready")
  const busy = rows.some((row) => row.state === "waiting" || row.state === "uploading")
  const incomplete = ready.filter((row) => !row.type || !row.title.trim())
  const sent = rows.filter((row) => row.state === "sent").length

  async function sendAll() {
    if (sending || !ready.length) return
    if (incomplete.length) {
      setNotice("Zgjidh llojin dhe shkruaj titullin për çdo skedar.")
      return
    }
    setNotice("")
    setSending(true)
    const batch = ready.map((row) => ({ key: row.key, draft_id: row.staged!.draft_id, title: row.title.trim(), doc_type: row.type }))
    setRows((current) => current.map((row) => batch.some((item) => item.key === row.key) ? { ...row, state: "sending", error: undefined } : row))
    const result = await readJson<SubmitResult>(apiFetch(`${originalsPath}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ items: batch.map(({ draft_id, title, doc_type }) => ({ draft_id, title, doc_type })) }),
    }), "Skedarët nuk u dërguan. Provo përsëri.")
    setSending(false)
    if (!result.ok) {
      setRows((current) => current.map((row) => row.state === "sending" ? { ...row, state: "ready" } : row))
      setNotice(result.error)
      return
    }
    const outcome = new Map(result.value.results.map((item) => [item.draft_id.replaceAll("-", ""), item]))
    setRows((current) => current.map((row) => {
      if (row.state !== "sending") return row
      const item = outcome.get(row.staged!.draft_id.replaceAll("-", ""))
      // A file that was not sent stays ready, with the reason, so it can be corrected and sent again.
      return item?.ok ? { ...row, state: "sent", error: undefined }
        : { ...row, state: "ready", error: `Nuk u dërgua: ${submitErrors[item?.status_code ?? 0] || "provo përsëri."}` }
    }))
  }

  if (projectsError) return <p role="alert" className="rounded-lg border p-4 text-sm">{projectsError}</p>
  if (!projects) return <p role="status" className="text-sm text-muted-foreground">Po ngarkohen projektet…</p>
  if (!projects.length) return <p className="rounded-lg border p-4 text-sm">Llogaria jote nuk ka ende projekte ku mund të propozosh knowledge.</p>

  return (
    <Card>
      <CardHeader>
        <h2 className="font-semibold">Ngarkim masiv</h2>
        <CardDescription>
          Ngarko deri në {maxFiles} dokumente njëherësh. Asnjë skedar nuk ndryshohet: pas miratimit, secili publikohet ashtu siç është,
          me ID-në e vet, te dosja e llojit që zgjedh. AI vetëm sugjeron llojin dhe lexon tekstin që Claude dhe ChatGPT ta gjejnë.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-5">
        <div className="space-y-2">
          <Label htmlFor="bulk-project">Projekti</Label>
          <select id="bulk-project" className={`${selectClass} sm:max-w-xs`} value={project} disabled={rows.some((row) => row.state !== "sent" && row.state !== "failed")}
            onChange={(event) => setProject(event.target.value)}>
            <option value="">Zgjidh projektin</option>
            {projects.map((id) => <option key={id} value={id}>{id === "PX_GLOBAL" ? "PX (për të gjithë)" : id}</option>)}
          </select>
          {rows.some((row) => row.state !== "sent" && row.state !== "failed") ? (
            <p className="text-xs text-muted-foreground">Projekti ndryshohet pasi të dërgohen ose të hiqen skedarët e listës.</p>
          ) : null}
        </div>

        <label htmlFor="bulk-files"
          className={`flex cursor-pointer flex-col items-center gap-2 rounded-lg border-2 border-dashed p-6 text-center text-sm ${dragging ? "border-primary bg-muted" : "border-muted-foreground/30"} ${project ? "" : "pointer-events-none opacity-50"}`}
          onDragOver={(event) => { event.preventDefault(); setDragging(true) }}
          onDragLeave={() => setDragging(false)}
          onDrop={(event) => { event.preventDefault(); setDragging(false); if (project) addFiles(Array.from(event.dataTransfer.files)) }}>
          <Upload className="size-6 text-muted-foreground" aria-hidden="true" />
          <span className="font-medium">{project ? "Tërhiq skedarët këtu ose kliko për t'i zgjedhur" : "Zgjidh fillimisht projektin"}</span>
          <span className="text-xs text-muted-foreground">PDF, Word, Excel, PowerPoint, TXT, MD ose CSV, të çdo madhësie (deri në 8 GB secili).</span>
          <Input id="bulk-files" type="file" multiple accept={accepted.join(",")} className="sr-only" disabled={!project}
            onChange={(event) => { addFiles(Array.from(event.currentTarget.files ?? [])); event.currentTarget.value = "" }} />
        </label>

        {notice ? <p role="alert" className="text-sm text-destructive wrap-anywhere">{notice}</p> : null}

        {rows.length ? (
          <ul className="space-y-3" aria-label="Skedarët për ngarkim">
            {rows.map((row) => (
              <li key={row.key} className="space-y-3 rounded-lg border p-3">
                <div className="flex items-start gap-2">
                  <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                  <div className="min-w-0 flex-1">
                    <p className="text-sm font-medium wrap-anywhere">{row.file.name}</p>
                    <p className="text-xs text-muted-foreground">{prettySize(row.file.size)}</p>
                  </div>
                  <StateBadge row={row} />
                  {row.state !== "sending" && row.state !== "sent" ? (
                    <Button size="icon-sm" variant="ghost" type="button" aria-label={`Hiq ${row.file.name}`}
                      onClick={() => remove(row.key)}><X /></Button>
                  ) : null}
                </div>
                {row.error ? (
                  <div className="flex flex-wrap items-center gap-2 text-sm text-destructive">
                    <span className="wrap-anywhere">{row.error}</span>
                    {!fileProblem(row.file) && !row.staged ? (
                      <Button size="sm" variant="outline" type="button" onClick={() => {
                        update(row.key, { state: "waiting", error: undefined })
                        enqueue([row])
                      }}>
                        <RotateCcw />Provo përsëri
                      </Button>
                    ) : null}
                  </div>
                ) : null}
                {row.staged && row.state !== "sent" ? (
                  <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_14rem]">
                    <div className="space-y-1">
                      <Label htmlFor={`title-${row.key}`} className="text-xs">Titulli</Label>
                      <Input id={`title-${row.key}`} value={row.title} maxLength={160} disabled={row.state === "sending"}
                        onChange={(event) => update(row.key, { title: event.target.value })} />
                    </div>
                    <div className="space-y-1">
                      <Label htmlFor={`type-${row.key}`} className="text-xs">Lloji</Label>
                      <select id={`type-${row.key}`} className={selectClass} value={row.type} disabled={row.state === "sending"}
                        onChange={(event) => update(row.key, { type: event.target.value as DocTypeCode | "" })}>
                        <option value="">Zgjidh llojin</option>
                        {DOC_TYPES.map((type) => <option key={type.code} value={type.code}>{type.code} · {type.name}</option>)}
                      </select>
                    </div>
                    {row.staged.suggested_type && docType(row.staged.suggested_type) ? (
                      <p className="flex items-start gap-1.5 text-xs text-muted-foreground sm:col-span-2">
                        <Sparkles className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
                        <span>AI sugjeron <DocTypeBadge code={row.staged.suggested_type} className="mx-0.5" />
                          {docType(row.staged.suggested_type)?.name}{row.staged.suggestion_reason ? `: ${row.staged.suggestion_reason}` : ""}</span>
                      </p>
                    ) : null}
                    {row.type ? (
                      <p className="text-xs text-muted-foreground sm:col-span-2">
                        Pas miratimit: <span className="font-mono wrap-anywhere">{knowledgeFolder(project, row.type)}</span>
                      </p>
                    ) : null}
                    {row.staged.warnings.length ? (
                      <ul className="space-y-1 rounded-md border border-amber-200 bg-amber-50 p-2 text-xs text-amber-950 sm:col-span-2 dark:border-amber-900 dark:bg-amber-950/40 dark:text-amber-100">
                        {row.staged.warnings.map((warning, index) => (
                          <li key={index} className="flex gap-1.5"><AlertTriangle className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />{warning}</li>
                        ))}
                      </ul>
                    ) : null}
                  </div>
                ) : null}
              </li>
            ))}
          </ul>
        ) : null}

        {rows.length ? (
          <div className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
            <p className="text-sm text-muted-foreground" role="status">
              {busy ? "Po ngarkohen skedarët…" : `${ready.length} gati për dërgim`}
              {incomplete.length ? ` · ${incomplete.length} pa lloj ose titull` : ""}
              {sent ? ` · ${sent} u dërguan` : ""}
            </p>
            <Button type="button" disabled={sending || !ready.length || incomplete.length > 0} onClick={() => void sendAll()}>
              {sending ? <Loader2 className="animate-spin" /> : <Send />}Dërgo për miratim ({ready.length})
            </Button>
          </div>
        ) : null}

        {sent && !ready.length && !busy ? (
          <div role="status" className="flex flex-wrap items-center gap-2 rounded-lg border border-emerald-200 bg-emerald-50 p-3 text-sm text-emerald-950 dark:border-emerald-900 dark:bg-emerald-950/40 dark:text-emerald-100">
            <CheckCircle2 className="size-4" aria-hidden="true" />
            <span>{sent} dokumente u dërguan për miratim.</span>
            <Link href="/knowledge?pamja=te-mijat" className="font-medium underline underline-offset-4">Shiko propozimet e mia</Link>
          </div>
        ) : null}
      </CardContent>
    </Card>
  )
}
