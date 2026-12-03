"use client"

import { type FormEvent, useEffect, useState } from "react"
import { ChevronRight, Download, Eye, FileText, Folder, FolderOpen, FolderPlus, Pencil, RotateCw } from "lucide-react"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

type FolderNode = { name: string; children: FolderNode[] }
type Structure = { name: string; folders: FolderNode[]; truncated: boolean }
type StoredFile = { name: string; size: number; preview: string | null }
type FolderFiles = { files: StoredFile[]; truncated: boolean; can_rename: boolean }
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
          <span className="min-w-0 break-words">{node.name}</span>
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
              Krijohen automatikisht 00_START_HERE.txt dhe dosjet standarde: 01_Instructions (30_TRAJNIME,
              40_DEFINIME, 50_RREGULLORE), 02_Checklists, 03_Templates, 04_Calculations, 05_Source_Data,
              06_Examples, 07_Controls, 08_Prompts dhe 09_Source_Text.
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

function FolderContents({ path, revision, onSaved, structurePath, shared, startCreate = false }: {
  path: string; revision: number; onSaved: (path: string) => void; structurePath: string; shared: boolean
  startCreate?: boolean
}) {
  const { apiFetch } = useAuth()
  const [state, setState] = useState<LoadState<FolderFiles>>({ kind: "loading" })
  const [action, setAction] = useState<FolderAction | null>(startCreate && !shared ? "create" : null)
  const [pendingFile, setPendingFile] = useState<string | null>(null)
  const [error, setError] = useState("")
  const [preview, setPreview] = useState<FilePreview | null>(null)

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

  const saved = (nextPath: string) => {
    setAction(null)
    onSaved(nextPath)
  }

  return (
    <section aria-label="Skedarët e dosjes" className="min-w-0">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-4">
        <div className="min-w-0 space-y-1">
          <h2 className="break-words font-semibold">{path.split("/").at(-1)}</h2>
          <p className="break-all text-xs text-muted-foreground">{path.replaceAll("/", " / ")}</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {state.kind === "ready" && state.data.can_rename && (
            <Button type="button" variant="outline" size="sm" onClick={() => setAction("rename")}><Pencil /> Riemërto</Button>
          )}
          {!shared && <Button type="button" variant="outline" size="sm" disabled={state.kind !== "ready"} onClick={() => setAction("create")}>
            <FolderPlus /> Dosje e re
          </Button>}
        </div>
      </div>
      {error && <p role="alert" className="px-4 pt-3 text-sm text-destructive">{error}</p>}
      {state.kind === "loading" && <p role="status" className="p-4 text-sm text-muted-foreground">Po ngarkohen skedarët…</p>}
      {state.kind === "error" && <p role="alert" className="p-4 text-sm">Skedarët nuk u ngarkuan. Provo t’i rifreskosh.</p>}
      {state.kind === "ready" && (
        <>
          {state.data.files.length ? (
            <ul className="divide-y">
              {state.data.files.map((file) => (
                <li key={file.name} className="flex flex-wrap items-center justify-between gap-x-4 gap-y-1 px-4 py-3">
                  <div className="flex min-w-0 flex-1 items-center gap-3">
                    <FileText className="size-4 shrink-0 text-muted-foreground" aria-hidden />
                    <div className="min-w-0">
                      <p className="break-words text-sm font-medium">{file.name}</p>
                      <p className="text-xs text-muted-foreground">{formatSize(file.size)}</p>
                    </div>
                  </div>
                  <div className="flex shrink-0 gap-1">
                    {file.preview && <Button type="button" variant="ghost" size="sm" disabled={Boolean(pendingFile)}
                      aria-label={`Shiko ${file.name}`} onClick={() => void openFile(file, true)}><Eye /> Shiko</Button>}
                    <Button type="button" variant="ghost" size="sm" disabled={Boolean(pendingFile)}
                      aria-label={`Shkarko ${file.name}`} onClick={() => void openFile(file, false)}><Download /> Shkarko</Button>
                  </div>
                </li>
              ))}
            </ul>
          ) : <p className="p-4 text-sm text-muted-foreground">Kjo dosje nuk ka skedarë.</p>}
          {state.data.truncated && <p role="status" className="border-t p-4 text-sm text-muted-foreground">Lista e skedarëve është e pjesshme.</p>}
        </>
      )}
      {action && <FolderEditor path={path} action={action} onClose={() => setAction(null)} onSave={saved} />}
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
  const [selected, setSelected] = useState(shared ? "00_PX_BASICS/KNOWLEDGE_GENERAL" : "")
  const [expanded, setExpanded] = useState<Set<string>>(() => new Set())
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
                {state.data.folders.map((node) => <FolderBranch key={node.name} node={node} parent={shared ? "00_PX_BASICS" : ""} selected={selected}
                  expanded={expanded} onSelect={select} onToggle={toggle} />)}
              </ul>
            ) : <p className="p-4 text-sm text-muted-foreground">Nuk ka dosje për t’u shfaqur.</p>}
            {state.data.truncated && <p role="status" className="border-t p-4 text-sm text-muted-foreground">Pema e dosjeve është e pjesshme.</p>}
          </nav>
          {selected ? (
            <FolderContents key={selected} path={selected} revision={revision} structurePath={structurePath} shared={shared}
              startCreate={createIn === selected} onSaved={(path) => {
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
