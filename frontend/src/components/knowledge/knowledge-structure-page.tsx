"use client"

import { useEffect, useState } from "react"
import { ChevronRight, Folder, FolderOpen, RotateCw } from "lucide-react"

import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"

type FolderNode = { name: string; children: FolderNode[] }
type Structure = { name: string; folders: FolderNode[]; truncated: boolean }
type LoadState = { kind: "loading" } | { kind: "ready"; structure: Structure } | { kind: "error" }

function FolderBranch({ node, depth }: { node: FolderNode; depth: number }) {
  if (!node.children.length) {
    return (
      <li className="flex min-w-0 items-center gap-2 rounded px-2 py-2 pl-7">
        <Folder aria-hidden className="size-4 shrink-0 text-muted-foreground" />
        <span className="break-all">{node.name}</span>
      </li>
    )
  }
  return (
    <li>
      <details open={depth === 0 || undefined} className="group/folder">
        <summary className="flex cursor-pointer list-none items-center gap-2 rounded px-2 py-2 hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
          <ChevronRight aria-hidden className="size-3 shrink-0 text-muted-foreground group-open/folder:rotate-90" />
          <FolderOpen aria-hidden className="size-4 shrink-0 text-muted-foreground" />
          <span className="break-all">{node.name}</span>
        </summary>
        <ul className="ml-3 border-l border-border pl-2 sm:ml-5">
          {node.children.map((child) => <FolderBranch key={child.name} node={child} depth={depth + 1} />)}
        </ul>
      </details>
    </li>
  )
}

function StructureTree() {
  const { apiFetch } = useAuth()
  const [state, setState] = useState<LoadState>({ kind: "loading" })
  const [reload, setReload] = useState(0)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const response = await apiFetch("/knowledge/structure", { cache: "no-store", signal: controller.signal })
        if (!response.ok) throw new Error("Folder structure unavailable")
        const structure: Structure = await response.json()
        if (!controller.signal.aborted) setState({ kind: "ready", structure })
      } catch {
        if (!controller.signal.aborted) setState({ kind: "error" })
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, reload])

  return (
    <section className="rounded-lg border bg-card" aria-label="Pema e folderëve">
      <div className="flex flex-wrap items-center justify-between gap-3 border-b p-4">
        <h2 className="break-all text-sm font-semibold">{state.kind === "ready" ? state.structure.name : "Folderët"}</h2>
        <Button variant="outline" size="sm" disabled={state.kind === "loading"} onClick={() => {
          setState({ kind: "loading" })
          setReload((current) => current + 1)
        }}>
          <RotateCw aria-hidden /> Rifresko
        </Button>
      </div>
      {state.kind === "loading" && <p role="status" className="p-4 text-sm text-muted-foreground">Po ngarkohen folderët…</p>}
      {state.kind === "error" && <p role="alert" className="p-4 text-sm">Folderët e Knowledge PX nuk u ngarkuan. Provo t’i rifreskosh.</p>}
      {state.kind === "ready" && (
        <>
          {state.structure.folders.length > 0 ? (
            <ul className="p-3 text-sm">
              {state.structure.folders.map((node) => <FolderBranch key={node.name} node={node} depth={0} />)}
            </ul>
          ) : <p className="p-4 text-sm text-muted-foreground">Nuk ka folderë për t’u shfaqur.</p>}
          {state.structure.truncated && <p role="status" className="border-t p-4 text-sm text-muted-foreground">Pema është e pjesshme për shkak të madhësisë së saj.</p>}
        </>
      )}
    </section>
  )
}

export function KnowledgeStructurePage() {
  const { user, loading } = useAuth()
  const allowed = user?.role === "ADMIN" || user?.role === "MANAGER"

  return (
    <div className="mx-auto max-w-[1600px] space-y-5">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Knowledge PX</p>
        <h1 className="text-2xl font-bold tracking-tight">Struktura e folderëve</h1>
      </header>
      {loading ? <p role="status" className="text-sm text-muted-foreground">Po kontrollohet qasja…</p> : allowed ? (
        <StructureTree />
      ) : <p role="alert" className="text-sm">Kjo faqe është vetëm për menaxherët dhe administratorët.</p>}
    </div>
  )
}
