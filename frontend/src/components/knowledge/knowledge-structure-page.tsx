"use client"

import { type ChangeEvent, type FormEvent, useEffect, useRef, useState } from "react"
import { ChevronRight, Download, Eye, FileText, Film, Folder, FolderOpen, FolderPlus, Pencil, RotateCw, Trash2, Upload } from "lucide-react"

import { DocTypeBadge } from "@/components/knowledge/knowledge-name"
import { useKnowledgeIds } from "@/components/knowledge/use-knowledge-ids"
import { isVideo, VIDEO_EXTENSIONS, VideoUpload } from "@/components/knowledge/knowledge-video-upload"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

type FolderNode = { name: string; children: FolderNode[] }
type Structure = { name: string; folders: FolderNode[]; truncated: boolean }
type StoredFile = { name: string; size: number; preview: string | null; can_delete?: boolean }
type FolderFiles = {
  files: StoredFile[]; truncated: boolean; can_rename: boolean; folders?: string[]; can_upload?: boolean
}

/** What each standard folder is for, shown next to its name so the tree explains itself. */
const FOLDER_HINTS: Record<string, string> = {
  "00_PX_BASICS": "Knowledge PX për të gjithë stafin, edhe ai që dërgon GA",
  "02_PROJECTS": "Një dosje për çdo projekt në PrimeFlow",
  "07_DEPARTMENTS": "Mjeshtëria e çdo departamenti",
  "01_DEFINIME": "DEF · Çfarë është diçka dhe si funksionon",
  "02_RREGULLORE": "RR · Rregulla që duhen ndjekur",
  "03_CHECKLISTA": "CHK · Si punohet një detyrë hap pas hapi, edhe KO1/KO2",
  "04_TRAJNIME": "TRJ · Materiale për të mësuar punën",
  "05_PROMPTS": "PRM · Prompts të miratuar për AI",
  "06_TEMPLATES": "Modelet bazë",
  "07_BURIME": "Burime, të dhëna, llogaritje dhe shembuj",
}

const MAX_UPLOAD_BYTES = 30 * 1024 * 1024

function folderHint(name: string) {
  return FOLDER_HINTS[name] ?? FOLDER_HINTS[name.toUpperCase()]
}

function Breadcrumbs({ path, onNavigate }: { path: string; onNavigate: (path: string) => void }) {
  const parts = path.split("/")
  return (
    <nav aria-label="Shtegu i dosjes" className="flex flex-wrap items-center gap-1 text-xs text-muted-foreground">
      {parts.map((part, index) => {
        const target = parts.slice(0, index + 1).join("/")
        const last = index === parts.length - 1
        return (
          <span key={target} className="flex items-center gap-1">
            {index > 0 && <ChevronRight className="size-3" aria-hidden />}
            {last ? <span aria-current="location" className="break-all">{part}</span> : (
              <button type="button" className="break-all rounded hover:text-foreground hover:underline focus-visible:outline-2 focus-visible:outline-ring"
                onClick={() => onNavigate(target)}>{part}</button>
            )}
          </span>
        )
      })}
    </nav>
  )
}
type LoadState<T> = { kind: "loading" } | { kind: "ready"; data: T } | { kind: "error" }
type FolderAction = "create" | "rename"
type FilePreview = { name: string; content: string; media: string; objectUrl: boolean }

const sizeFormat = new Intl.NumberFormat("sq", { maximumFractionDigits: 1 })

function formatSize(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 ** 2) return `${sizeFormat.format(bytes / 1024)} KB`
  return `${sizeFormat.format(bytes / 1024 ** 2)} MB`
}

function FolderBranch({ node, parent, selected, expanded, onSelect, onToggle }: {
  node: FolderNode
  parent: string
  selected: string
  expanded: Set<string>
  onSelect: (path: string) => void
  onToggle: (path: string) => void
}) {
  const path = parent ? `${parent}/${node.name}` : node.name
  const open = expanded.has(path)
  const active = selected === path
  const Icon = open || active ? FolderOpen : Folder

  return (
    <li>
      <div className={cn("flex min-w-0 items-center rounded-md", active && "bg-accent text-accent-foreground")}>
        {node.children.length > 0 ? (
          <Button type="button" variant="ghost" size="icon" className="size-7 shrink-0"
            aria-expanded={open} aria-label={`${open ? "Palos" : "Zgjero"} ${node.name}`}
            onClick={() => onToggle(path)}>
            <ChevronRight className={cn("size-3.5", open && "rotate-90")} aria-hidden />
          </Button>
        ) : <span className="w-7 shrink-0" aria-hidden />}
        <button type="button" aria-current={active ? "location" : undefined}
          className="flex min-w-0 flex-1 items-center gap-2 rounded-md px-1 py-2 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring"
          onClick={() => onSelect(path)}>
          <Icon className="size-4 shrink-0 text-muted-foreground" aria-hidden />
          <span className="min-w-0">
            <span className="block break-words">{node.name}</span>
            {!parent && folderHint(node.name) && (
              <span className="block text-xs text-muted-foreground">{folderHint(node.name)}</span>
            )}
          </span>
        </button>
      </div>
      {open && node.children.length > 0 && (
        <ul className="ml-3 border-l pl-2">
          {node.children.map((child) => <FolderBranch key={child.name} node={child} parent={path}
            selected={selected} expanded={expanded} onSelect={onSelect} onToggle={onToggle} />)}
        </ul>
      )}
    </li>
  )
}

const UNIT_ROOTS: Record<string, "Projekt" | "Departament"> = { "02_PROJECTS": "Projekt", "07_DEPARTMENTS": "Departament" }

/** A new folder directly under 02_PROJECTS or 07_DEPARTMENTS gets the standard knowledge folders. */
function unitKind(path: string) {
  return UNIT_ROOTS[path.toUpperCase()] ?? null
}

function FolderEditor({ path, action, onClose, onSave }: {
  path: string
  action: FolderAction
  onClose: () => void
  onSave: (path: string) => void
}) {
  const { apiFetch } = useAuth()
  const [name, setName] = useState(action === "rename" ? (path.split("/").at(-1) ?? "") : "")
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState("")
  const unit = action === "create" ? unitKind(path) : null
  const title = action === "rename" ? "Riemërto dosjen" : unit ? `${unit} i ri` : "Dosje e re"

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving || !name.trim()) return
    setSaving(true)
    setError("")
    try {
      const response = await apiFetch("/knowledge/structure/folders", {
        method: action === "rename" ? "PATCH" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ path, name: name.trim() }),
      })
      if (!response.ok) {
        const failure = await response.json().catch(() => null)
        throw new Error(typeof failure?.detail === "string" ? failure.detail : "Ndryshimi nuk u ruajt.")
      }
      const result: { path: string } = await response.json()
      onSave(result.path)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Ndryshimi nuk u ruajt.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !saving) onClose() }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{title}</DialogTitle>
          <DialogDescription className="break-all">{path}</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(event) => void submit(event)}>
          <div className="space-y-1.5">
            <label htmlFor="knowledge-folder-name" className="text-sm font-medium">
              {unit ? `ID e ${unit === "Projekt" ? "projektit" : "departamentit"}` : "Emri i dosjes"}
            </label>
            <Input id="knowledge-folder-name" value={name}
              onChange={(event) => setName(unit ? event.target.value.toUpperCase() : event.target.value)}
              maxLength={unit ? 80 : 255} disabled={saving} required
              aria-describedby={unit ? "knowledge-unit-hint" : undefined} />
          </div>
          {unit && (
            <p id="knowledge-unit-hint" className="text-sm text-muted-foreground">
              Vetëm shkronja të mëdha, numra, _ ose -, p.sh. {unit === "Projekt" ? "AMAZON_FEINKOST" : "GD"}.
              Krijohen automatikisht 00_START_HERE.txt dhe dosjet standarde: 01_DEFINIME, 02_RREGULLORE,
              03_CHECKLISTA, 04_TRAJNIME, 05_PROMPTS, 06_TEMPLATES dhe 07_BURIME.
            </p>
          )}
          {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" disabled={saving} onClick={onClose}>Anulo</Button>
            <Button type="submit" disabled={saving || !name.trim()}>{saving ? "Po ruhet…" : "Ruaj"}</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function FolderContents({ path, revision, onSaved, onNavigate, onChanged, structurePath, shared, startCreate = false }: {
  path: string; revision: number; onSaved: (path: string) => void; onNavigate: (path: string) => void
  onChanged: () => void; structurePath: string; shared: boolean; startCreate?: boolean
}) {
  const { apiFetch } = useAuth()
  const [state, setState] = useState<LoadState<FolderFiles>>({ kind: "loading" })
  const [action, setAction] = useState<FolderAction | null>(startCreate && !shared ? "create" : null)
  const [pendingFile, setPendingFile] = useState<string | null>(null)
  const [error, setError] = useState("")
  const [notice, setNotice] = useState("")
  const [preview, setPreview] = useState<FilePreview | null>(null)
  const [uploading, setUploading] = useState(false)
  const [removing, setRemoving] = useState<StoredFile | null>(null)
  const [videos, setVideos] = useState<File[] | null>(null)
  const uploadInput = useRef<HTMLInputElement>(null)
  const videoInput = useRef<HTMLInputElement>(null)
  const knowledgeId = useKnowledgeIds(revision)

  async function failure(response: Response, fallback: string) {
    const body = await response.json().catch(() => null)
    return typeof body?.detail === "string" ? body.detail : fallback
  }

  async function upload(event: ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(event.target.files ?? [])
    event.target.value = ""
    // Videos go through the video upload, which sends them in parts and asks where to keep them.
    const chosenVideos = picked.filter((file) => isVideo(file.name))
    if (chosenVideos.length) setVideos(chosenVideos)
    const chosen = picked.filter((file) => !isVideo(file.name))
    if (!chosen.length || uploading) return
    setUploading(true)
    setError("")
    setNotice("")
    const failed: string[] = []
    for (const file of chosen) {
      if (file.size > MAX_UPLOAD_BYTES) {
        failed.push(`${file.name}: kalon kufirin prej 30 MB`)
        continue
      }
      const form = new FormData()
      form.set("path", path)
      form.set("file", file)
      const response = await apiFetch(`${structurePath}/upload`, { method: "POST", body: form }).catch(() => null)
      if (!response?.ok) failed.push(`${file.name}: ${response ? await failure(response, "nuk u ruajt") : "nuk u ruajt"}`)
    }
    setUploading(false)
    const added = chosen.length - failed.length
    if (added) setNotice(added === 1 ? "U shtua 1 skedar." : `U shtuan ${added} skedarë.`)
    if (failed.length) setError(failed.join(" · "))
    onChanged()
  }

  async function remove(file: StoredFile) {
    setPendingFile(file.name)
    setError("")
    setNotice("")
    const query = new URLSearchParams({ path: `${path}/${file.name}` })
    const response = await apiFetch(`${structurePath}/file?${query}`, { method: "DELETE" }).catch(() => null)
    setPendingFile(null)
    setRemoving(null)
    if (!response?.ok) {
      setError(response ? await failure(response, "Skedari nuk u fshi.") : "Skedari nuk u fshi.")
      return
    }
    setNotice(`${file.name} u fshi. Ruhet në server te dosja e fshehtë .deleted.`)
    onChanged()
  }

  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ path })
    apiFetch(`${structurePath}/files?${query}`, { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error()
        const data: FolderFiles = await response.json()
        if (!controller.signal.aborted) setState({ kind: "ready", data })
      })
      .catch(() => { if (!controller.signal.aborted) setState({ kind: "error" }) })
    return () => controller.abort()
  }, [apiFetch, path, revision, structurePath])

  useEffect(() => () => {
    if (preview?.objectUrl) URL.revokeObjectURL(preview.content)
  }, [preview])

  async function openFile(file: StoredFile, view: boolean) {
    if (pendingFile) return
    setPendingFile(file.name)
    setError("")
    try {
      const query = new URLSearchParams({ path: `${path}/${file.name}`, preview: String(view) })
      const response = await apiFetch(`${structurePath}/file?${query}`, { cache: "no-store" })
      if (!response.ok) throw new Error()
      if (view && file.preview === "text/plain") {
        setPreview({ name: file.name, content: await response.text(), media: file.preview, objectUrl: false })
        return
      }
      const url = URL.createObjectURL(await response.blob())
      if (view && file.preview) {
        setPreview({ name: file.name, content: url, media: file.preview, objectUrl: true })
        return
      }
      const link = document.createElement("a")
      link.href = url
      link.download = file.name
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      setError(view ? "Parapamja nuk u hap. Provo ta shkarkosh skedarin." : "Skedari nuk u shkarkua. Provo përsëri.")
    } finally {
      setPendingFile(null)
    }
  }

  function chooseVideos(event: ChangeEvent<HTMLInputElement>) {
    const picked = Array.from(event.target.files ?? [])
    event.target.value = ""
    const chosen = picked.filter((file) => isVideo(file.name))
    if (chosen.length < picked.length) setError("Te “Shto video” pranohen vetëm video (MP4, MOV, M4V, WEBM, AVI, MKV, WMV, MPG).")
    if (chosen.length) setVideos(chosen)
  }

  function videosClosed(folder: string | null) {
    setVideos(null)
    if (!folder) return
    // Another folder (VIDEO may be new): open it and reload the tree.
    if (folder !== path) {
      onSaved(folder)
      return
    }
    onChanged()
    setNotice("Videot u ruajtën.")
  }

  const saved = (nextPath: string) => {
    setAction(null)
    onSaved(nextPath)
  }

  return (
    <section aria-label="Skedarët e dosjes" className="min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-4">
        <div className="min-w-0 space-y-1">
          <Breadcrumbs path={path} onNavigate={onNavigate} />
          <h2 className="break-words font-semibold">{path.split("/").at(-1)}</h2>
          {folderHint(path.split("/").at(-1) ?? "") && (
            <p className="text-sm text-muted-foreground">{folderHint(path.split("/").at(-1) ?? "")}</p>
          )}
        </div>
        <div className="flex flex-wrap gap-2">
          {state.kind === "ready" && state.data.can_upload && (
            <>
              <input ref={uploadInput} type="file" multiple hidden onChange={(event) => void upload(event)}
                accept={`.pdf,.docx,.xlsx,.xlsm,.pptx,.md,.txt,.csv,.json,.png,.jpg,.jpeg,.webp,.gif,${VIDEO_EXTENSIONS.join(",")}`} />
              <Button type="button" size="sm" disabled={uploading} onClick={() => uploadInput.current?.click()}>
                <Upload /> {uploading ? "Po ngarkohet…" : "Shto skedarë"}
              </Button>
              <input ref={videoInput} type="file" multiple hidden onChange={chooseVideos}
                accept={`video/*,${VIDEO_EXTENSIONS.join(",")}`} />
              <Button type="button" variant="outline" size="sm" disabled={Boolean(videos)} onClick={() => videoInput.current?.click()}>
                <Film /> Shto video
              </Button>
            </>
          )}
          {state.kind === "ready" && state.data.can_rename && (
            <Button type="button" variant="outline" size="sm" onClick={() => setAction("rename")}><Pencil /> Riemërto</Button>
          )}
          {!shared && <Button type="button" variant="outline" size="sm" disabled={state.kind !== "ready"} onClick={() => setAction("create")}>
            <FolderPlus /> {unitKind(path) ? `${unitKind(path)} i ri` : "Dosje e re"}
          </Button>}
        </div>
      </div>
      {error && <p role="alert" className="px-4 pt-3 text-sm text-destructive">{error}</p>}
      {notice && <p role="status" className="px-4 pt-3 text-sm text-muted-foreground">{notice}</p>}
      {state.kind === "loading" && <p role="status" className="p-4 text-sm text-muted-foreground">Po ngarkohen skedarët…</p>}
      {state.kind === "error" && <p role="alert" className="p-4 text-sm">Skedarët nuk u ngarkuan. Provo t’i rifreskosh.</p>}
      {state.kind === "ready" && (
        <>
          {state.data.folders?.length ? (
            <div className="border-b">
              <p className="px-4 pt-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Dosjet</p>
              <ul className="grid gap-1 p-2 sm:grid-cols-2">
                {state.data.folders.map((name) => (
                  <li key={name}>
                    <button type="button" onClick={() => onNavigate(`${path}/${name}`)}
                      className="flex w-full min-w-0 items-start gap-2 rounded-md px-2 py-2 text-left hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring">
                      <Folder className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                      <span className="min-w-0">
                        <span className="block break-words text-sm font-medium">{name}</span>
                        {folderHint(name) && <span className="block text-xs text-muted-foreground">{folderHint(name)}</span>}
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          {state.data.files.length ? (
            <ul className="divide-y">
              {state.data.files.map((file, index) => (
                <li key={file.name} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3">
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <span className="w-6 shrink-0 text-right text-xs tabular-nums text-muted-foreground" aria-label={`Nr. ${index + 1}`}>{index + 1}</span>
                    <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <div className="min-w-0">
                      <p className="break-words text-sm font-medium">{file.name}</p>
                      <p className="flex flex-wrap items-center gap-x-1.5 text-xs text-muted-foreground">
                        {(() => {
                          const known = knowledgeId(`${path}/${file.name}`)
                          return known ? (
                            <>
                              <DocTypeBadge code={known.doc_type} />
                              <span className="font-mono text-foreground">{known.knowledge_id}</span>
                              <span aria-hidden>·</span>
                            </>
                          ) : null
                        })()}
                        <span>{formatSize(file.size)}</span>
                      </p>
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    {file.preview && <Button type="button" variant="ghost" size="sm" disabled={Boolean(pendingFile)}
                      aria-label={`Shiko ${file.name}`} onClick={() => void openFile(file, true)}><Eye /> Shiko</Button>}
                    <Button type="button" variant="ghost" size="sm" disabled={Boolean(pendingFile)}
                      aria-label={`Shkarko ${file.name}`} onClick={() => void openFile(file, false)}><Download /> Shkarko</Button>
                    {file.can_delete && <Button type="button" variant="ghost" size="sm" disabled={Boolean(pendingFile)}
                      className="text-destructive hover:text-destructive"
                      aria-label={`Fshi ${file.name}`} onClick={() => setRemoving(file)}><Trash2 /> Fshi</Button>}
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="p-4 text-sm text-muted-foreground">
            {state.data.folders?.length ? "Skedarët ruhen te dosjet më sipër." : "Kjo dosje nuk ka skedarë."}
          </p>}
          {state.data.truncated && <p role="status" className="border-t p-4 text-sm text-muted-foreground">Lista e skedarëve është e pjesshme.</p>}
        </>
      )}
      {action && <FolderEditor path={path} action={action} onClose={() => setAction(null)} onSave={saved} />}
      {videos && <VideoUpload files={videos} path={path} structurePath={structurePath} onClose={videosClosed} />}
      {removing && (
        <Dialog open onOpenChange={(open) => { if (!open && !pendingFile) setRemoving(null) }}>
          <DialogContent>
            <DialogHeader>
              <DialogTitle>Fshi skedarin?</DialogTitle>
              <DialogDescription className="break-all">
                {removing.name} hiqet nga Knowledge. Kopja ruhet në server te dosja e fshehtë .deleted dhe mund të rikthehet nga administratori.
              </DialogDescription>
            </DialogHeader>
            <div className="flex justify-end gap-2">
              <Button type="button" variant="outline" disabled={Boolean(pendingFile)} onClick={() => setRemoving(null)}>Anulo</Button>
              <Button type="button" variant="destructive" disabled={Boolean(pendingFile)} onClick={() => void remove(removing)}>
                <Trash2 /> {pendingFile ? "Po fshihet…" : "Fshi"}
              </Button>
            </div>
          </DialogContent>
        </Dialog>
      )}
      {preview && (
        <Dialog open onOpenChange={(open) => { if (!open) setPreview(null) }}>
          <DialogContent className="max-h-[90dvh] overflow-auto sm:max-w-5xl">
            <DialogHeader>
              <DialogTitle className="break-all">{preview.name}</DialogTitle>
              <DialogDescription className="sr-only">Parapamja e skedarit</DialogDescription>
            </DialogHeader>
            {preview.media === "text/plain" ? (
              <pre className="max-h-[68dvh] overflow-auto whitespace-pre-wrap break-words rounded-md bg-muted p-4 text-sm">{preview.content}</pre>
            ) : preview.media === "application/pdf" ? (
              <iframe title={preview.name} src={preview.content} className="h-[68dvh] w-full rounded-md border" />
            ) : (
              // A local blob URL needs no image optimizer.
              // eslint-disable-next-line @next/next/no-img-element
              <img src={preview.content} alt={preview.name} className="mx-auto max-h-[68dvh] max-w-full object-contain" />
            )}
          </DialogContent>
        </Dialog>
      )}
    </section>
  )
}

export function StructureTree({ shared = false }: { shared?: boolean }) {
  const { apiFetch } = useAuth()
  const structurePath = shared ? "/knowledge/shared/structure" : "/knowledge/structure"
  const [state, setState] = useState<LoadState<Structure>>({ kind: "loading" })
  const [revision, setRevision] = useState(0)
  const [selected, setSelected] = useState(shared ? "00_PX_BASICS" : "")
  // Projects and departments are where most work happens, so their lists start open.
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set(shared ? ["00_PX_BASICS"] : ["02_PROJECTS", "07_DEPARTMENTS"]))
  const [filesRevision, setFilesRevision] = useState(0)
  // Folder whose "Dosje e re" dialog opens as soon as it is shown (shortcuts in the empty panel).
  const [createIn, setCreateIn] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    apiFetch(structurePath, { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) throw new Error()
        const data: Structure = await response.json()
        if (!controller.signal.aborted) setState({ kind: "ready", data })
      })
      .catch(() => { if (!controller.signal.aborted) setState({ kind: "error" }) })
    return () => controller.abort()
  }, [apiFetch, revision, structurePath])

  function select(path: string, create = false) {
    setCreateIn(create ? path : null)
    setSelected(path)
    const parts = path.split("/")
    setExpanded((previous) => new Set([...previous, ...parts.map((_, index) => parts.slice(0, index + 1).join("/"))]))
  }

  function toggle(path: string) {
    setExpanded((previous) => {
      const next = new Set(previous)
      if (next.has(path)) next.delete(path)
      else next.add(path)
      return next
    })
  }

  function refresh() {
    setState({ kind: "loading" })
    setRevision((current) => current + 1)
  }

  return (
    <div className="overflow-hidden rounded-lg border bg-card">
      <div className="flex items-center justify-between gap-3 border-b px-4 py-3">
        <h2 className="break-all text-sm font-semibold">{shared ? "Burimet e përbashkëta" : state.kind === "ready" ? state.data.name : "Dosjet e serverit"}</h2>
        <Button type="button" variant="outline" size="sm" disabled={state.kind === "loading"} onClick={refresh}>
          <RotateCw /> Rifresko
        </Button>
      </div>
      {state.kind === "loading" && <p role="status" className="p-4 text-sm text-muted-foreground">Po ngarkohen dosjet…</p>}
      {state.kind === "error" && <p role="alert" className="p-4 text-sm">Dosjet nuk u ngarkuan. Provo t’i rifreskosh.</p>}
      {state.kind === "ready" && (
        <div className="grid md:grid-cols-[minmax(14rem,1fr)_minmax(0,2.4fr)]">
          <nav aria-label="Dosjet" className="max-h-[60vh] overflow-auto border-b md:max-h-[74vh] md:border-r md:border-b-0">
            {state.data.folders.length > 0 ? (
              <ul className="space-y-0.5 p-2 text-sm">
                {state.data.folders.map((node) => <FolderBranch key={node.name} node={node} parent="" selected={selected}
                  expanded={expanded} onSelect={select} onToggle={toggle} />)}
              </ul>
            ) : <p className="p-4 text-sm text-muted-foreground">Nuk ka dosje për t’u shfaqur.</p>}
            {state.data.truncated && <p role="status" className="border-t p-4 text-sm text-muted-foreground">Pema e dosjeve është e pjesshme.</p>}
          </nav>
          {selected ? (
            <FolderContents key={selected} path={selected} revision={revision + filesRevision} structurePath={structurePath} shared={shared}
              startCreate={createIn === selected} onNavigate={(path) => select(path)}
              onChanged={() => setFilesRevision((current) => current + 1)} onSaved={(path) => {
              select(path)
              refresh()
            }} />
          ) : shared ? <p className="p-4 text-sm text-muted-foreground">Zgjidh një dosje për të parë skedarët e saj.</p> : (
            <div className="space-y-4 p-4 text-sm">
              <p className="text-muted-foreground">
                Zgjidh në pemë dosjen ku do të krijosh dosjen e re, pastaj kliko <span className="font-medium text-foreground">Dosje e re</span>.
                Projektet dhe departamentet e reja krijohen me dosjet standarde.
              </p>
              <div className="flex flex-wrap gap-2">
                {state.data.folders.filter((node) => unitKind(node.name)).map((node) => (
                  <Button key={node.name} type="button" size="sm" onClick={() => select(node.name, true)}>
                    <FolderPlus /> {unitKind(node.name)} i ri
                  </Button>
                ))}
                {state.data.folders.some((node) => node.name === "00_PX_BASICS") && (
                  <Button type="button" size="sm" variant="outline" onClick={() => select("00_PX_BASICS", true)}>
                    <FolderPlus /> Dosje e re te 00_PX_BASICS
                  </Button>
                )}
              </div>
            </div>
          )}
        </div>
      )}
    </div>
  )
}
