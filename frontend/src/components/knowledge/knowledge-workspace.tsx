"use client"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { useEffect, useMemo, useState } from "react"
import { BookOpen, ClipboardCheck, Download, Eye, FileText, FolderTree, History, Plus, Upload } from "lucide-react"

import { BulkUpload } from "@/components/knowledge/knowledge-bulk-upload"
import { IntakeForm } from "@/components/knowledge/knowledge-intake-page"
import { KnowledgeName } from "@/components/knowledge/knowledge-name"
import { ProposalList } from "@/components/knowledge/knowledge-proposals-page"
import { StructureTree } from "@/components/knowledge/knowledge-structure-page"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { knowledgeTitle } from "@/lib/knowledge-doc-types"
import { detailParts, splitDocumentDetails } from "@/lib/knowledge-document"
import { cn } from "@/lib/utils"

const sections = [
  { id: "", label: "Knowledge", icon: BookOpen },
  { id: "te-mijat", label: "Propozimet e mia", icon: History },
  { id: "shqyrtim", label: "Për shqyrtim", icon: ClipboardCheck, reviewer: true },
  { id: "struktura", label: "Dosjet e serverit", icon: FolderTree, reviewer: true },
] as const
const base = "/knowledge/intake/library"
const general = "PX_GLOBAL"
const projectName = (id: string) => id === general ? "PX (për të gjithë)" : id
const sectionHref = (id: string) => id ? `/knowledge?pamja=${id}` : "/knowledge"
const dates = new Intl.DateTimeFormat("sq", { dateStyle: "medium" })
const times = new Intl.DateTimeFormat("sq", { dateStyle: "medium", timeStyle: "short" })

type DocumentItem = {
  id: string
  title: string
  approval_date: string
  version: number
  knowledge_id?: string | null
  doc_type?: string | null
}
type Attachment = { name: string; sha256: string }
type LibraryPage = { projects: string[]; documents: DocumentItem[]; next_offset: number | null }
type VersionRecord = {
  version: number
  imported?: boolean
  proposer?: string | null
  channel?: string | null
  decided_by_name?: string | null
  created_at?: string | null
  decided_at?: string | null
}
type LibraryDocument = DocumentItem & { text: string; attachments: Attachment[]; history?: VersionRecord[] }

const day = (value?: string | null) => value ? dates.format(new Date(value)) : "—"
// Approvals and changes carry a time; an imported document only has its date.
const moment = (value?: string | null) => !value ? "—" : /T\d{2}:\d{2}/.test(value) ? times.format(new Date(value)) : day(value)
const person = (value?: string | null) => value?.trim() || "I panjohur"

/** Below the text: who proposed and approved the document, the last change and every earlier one, with times. */
function DocumentRecord({ history, details }: { history: VersionRecord[]; details: string[] }) {
  const first = history.at(-1)
  const latest = history[0]
  const changes = history.slice(1, -1)
  if (!first && details.length === 0) return null
  return (
    <section aria-label="Të dhënat e dokumentit" className="space-y-1.5 rounded-md border bg-muted/20 px-3 py-2.5 text-sm">
      <h3 className="font-semibold">Të dhënat e dokumentit</h3>
      {first && (first.imported ? (
        <p><span className="text-muted-foreground">Importuar para Knowledge PX:</span> {day(first.decided_at)}</p>
      ) : (
        <>
          <p><span className="text-muted-foreground">Propozuar nga:</span> {person(first.proposer)}
            {first.channel ? <span className="text-muted-foreground"> përmes {first.channel}</span> : null} · {moment(first.created_at)}</p>
          <p><span className="text-muted-foreground">Miratuar nga:</span> {person(first.decided_by_name)} · {moment(first.decided_at)}</p>
        </>
      ))}
      {latest && first && latest !== first && (
        <p><span className="text-muted-foreground">Ndryshimi i fundit (v{latest.version}):</span> propozuar nga {person(latest.proposer)}
          {latest.channel ? <span className="text-muted-foreground"> përmes {latest.channel}</span> : null} · {moment(latest.created_at)},
          miratuar nga {person(latest.decided_by_name)} · {moment(latest.decided_at)}</p>
      )}
      {changes.length > 0 && (
        <div className="pt-1">
          <p className="text-muted-foreground">Ndryshimet e mëparshme:</p>
          <ul className="list-disc space-y-0.5 pl-5">
            {changes.map((change) => (
              <li key={change.version}>
                v{change.version}: propozuar nga {person(change.proposer)} · {moment(change.created_at)}, miratuar nga {person(change.decided_by_name)} · {moment(change.decided_at)}
              </li>
            ))}
          </ul>
        </div>
      )}
      {details.length > 0 && (
        <div className="pt-1">
          <p className="text-muted-foreground">Nga propozimi:</p>
          <ul className="list-disc space-y-0.5 pl-5">
            {details.map((line) => {
              const { label, value } = detailParts(line)
              return <li key={line}>{label ? <><span className="text-muted-foreground">{label}:</span> {value}</> : value}</li>
            })}
          </ul>
        </div>
      )}
    </section>
  )
}

function PublishedDocument({ project, item, onClose }: { project: string; item: DocumentItem; onClose: () => void }) {
  const { apiFetch } = useAuth()
  const [document, setDocument] = useState<LibraryDocument>()
  const [error, setError] = useState("")
  const [busy, setBusy] = useState(false)
  const [pdf, setPdf] = useState<{ name: string; url: string }>()
  const query = new URLSearchParams({ project_id: project, document_id: item.id }).toString()
  const shown = useMemo(() => document ? splitDocumentDetails(document.text) : undefined, [document])

  useEffect(() => {
    const controller = new AbortController()
    void apiFetch(`${base}/document?${query}`, { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error()
      const value: LibraryDocument = await response.json()
      if (!controller.signal.aborted) setDocument(value)
    }).catch(() => { if (!controller.signal.aborted) setError("Dokumenti nuk u hap.") })
    return () => controller.abort()
  }, [query, apiFetch])

  useEffect(() => () => { if (pdf) URL.revokeObjectURL(pdf.url) }, [pdf])

  async function openSource(source: Attachment, preview: boolean) {
    setBusy(true)
    setError("")
    try {
      const response = await apiFetch(`${base}/attachment?${query}&sha256=${source.sha256}&preview=${preview}`, { cache: "no-store" })
      if (!response.ok) throw new Error()
      const url = URL.createObjectURL(await response.blob())
      if (preview) setPdf({ name: source.name, url })
      else {
        const link = window.document.createElement("a")
        link.href = url
        link.download = source.name
        window.document.body.append(link)
        link.click()
        link.remove()
        window.setTimeout(() => URL.revokeObjectURL(url), 1000)
      }
    } catch {
      setError(preview ? "Parapamja nuk u hap." : "Skedari nuk u shkarkua.")
    } finally { setBusy(false) }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose() }}>
      <DialogContent className="max-h-[90dvh] overflow-auto sm:max-w-4xl">
        <DialogHeader>
          <DialogTitle className="pr-5 wrap-anywhere">{pdf?.name ?? knowledgeTitle(item.title, item.doc_type)}</DialogTitle>
          <DialogDescription>{item.knowledge_id ? <span className="font-mono">{item.knowledge_id} · </span> : null}{projectName(project)} · Versioni {item.version}</DialogDescription>
        </DialogHeader>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        {pdf ? (
          <>
            <Button variant="outline" size="sm" className="w-fit" onClick={() => setPdf(undefined)}>Kthehu te dokumenti</Button>
            <iframe src={pdf.url} title={pdf.name} className="h-[65dvh] w-full rounded-md border" />
          </>
        ) : document ? (
          <>
            <div className="max-h-[50dvh] overflow-auto whitespace-pre-wrap wrap-anywhere rounded-md border bg-muted/30 p-4 text-sm leading-relaxed">{shown?.text}</div>
            <DocumentRecord history={document.history ?? []} details={shown?.details ?? []} />
            {document.attachments.length > 0 && (
              <section className="space-y-2">
                <h3 className="text-sm font-semibold">Skedarët burimorë</h3>
                <ul className="divide-y rounded-md border">
                  {document.attachments.map((source) => (
                    <li key={source.sha256} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
                      <span className="min-w-0 flex-1 wrap-anywhere text-sm">{source.name}</span>
                      <div className="flex gap-1">
                        {/\.pdf$/i.test(source.name) && <Button size="sm" variant="ghost" disabled={busy}
                          aria-label={`Shiko ${source.name}`} onClick={() => void openSource(source, true)}><Eye /> Shiko</Button>}
                        <Button size="sm" variant="ghost" disabled={busy} aria-label={`Shkarko ${source.name}`}
                          onClick={() => void openSource(source, false)}><Download /> Shkarko</Button>
                      </div>
                    </li>
                  ))}
                </ul>
              </section>
            )}
          </>
        ) : !error && <p role="status" className="text-sm text-muted-foreground">Po hapet dokumenti…</p>}
      </DialogContent>
    </Dialog>
  )
}

function Library() {
  const { apiFetch } = useAuth()
  const [project, setProject] = useState(general)
  const [catalog, setCatalog] = useState<LibraryPage>()
  const [projects, setProjects] = useState([general])
  const [offsets, setOffsets] = useState([0])
  const [reload, setReload] = useState(0)
  const [error, setError] = useState(false)
  const [selected, setSelected] = useState<DocumentItem>()
  const offset = offsets.at(-1) ?? 0

  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ project_id: project, offset: String(offset) })
    void apiFetch(`${base}?${query}`, { signal: controller.signal, cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error()
      const result: LibraryPage = await response.json()
      if (!controller.signal.aborted) {
        setCatalog(result)
        setProjects(result.projects)
      }
    }).catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [apiFetch, project, offset, reload])

  function moveTo(nextOffsets: number[]) {
    setCatalog(undefined)
    setError(false)
    setOffsets(nextOffsets)
  }

  return (
    <div className="grid min-w-0 gap-5 lg:grid-cols-[minmax(11rem,1fr)_minmax(0,3.3fr)]">
      <nav aria-label="Koleksionet e Knowledge PX" className="space-y-1">
        <h2 className="mb-2 text-sm font-semibold">Koleksionet</h2>
        {projects.map((id) => (
          <button key={id} type="button" aria-current={project === id ? "location" : undefined} onClick={() => {
            if (id !== project) { setProject(id); moveTo([0]) }
          }} className={cn("block w-full rounded-md px-3 py-2 text-left text-sm wrap-anywhere hover:bg-muted focus-visible:outline-2 focus-visible:outline-ring",
            id === project && "bg-accent font-semibold text-accent-foreground")}>{projectName(id)}</button>
        ))}
      </nav>
      <div className="min-w-0 space-y-5">
        <section className="overflow-hidden rounded-lg border bg-card" aria-label="Knowledge i publikuar">
          <div className="space-y-1 border-b px-4 py-3">
            <h2 className="font-semibold">{projectName(project)}</h2>
            <p className="text-sm text-muted-foreground">Dokumentet e miratuara dhe skedarët e tyre burimorë</p>
          </div>
          {error ? <div className="space-y-2 p-4 text-sm">
            <p role="alert">Dokumentet nuk u ngarkuan.</p>
            <Button variant="outline" size="sm" onClick={() => { setError(false); setReload((value) => value + 1) }}>Provo përsëri</Button>
          </div> : !catalog ? <p role="status" className="p-4 text-sm text-muted-foreground">Po ngarkohet knowledge-i…</p>
            : catalog.documents.length ? (
              <div className="overflow-x-auto">
                <table className="w-full min-w-[680px] text-left text-sm">
                  <thead className="border-b bg-muted/40 text-muted-foreground">
                    <tr>
                      <th scope="col" className="w-12 px-3 py-2.5 text-right font-medium">NR</th>
                      <th scope="col" className="w-44 px-4 py-2.5 font-medium">ID</th>
                      <th scope="col" className="px-4 py-2.5 font-medium">Dokumenti</th>
                      <th scope="col" className="w-24 px-4 py-2.5 font-medium">Versioni</th>
                      <th scope="col" className="w-36 px-4 py-2.5 font-medium">Miratuar më</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y">
                    {catalog.documents.map((doc, index) => (
                      <tr key={doc.id} className="hover:bg-muted/40">
                        <td className="px-3 py-2.5 text-right tabular-nums text-muted-foreground">{offset + index + 1}</td>
                        <td className="px-4 py-2.5 font-mono text-xs whitespace-nowrap">{doc.knowledge_id ?? <span className="font-sans text-muted-foreground">—</span>}</td>
                        <th scope="row" className="px-4 py-2.5 font-medium">
                          <button type="button" onClick={() => setSelected(doc)}
                            className="flex items-start gap-2 text-left hover:underline focus-visible:outline-2 focus-visible:outline-ring">
                            <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                            <KnowledgeName title={doc.title} code={doc.doc_type} />
                            <Eye className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
                          </button>
                        </th>
                        <td className="px-4 py-2.5 tabular-nums">v{doc.version}</td>
                        <td className="px-4 py-2.5 whitespace-nowrap text-muted-foreground">{dates.format(new Date(doc.approval_date))}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            ) : <p className="p-4 text-sm text-muted-foreground">Ende s’ka propozime të publikuara në këtë koleksion.</p>}
          {catalog && (offsets.length > 1 || catalog.next_offset !== null) && (
            <div className="flex justify-end gap-2 border-t p-3">
              <Button variant="outline" size="sm" disabled={offsets.length < 2} onClick={() => moveTo(offsets.slice(0, -1))}>Mbrapa</Button>
              <Button variant="outline" size="sm" disabled={catalog.next_offset === null} onClick={() => {
                if (catalog.next_offset !== null) moveTo([...offsets, catalog.next_offset])
              }}>Tjetra</Button>
            </div>
          )}
        </section>
        {project === general && <StructureTree shared />}
      </div>
      {selected && <PublishedDocument project={project} item={selected} onClose={() => setSelected(undefined)} />}
    </div>
  )
}

/** How many proposals wait for review; read again whenever the view changes. */
function usePendingTotal(reviewer: boolean, view: string) {
  const { apiFetch } = useAuth()
  const [total, setTotal] = useState(0)
  useEffect(() => {
    if (!reviewer) return
    const controller = new AbortController()
    void apiFetch("/knowledge/proposals?status=PENDING&offset=0", { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) return
        const body: { pending_total?: unknown } = await response.json()
        if (!controller.signal.aborted && typeof body.pending_total === "number") setTotal(body.pending_total)
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [apiFetch, reviewer, view])
  return reviewer ? total : 0
}

export function KnowledgeWorkspace() {
  const { user, loading } = useAuth()
  const params = useSearchParams()
  const reviewer = user?.role === "ADMIN" || user?.role === "MANAGER"
  const visible = sections.filter((item) => !("reviewer" in item) || reviewer)
  const requested = params.get("pamja") || ""
  const selected = requested === "propozo" || requested === "ngarko" || visible.some((section) => section.id === requested) ? requested : ""
  const pending = usePendingTotal(reviewer, selected)

  if (loading || !user) return <p role="status" className="text-sm text-muted-foreground">Po kontrollohet qasja…</p>
  return (
    <div className="mx-auto max-w-[1440px] space-y-5">
      <header className="flex flex-wrap items-center justify-between gap-4">
        <div className="space-y-1">
          <h1 className="text-3xl font-semibold tracking-tight">Knowledge PX</h1>
          <p className="text-sm text-muted-foreground">Shfleto knowledge-in e publikuar dhe ndiq propozimet e tua.</p>
        </div>
        <div className="flex flex-wrap gap-2">
          <Button asChild variant="outline">
            <Link href={sectionHref("ngarko")} aria-current={selected === "ngarko" ? "page" : undefined}><Upload /> Ngarkim masiv</Link>
          </Button>
          <Button asChild variant={selected === "propozo" ? "outline" : "default"}>
            <Link href={sectionHref("propozo")} aria-current={selected === "propozo" ? "page" : undefined}><Plus /> Propozo knowledge</Link>
          </Button>
        </div>
      </header>
      <nav aria-label="Pamjet e Knowledge PX" className="flex flex-wrap gap-x-5 gap-y-1 border-b">
        {visible.map(({ id, label, icon: Icon }) => (
          <Link key={id} href={sectionHref(id)} aria-current={id === selected ? "page" : undefined}
            className={cn("-mb-px flex items-center gap-2 border-b-2 border-transparent px-1 py-3 text-sm font-medium text-muted-foreground hover:text-foreground focus-visible:outline-2 focus-visible:outline-ring",
              id === selected && "border-primary text-foreground")}><Icon className="size-4" aria-hidden /> {label}
            {id === "shqyrtim" && pending ? (
              <span className="rounded-full bg-amber-100 px-2 py-0.5 text-xs font-semibold text-amber-900 tabular-nums dark:bg-amber-900/50 dark:text-amber-100"
                aria-label={`${pending} në pritje`}>{pending}</span>
            ) : null}</Link>
        ))}
      </nav>
      {selected === "propozo" ? <div className="max-w-3xl"><IntakeForm key={user.id} /></div>
        : selected === "ngarko" ? <div className="max-w-4xl"><BulkUpload key={user.id} /></div>
        : selected === "te-mijat" ? <section className="space-y-3" aria-label="Propozimet e mia"><ProposalList key="mine" mine /></section>
        : selected === "shqyrtim" ? <section className="space-y-3" aria-label="Për shqyrtim"><ProposalList key="review" /></section>
        : selected === "struktura" ? <StructureTree />
        : <Library />}
    </div>
  )
}
