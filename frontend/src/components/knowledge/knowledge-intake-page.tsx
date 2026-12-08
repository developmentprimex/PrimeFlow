"use client"

import { useEffect, useState, type FormEvent } from "react"
import { CheckCircle2, FileText, Loader2, Send, Sparkles, X } from "lucide-react"

import { KnowledgeDestination } from "@/components/knowledge/knowledge-destination"
import { DocTypeBadge } from "@/components/knowledge/knowledge-name"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { DOC_TYPES, knowledgeFolder, knowledgeTitle, type DocTypeCode } from "@/lib/knowledge-doc-types"

const intakePath = "/knowledge/intake"
const maxFiles = 5
const megabyte = 1024 * 1024
const maxFileSize = 8 * megabyte
const maxUploadSize = 20 * megabyte

type Draft = {
  draft_id: string
  title: string
  content: string
  files: { name: string; sha256: string }[]
  sources: string[]
  warnings: string[]
  target_path?: string | null
}

type Receipt = { id: string; project_id: string; status: "PENDING"; revision: number; target_path?: string | null }
type Result<T> = { ok: true; value: T } | { ok: false; error: string }

const errorsByStatus: Record<number, string> = {
  401: "Sesioni ka skaduar. Hyr përsëri në PrimeFlow.",
  403: "Llogaria jote nuk ka qasje në këtë projekt.",
  413: "Skedarët tejkalojnë kufirin e ngarkimit.",
  429: "Ka shumë kërkesa. Provo përsëri pas pak.",
  503: "Shërbimi për shtimin e dokumenteve nuk është i disponueshëm. Provo më vonë.",
}

async function readResult<T>(request: Promise<Response>, fallback: string): Promise<Result<T>> {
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

function prettyFileSize(bytes: number) {
  const size = bytes / 1024
  return size < 1024 ? `${Math.max(1, Math.round(size))} KB` : `${(size / 1024).toFixed(1)} MB`
}

function DraftSources({ draft }: { draft: Draft }) {
  return (
    <div className="grid gap-4 rounded-lg border bg-muted/25 p-4 text-sm sm:grid-cols-2">
      <div className="min-w-0 space-y-1">
        <h3 className="font-medium">Skedarët e përpunuar</h3>
        <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
          {draft.files.map((file, index) => <li key={index} className="wrap-anywhere">{file.name}</li>)}
        </ul>
      </div>
      <div className="min-w-0 space-y-1">
        <h3 className="font-medium">Burimet e dokumentit</h3>
        {draft.sources.length ? (
          <ul className="list-disc space-y-1 pl-4 text-muted-foreground">
            {draft.sources.map((source, index) => <li key={index} className="wrap-anywhere">{source}</li>)}
          </ul>
        ) : <p className="text-muted-foreground">Drafti nuk ka burime të identifikuara.</p>}
      </div>
      {draft.warnings.length ? (
        <div className="space-y-1 rounded-md border border-amber-200 bg-amber-50 p-3 text-amber-950 sm:col-span-2">
          <h3 className="font-medium">Paralajmërime</h3>
          <ul className="list-disc space-y-1 pl-4">
            {draft.warnings.map((warning, index) => <li key={index} className="wrap-anywhere">{warning}</li>)}
          </ul>
        </div>
      ) : null}
    </div>
  )
}

export function IntakeForm() {
  const { apiFetch } = useAuth()
  const [projectResult, setProjectResult] = useState<Result<{ projects: string[] }>>()
  const [retry, setRetry] = useState(0)
  const [project, setProject] = useState("")
  const [files, setFiles] = useState<File[]>([])
  const [instruction, setInstruction] = useState("")
  const [draft, setDraft] = useState<Draft>()
  const [docType, setDocType] = useState<DocTypeCode | "">("")
  const [receipt, setReceipt] = useState<Receipt>()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [fileError, setFileError] = useState("")

  useEffect(() => {
    const controller = new AbortController()
    const request = apiFetch(`${intakePath}/projects`, { cache: "no-store", signal: controller.signal })
    void readResult<{ projects: string[] }>(request, "Projektet nuk u ngarkuan.").then((result) => {
      if (!controller.signal.aborted) setProjectResult(result)
    })
    return () => controller.abort()
  }, [apiFetch, retry])


  function addFiles(selected: File[]) {
    setFileError("")
    setError("")
    if (!selected.length) return
    const invalid = selected.find((file) => !/\.(pdf|docx|xlsx)$/i.test(file.name) || file.size === 0 || file.size > maxFileSize)
    if (invalid) {
      setFileError(`Kontrollo skedarin ${invalid.name}. Lejohen vetëm skedarë PDF, DOCX ose XLSX deri në 8 MB.`)
      return
    }
    const next = [...files, ...selected]
    if (next.length > maxFiles) {
      setFileError("Mund të ngarkosh deri në pesë skedarë.")
      return
    }
    if (next.reduce((total, file) => total + file.size, 0) > maxUploadSize) {
      setFileError("Madhësia totale e skedarëve nuk duhet të kalojë 20 MB.")
      return
    }
    setFiles(next)
  }

  async function createDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    if (!project) {
      setError("Zgjidh projektin.")
      return
    }
    if (!files.length || !instruction.trim()) {
      setError("Shto të paktën një skedar dhe shkruaj udhëzimin për draftin.")
      return
    }
    setError("")
    setFileError("")
    setBusy(true)
    const form = new FormData()
    form.set("project_id", project)
    form.set("instruction", instruction.trim())
    files.forEach((file) => form.append("files", file))
    const result = await readResult<Draft>(apiFetch(`${intakePath}/draft`, { method: "POST", body: form }), "Drafti nuk u krijua. Provo përsëri.")
    setBusy(false)
    if (result.ok) {
      setDraft(result.value)
      setFiles([])
    } else {
      setError(result.error)
    }
  }

  async function submitDraft(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy || !draft) return
    if (!docType) {
      setError("Zgjidh llojin e dokumentit.")
      return
    }
    if (!draft.title.trim() || !draft.content.trim()) {
      setError("Plotëso titullin dhe përmbajtjen e draftit.")
      return
    }
    setError("")
    setBusy(true)
    const result = await readResult<Receipt>(apiFetch(`${intakePath}/submit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ draft_id: draft.draft_id, title: draft.title.trim(), content: draft.content.trim(), doc_type: docType }),
    }), "Propozimi nuk u dërgua. Provo përsëri.")
    setBusy(false)
    if (result.ok) {
      setReceipt({ ...result.value, target_path: knowledgeFolder(project, docType) })
      setDraft(undefined)
      setDocType("")
      setInstruction("")
    } else {
      setError(result.error)
    }
  }

  if (!projectResult) return <p role="status" className="text-sm text-muted-foreground">Po ngarkohen projektet…</p>
  if (!projectResult.ok) return (
    <div className="space-y-3 rounded-lg border p-4 text-sm">
      <p role="alert">{projectResult.error}</p>
      <Button size="sm" variant="outline" onClick={() => { setProjectResult(undefined); setRetry((current) => current + 1) }}>Provo përsëri</Button>
    </div>
  )
  if (!projectResult.value.projects.length) return (
    <p className="rounded-lg border p-4 text-sm">Llogaria jote nuk ka ende projekte ku mund të propozosh knowledge.</p>
  )

  if (receipt) return (
    <Card>
      <CardHeader>
        <div role="status" className="space-y-2">
          <div className="flex flex-wrap items-center gap-2">
            <CheckCircle2 className="size-5 text-emerald-700" aria-hidden="true" />
            <h2 className="font-semibold">Propozimi u dërgua</h2>
            <Badge variant="outline">Në pritje</Badge>
          </div>
          <p className="text-sm text-muted-foreground">Propozimi për projektin {receipt.project_id} pret miratimin për publikim.</p>
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        <dl className="text-sm">
          <dt className="text-muted-foreground">ID e propozimit</dt>
          <dd className="font-mono wrap-anywhere">{receipt.id}</dd>
        </dl>
        {receipt.target_path ? <KnowledgeDestination path={receipt.target_path} folder /> : null}
        <Button variant="outline" onClick={() => setReceipt(undefined)}>Krijo propozim tjetër</Button>
      </CardContent>
    </Card>
  )

  if (draft) return (
    <Card>
      <CardHeader>
        <h2 className="font-semibold">Shqyrto draftin</h2>
        <CardDescription>Kontrollo titullin, përmbajtjen dhe burimet për projektin {project} para se ta dërgosh për miratim.</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={submitDraft} aria-busy={busy}>
          <fieldset disabled={busy} className="space-y-5">
            {docType ? <KnowledgeDestination path={knowledgeFolder(project, docType)} folder /> : (
              <p className="text-sm text-muted-foreground">Zgjidh llojin: pas miratimit dokumenti ruhet te dosja e llojit të tij.</p>
            )}
            <fieldset className="space-y-2">
              <legend className="text-sm font-medium">Lloji i dokumentit</legend>
              <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                {DOC_TYPES.map((type) => (
                  <label key={type.code} className="flex cursor-pointer items-start gap-2 rounded-md border p-2.5 text-sm hover:bg-muted has-checked:border-primary has-checked:bg-muted">
                    <input type="radio" name="doc_type" value={type.code} checked={docType === type.code} required
                      className="mt-1 shrink-0 accent-primary" onChange={() => { setDocType(type.code); setError("") }} />
                    <span className="min-w-0 space-y-0.5">
                      <span className="flex items-center gap-1.5 font-medium"><DocTypeBadge code={type.code} />{type.name}</span>
                      <span className="block text-xs text-muted-foreground">{type.hint}</span>
                    </span>
                  </label>
                ))}
              </div>
              <p className="text-xs text-muted-foreground">
                Pas miratimit dokumenti merr numrin e radhës: <span className="font-mono">{project === "PX_GLOBAL" ? "PX" : project}-{docType || "DEF"}-NNN</span>.
              </p>
            </fieldset>
            <div className="space-y-2">
              <Label htmlFor="intake-title">Titulli</Label>
              <Input id="intake-title" value={draft.title} maxLength={160} required onChange={(event) => setDraft({ ...draft, title: event.target.value })} />
              {draft.title.trim() ? <p className="text-xs text-muted-foreground">Do të shfaqet si <span className="font-medium text-foreground">{knowledgeTitle(draft.title, docType)}</span></p> : null}
            </div>
            <div className="space-y-2">
              <Label htmlFor="intake-content">Përmbajtja</Label>
              <Textarea id="intake-content" value={draft.content} maxLength={50_000} required rows={12} className="min-h-52" onChange={(event) => setDraft({ ...draft, content: event.target.value })} />
            </div>
            <DraftSources draft={draft} />
            {error ? <p role="alert" className="text-sm text-destructive wrap-anywhere">{error}</p> : null}
            <div className="flex flex-wrap justify-between gap-3">
              <Button variant="outline" type="button" onClick={() => { setError(""); setDraft(undefined); setDocType("") }}>Fillo draft të ri</Button>
              <Button type="submit"><Send />Dërgo për miratim</Button>
            </div>
          </fieldset>
          {busy ? <p role="status" className="mt-3 flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" aria-hidden="true" />Po dërgohet propozimi…</p> : null}
        </form>
      </CardContent>
    </Card>
  )

  return (
    <Card>
      <CardHeader>
        <h2 className="font-semibold">Përgatit një draft</h2>
        <CardDescription>Zgjidh projektin dhe bashkëngjit skedarët burimorë. Pas miratimit, drafti dhe skedarët publikohen bashkë te dosja e llojit të dokumentit (DEF, RR, CHK, TRJ, PRM, TPL ose BRM).</CardDescription>
      </CardHeader>
      <CardContent>
        <form onSubmit={createDraft} aria-busy={busy}>
          <fieldset disabled={busy} className="space-y-5">
            <div className="space-y-2">
              <Label htmlFor="intake-project">Projekti</Label>
              <select id="intake-project" className="border-input bg-background focus-visible:ring-ring/50 h-9 w-full rounded-md border px-3 text-sm shadow-xs focus-visible:ring-[3px] focus-visible:outline-none sm:max-w-xs" value={project} required onChange={(event) => {
                setProject(event.target.value)
                setError("")
              }}>
                <option value="">Zgjidh projektin</option>
                {projectResult.value.projects.map((id) => <option key={id} value={id}>{id === "PX_GLOBAL" ? "PX (për të gjithë)" : id}</option>)}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="intake-files">Skedarët burimorë</Label>
              <Input id="intake-files" type="file" multiple accept=".pdf,.docx,.xlsx" aria-describedby="intake-file-help" onChange={(event) => {
                addFiles(Array.from(event.currentTarget.files ?? []))
                event.currentTarget.value = ""
              }} />
              <p id="intake-file-help" className="text-xs text-muted-foreground">PDF, DOCX ose XLSX. Deri në pesë skedarë, maksimumi 8 MB secili dhe 20 MB gjithsej.</p>
              {fileError ? <p role="alert" className="text-sm text-destructive wrap-anywhere">{fileError}</p> : null}
              {files.length ? (
                <ul className="divide-y rounded-md border text-sm">
                  {files.map((file, index) => (
                    <li key={index} className="flex items-center gap-2 py-1 pl-3 pr-1">
                      <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                      <span className="min-w-0 flex-1 wrap-anywhere">{file.name}</span>
                      <span className="shrink-0 text-xs text-muted-foreground">{prettyFileSize(file.size)}</span>
                      <Button size="icon-sm" variant="ghost" type="button" aria-label={`Hiq ${file.name}`} onClick={() => {
                        setFiles((current) => current.filter((_, position) => position !== index))
                        setFileError("")
                      }}><X /></Button>
                    </li>
                  ))}
                </ul>
              ) : null}
            </div>
            <div className="space-y-2">
              <Label htmlFor="intake-instruction">Udhëzimi për draftin</Label>
              <Textarea id="intake-instruction" value={instruction} maxLength={2000} required rows={4} placeholder="Çfarë dokumenti dëshiron të përgatitësh nga këta skedarë?" onChange={(event) => setInstruction(event.target.value)} />
            </div>
            {error ? <p role="alert" className="text-sm text-destructive wrap-anywhere">{error}</p> : null}
            <Button type="submit" disabled={!project}><Sparkles />Krijo draftin</Button>
          </fieldset>
          {busy ? <p role="status" className="mt-3 flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" aria-hidden="true" />Po përpunohen dokumentet dhe po krijohet drafti…</p> : null}
        </form>
      </CardContent>
    </Card>
  )
}
