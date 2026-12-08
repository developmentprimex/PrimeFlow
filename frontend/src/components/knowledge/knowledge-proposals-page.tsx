"use client"

import { useEffect, useRef, useState } from "react"
import { Check, Download, FileText, FolderInput, Loader2, RotateCw, X } from "lucide-react"

import { KnowledgeDestination } from "@/components/knowledge/knowledge-destination"
import { KnowledgeDiff } from "@/components/knowledge/knowledge-diff"
import { KnowledgeName } from "@/components/knowledge/knowledge-name"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { DOC_TYPES, docType, knowledgeTitle, type DocTypeCode } from "@/lib/knowledge-doc-types"

const proposalsPath = "/knowledge/proposals"
const selectClass = "border-input bg-background focus-visible:ring-ring/50 h-9 w-full rounded-md border px-3 text-sm shadow-xs focus-visible:ring-[3px] focus-visible:outline-none disabled:opacity-50"
const statusLabels = { PENDING: "Në pritje", PUBLISHED: "Të publikuara", REJECTED: "Të refuzuara" } as const
type ProposalStatus = keyof typeof statusLabels
type Decision = "APPROVE" | "REJECT"

type Proposal = {
  id: string
  project_id: string
  title: string
  content: string
  reason: string
  source: string | null
  status: ProposalStatus
  submitted_by: string
  created_at: string
  document_id: string | null
  target_path?: string | null
  decided_by: string | null
  decided_at: string | null
  decision_comment: string | null
  revision: number
  kind?: "ADD" | "UPDATE"
  base_version?: number | null
  previous_content?: string | null
  // Names added by PrimeFlow: the person (asked by the AI), the account used, the channel and the reviewer.
  proposer?: string | null
  account_name?: string | null
  channel?: string | null
  decided_by_name?: string | null
  // Knowledge type (DEF, RR, CHK, TRJ, PRM) and the ID given at approval, e.g. PX-RR-001.
  doc_type?: string | null
  knowledge_id?: string | null
  // The name people see in Files (not the internal proposal path); pending: the ID goes in front at approval.
  files_path?: string | null
  files_name_pending?: boolean
}

/** Where the document is (or will be) in Files, with its readable name. */
function FilesDestination({ proposal }: { proposal: Proposal }) {
  if (proposal.files_path) {
    return proposal.files_name_pending
      ? <KnowledgeDestination path={proposal.files_path} label="Destinacioni në Files"
          note={proposal.doc_type ? "Pas miratimit, para emrit vendoset ID-ja (p.sh. PX-RR-006)." : undefined} />
      : <KnowledgeDestination path={proposal.files_path} label="Dokumenti në Files" />
  }
  // An update of a document without a Files copy names the document it changes.
  return proposal.kind === "UPDATE" && proposal.target_path ? <KnowledgeDestination path={proposal.target_path} /> : null
}

type ProposalAttachment = { name: string; sha256: string }
type ProposalDetail = Proposal & { history?: Proposal[]; attachments?: ProposalAttachment[] }
type ProposalPage = { proposals: Proposal[]; next_offset: number | null; pending_total?: number }

const fileName = (path?: string | null) => (path ? path.split("/").pop() || path : "")

function KindBadge({ proposal }: { proposal: Proposal }) {
  if (proposal.kind === "UPDATE") return <Badge variant="outline" className="border-sky-200 bg-sky-50 text-sky-800">Ndryshim</Badge>
  if (proposal.revision > 1) return <Badge variant="outline" className="border-violet-200 bg-violet-50 text-violet-800">Ridërguar v{proposal.revision}</Badge>
  return <Badge variant="outline" className="border-emerald-200 bg-emerald-50 text-emerald-800">I ri</Badge>
}

function ProposerLabel({ proposal }: { proposal: Proposal }) {
  const who = proposal.proposer || "I panjohur"
  const sharedAccount = proposal.account_name && proposal.account_name !== who
  return (
    <span className="block min-w-0">
      <span className="font-medium wrap-anywhere">{who}</span>
      {proposal.channel || sharedAccount ? (
        <span className="block text-xs text-muted-foreground wrap-anywhere">
          {proposal.channel ? `përmes ${proposal.channel}` : null}
          {sharedAccount ? `${proposal.channel ? " · " : ""}llogaria ${proposal.account_name}` : null}
        </span>
      ) : null}
    </span>
  )
}
type Result<T> = { ok: true; value: T; status: number } | { ok: false; error: string; status?: number }

const dateFormatter = new Intl.DateTimeFormat("sq-AL", { dateStyle: "short", timeStyle: "short" })

function dateLabel(value: string) {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? value : dateFormatter.format(date)
}

function ProposalStatusBadge({ status }: { status: ProposalStatus }) {
  if (status === "PUBLISHED") return <Badge className="border-emerald-200 bg-emerald-50 text-emerald-800">Publikuar</Badge>
  if (status === "REJECTED") return <Badge className="border-rose-200 bg-rose-50 text-rose-800">Refuzuar</Badge>
  return <Badge className="border-amber-200 bg-amber-50 text-amber-800">Në pritje</Badge>
}

async function readResult<T>(request: Promise<Response>): Promise<Result<T>> {
  try {
    const response = await request
    const body = await response.json()
    if (response.ok) return { ok: true, value: body as T, status: response.status }
    return {
      ok: false,
      error: typeof body?.detail === "string" ? body.detail : "Veprimi dështoi. Provo përsëri.",
      status: response.status,
    }
  } catch {
    return { ok: false, error: "Lidhja me shërbimin dështoi. Provo përsëri." }
  }
}

function ProposalFacts({ proposal }: { proposal: Proposal }) {
  return (
    <div className="space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2 lg:grid-cols-4">
        <div className="min-w-0"><dt className="text-muted-foreground">Projekti</dt><dd className="break-words font-medium">{proposal.project_id}</dd></div>
        <div className="min-w-0"><dt className="text-muted-foreground">Propozuar nga</dt><dd><ProposerLabel proposal={proposal} /></dd></div>
        <div><dt className="text-muted-foreground">Data e dërgimit</dt><dd>{dateLabel(proposal.created_at)}</dd></div>
        <div><dt className="text-muted-foreground">Veprimi · versioni</dt><dd className="flex flex-wrap items-center gap-2"><KindBadge proposal={proposal} /> v{proposal.revision}</dd></div>
        <div><dt className="text-muted-foreground">Lloji i dokumentit</dt><dd>{docType(proposal.doc_type)?.name ?? "Pa lloj"}</dd></div>
        <div><dt className="text-muted-foreground">ID</dt><dd className="font-mono">{proposal.knowledge_id
          ?? (proposal.doc_type ? <span className="font-sans text-muted-foreground">Jepet pas miratimit</span> : "—")}</dd></div>
      </dl>
      <FilesDestination proposal={proposal} />
    </div>
  )
}

function ProposalText({ proposal, showContent = true }: { proposal: Proposal; showContent?: boolean }) {
  return (
    <div className="space-y-4">
      <ProposalFacts proposal={proposal} />
      {showContent ? (
        <section className="space-y-1">
          <h3 className="text-sm font-semibold">Përmbajtja</h3>
          <div className="max-h-80 overflow-auto rounded-md border bg-muted/30 p-4 text-sm whitespace-pre-wrap wrap-anywhere" tabIndex={0}>{proposal.content}</div>
        </section>
      ) : null}
      <section className="space-y-1">
        <h3 className="text-sm font-semibold">Arsyeja e propozimit</h3>
        <p className="text-sm whitespace-pre-wrap wrap-anywhere">{proposal.reason}</p>
      </section>
      <section className="space-y-1">
        <h3 className="text-sm font-semibold">Burimi</h3>
        <p className="text-sm whitespace-pre-wrap wrap-anywhere">{proposal.source || "Burimi nuk është dhënë."}</p>
      </section>
    </div>
  )
}

function ProposalOutcome({ proposal }: { proposal: Proposal }) {
  if (proposal.status === "PENDING") return null
  return (
    <section className="space-y-2 rounded-md border p-4 text-sm">
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-semibold">Vendimi</h3>
        <ProposalStatusBadge status={proposal.status} />
        {proposal.decided_at ? <span className="text-muted-foreground">{dateLabel(proposal.decided_at)}</span> : null}
      </div>
      {proposal.decided_by ? <p className="wrap-anywhere"><span className="text-muted-foreground">Shqyrtuar nga</span> {proposal.decided_by_name || proposal.decided_by}</p> : null}
      {proposal.decision_comment ? <p className="whitespace-pre-wrap wrap-anywhere">{proposal.decision_comment}</p> : null}
      {proposal.status === "PUBLISHED" && (proposal.files_path || proposal.document_id) ? (
        <p className="wrap-anywhere"><span className="text-muted-foreground">Dokumenti në Files</span> {proposal.files_path ?? proposal.document_id}</p>
      ) : null}
    </section>
  )
}

function ProposalAttachments({ proposalPath, attachments }: { proposalPath: string; attachments: ProposalAttachment[] }) {
  const { apiFetch } = useAuth()
  const [downloading, setDownloading] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState("")

  async function download(attachment: ProposalAttachment) {
    if (downloading) return
    setDownloading(attachment.sha256)
    setDownloadError("")
    try {
      const path = `${proposalPath}/attachments/${encodeURIComponent(attachment.sha256)}`
      const response = await apiFetch(path, { cache: "no-store" })
      if (!response.ok) throw new Error("Attachment download failed")
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = attachment.name
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      setDownloadError("Skedari origjinal nuk u shkarkua. Provo përsëri.")
    } finally {
      setDownloading(null)
    }
  }

  return (
    <section className="space-y-2 rounded-md border p-4 text-sm">
      <h3 className="font-semibold">Skedarët e shtuar ({attachments.length})</h3>
      <ul className="space-y-1">
        {attachments.map((attachment, index) => (
          <li key={`${attachment.sha256}-${index}`}>
            <Button type="button" variant="ghost" size="sm" className="h-auto max-w-full justify-start py-2 text-left whitespace-normal" disabled={Boolean(downloading)}
              aria-label={`Shkarko ${attachment.name}`} onClick={() => void download(attachment)}>
              {downloading === attachment.sha256 ? <Loader2 className="animate-spin" /> : <Download />}
              <span className="min-w-0 wrap-anywhere">{attachment.name}</span>
            </Button>
          </li>
        ))}
      </ul>
      {downloadError ? <p role="alert" className="text-destructive">{downloadError}</p> : null}
    </section>
  )
}

type Comparison = { id: string; label: string; before: string; beforeLabel: string }

function comparisonsFor(proposal: ProposalDetail): Comparison[] {
  const options: Comparison[] = []
  if (proposal.kind === "UPDATE" && typeof proposal.previous_content === "string") {
    const version = proposal.base_version ? ` v${proposal.base_version}` : ""
    options.push({
      id: "document", label: "Me dokumentin aktual", before: proposal.previous_content,
      beforeLabel: `Dokumenti aktual · ${fileName(proposal.target_path)}${version}`,
    })
  }
  const previous = proposal.history?.[0]
  if (previous) {
    options.push({
      id: "revision", label: `Me versionin v${previous.revision} të propozimit`, before: previous.content,
      beforeLabel: `Propozimi v${previous.revision}${previous.status === "REJECTED" ? " (i refuzuar)" : ""}`,
    })
  }
  return options
}

function ProposalComparison({ proposal, options }: { proposal: ProposalDetail; options: Comparison[] }) {
  const [choice, setChoice] = useState(options[0]?.id)
  const current = options.find((option) => option.id === choice) ?? options[0]
  if (!current) return null
  return (
    <section className="space-y-2">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-sm font-semibold">Çfarë ndryshon</h3>
        {options.length > 1 ? (
          <div className="flex flex-wrap gap-2" role="group" aria-label="Krahaso">
            {options.map((option) => (
              <Button key={option.id} type="button" size="sm" variant={option.id === current.id ? "default" : "outline"}
                aria-pressed={option.id === current.id} onClick={() => setChoice(option.id)}>{option.label}</Button>
            ))}
          </div>
        ) : null}
      </div>
      <KnowledgeDiff before={current.before} after={proposal.content} beforeLabel={current.beforeLabel}
        afterLabel={`Propozimi v${proposal.revision}`} />
    </section>
  )
}

type PlacementOptions = { doc_type: string | null; folder: string | null; unit: string; folders: string[] }

/** Before the decision: the reviewer may change the document type and the folder where it is saved. */
function ProposalPlacement({ proposal, proposalPath, disabled, onChanged }: {
  proposal: ProposalDetail
  proposalPath: string
  disabled: boolean
  onChanged: (next: ProposalDetail) => void
}) {
  const { apiFetch } = useAuth()
  const [options, setOptions] = useState<Result<PlacementOptions>>()
  const [type, setType] = useState<DocTypeCode | "">(docType(proposal.doc_type)?.code ?? "")
  const [folder, setFolder] = useState("")
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState("")

  useEffect(() => {
    const controller = new AbortController()
    void readResult<PlacementOptions>(apiFetch(`${proposalPath}/placement`, { cache: "no-store", signal: controller.signal })).then((next) => {
      if (controller.signal.aborted) return
      setOptions(next)
      if (next.ok) setFolder(next.value.folder ?? "")
    })
    return () => controller.abort()
  }, [apiFetch, proposalPath])

  if (!options) return <p role="status" className="text-sm text-muted-foreground">Po ngarkohen dosjet…</p>
  if (!options.ok) return <p role="alert" className="text-sm text-destructive">Dosjet nuk u ngarkuan: {options.error}</p>
  const { unit, folders } = options.value
  const typeFolder = docType(type)?.folder
  const changed = type !== (docType(proposal.doc_type)?.code ?? "") || folder !== (options.value.folder ?? "")

  async function save() {
    if (!type || saving) return
    setSaving(true)
    setMessage("")
    const next = await readResult<ProposalDetail>(apiFetch(`${proposalPath}/placement`, {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ revision: proposal.revision, doc_type: type, folder }),
    }))
    setSaving(false)
    if (!next.ok) {
      setMessage(next.error)
      return
    }
    setOptions((current) => current?.ok ? { ...current, value: { ...current.value, doc_type: type, folder: folder || null } } : current)
    setMessage("U ruajt. Dokumenti publikohet aty pas miratimit.")
    onChanged(next.value)
  }

  return (
    <section className="space-y-3 rounded-md border p-4" aria-labelledby="proposal-placement-title">
      <div>
        <h3 id="proposal-placement-title" className="flex items-center gap-2 text-sm font-medium"><FolderInput className="size-4" aria-hidden="true" />Lloji dhe vendi në Files</h3>
        <p className="text-xs text-muted-foreground">Ndryshoji para se ta miratosh ose refuzosh. ID-ja jepet sipas llojit (p.sh. PX-BRM-002).</p>
      </div>
      <div className="grid gap-3 sm:grid-cols-[14rem_minmax(0,1fr)]">
        <div className="space-y-1">
          <label htmlFor="placement-type" className="text-xs text-muted-foreground">Lloji</label>
          <select id="placement-type" className={selectClass} value={type} disabled={disabled || saving}
            onChange={(event) => setType(event.target.value as DocTypeCode)}>
            {!type ? <option value="">Zgjidh llojin</option> : null}
            {DOC_TYPES.map((item) => <option key={item.code} value={item.code}>{item.code} · {item.name}</option>)}
          </select>
        </div>
        <div className="min-w-0 space-y-1">
          <label htmlFor="placement-folder" className="text-xs text-muted-foreground">Ku ruhet</label>
          <select id="placement-folder" className={selectClass} value={folder} disabled={disabled || saving}
            onChange={(event) => setFolder(event.target.value)}>
            <option value="">Dosja e llojit: {unit}/{typeFolder ?? "…"}</option>
            {folder && !folders.includes(folder) ? <option value={folder}>{unit}/{folder}</option> : null}
            {folders.map((item) => <option key={item} value={item}>{unit}/{item}</option>)}
          </select>
        </div>
      </div>
      <div className="flex flex-wrap items-center gap-3">
        <Button size="sm" variant="outline" disabled={disabled || saving || !changed || !type} onClick={() => void save()}>
          {saving ? <Loader2 className="animate-spin" /> : <Check />} {saving ? "Po ruhet…" : "Ruaj llojin dhe vendin"}
        </Button>
        {message ? <span role="status" className="text-sm">{message}</span> : null}
      </div>
      <p className="text-xs text-muted-foreground">Një dosje e re krijohet te Dosjet e serverit; pastaj shfaqet këtu.</p>
    </section>
  )
}

function ProposalReview({ summary, onClose, onDecision, mine }: {
  summary: Proposal
  onClose: () => void
  onDecision: () => void
  mine: boolean
}) {
  const { apiFetch } = useAuth()
  const [result, setResult] = useState<Result<ProposalDetail>>()
  const [reload, setReload] = useState(0)
  const [comment, setComment] = useState("")
  const [saving, setSaving] = useState<Decision | null>(null)
  const [decisionError, setDecisionError] = useState("")
  const [stale, setStale] = useState(false)
  const [outcome, setOutcome] = useState("")
  const rejectionComment = useRef<HTMLTextAreaElement>(null)
  const proposal = result?.ok ? result.value : undefined
  const comparisons = proposal ? comparisonsFor(proposal) : []
  const proposalPath =`${mine ? "/knowledge/intake/mine" : proposalsPath}/${summary.id}`

  useEffect(() => {
    const controller = new AbortController()
    void readResult<ProposalDetail>(apiFetch(proposalPath, { cache: "no-store", signal: controller.signal })).then((next) => {
      if (!controller.signal.aborted) setResult(next)
    })
    return () => controller.abort()
  }, [apiFetch, proposalPath, reload])

  function refreshProposal() {
    setResult(undefined)
    setComment("")
    setDecisionError("")
    setStale(false)
    setReload((previous) => previous + 1)
  }

  async function decide(decision: Decision) {
    if (!proposal || saving || stale) return
    if (decision === "REJECT" && !comment.trim()) {
      setDecisionError("Shkruaj arsyen e refuzimit.")
      rejectionComment.current?.focus()
      return
    }
    setSaving(decision)
    setDecisionError("")
    const next = await readResult<ProposalDetail>(apiFetch(`${proposalPath}/decision`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ decision, comment: comment.trim(), revision: proposal.revision }),
    }))
    setSaving(null)
    if (next.ok) {
      setResult({
        ...next,
        value: {
          ...next.value,
          history: next.value.history ?? proposal.history,
          attachments: next.value.attachments ?? proposal.attachments,
          target_path: next.value.target_path ?? proposal.target_path,
        },
      })
      setOutcome(decision === "APPROVE" ? "Propozimi u publikua." : "Propozimi u refuzua.")
      onDecision()
    } else {
      setDecisionError(next.error)
      if (next.status === 409 || next.status === 404) {
        setStale(true)
        onDecision()
      }
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !saving) onClose() }}>
      <DialogContent className="max-h-[92dvh] overflow-y-auto sm:max-w-6xl" showCloseButton={!saving}>
        <DialogHeader>
          <DialogTitle className="pr-5 wrap-anywhere">
            {knowledgeTitle(proposal?.title ?? summary.title, proposal?.doc_type ?? summary.doc_type)}
            {(proposal?.knowledge_id ?? summary.knowledge_id) ? <span className="ml-2 font-mono text-sm font-normal text-muted-foreground">{proposal?.knowledge_id ?? summary.knowledge_id}</span> : null}
          </DialogTitle>
          <DialogDescription>{mine ? "Detajet e propozimit tënd" : "Shqyrtimi i propozimit për Knowledge PX"}</DialogDescription>
        </DialogHeader>
        {result?.ok === false ? (
          <div role="alert" className="space-y-3 text-sm">
            <p>{result.error}</p>
            <Button variant="outline" onClick={refreshProposal}>Provo përsëri</Button>
          </div>
        ) : !proposal ? (
          <p role="status" className="text-sm text-muted-foreground">Po ngarkohet propozimi…</p>
        ) : (
          <>
            {comparisons.length ? (
              <>
                <ProposalText proposal={proposal} showContent={false} />
                <ProposalComparison proposal={proposal} options={comparisons} />
              </>
            ) : (
              <>
                <p className="text-sm text-muted-foreground">Dokument i ri: i gjithë teksti më poshtë shtohet te Knowledge.</p>
                <ProposalText proposal={proposal} />
              </>
            )}
            {proposal.attachments?.length ? <ProposalAttachments proposalPath={proposalPath} attachments={proposal.attachments} /> : null}
            <ProposalOutcome proposal={proposal} />
            {outcome ? <p role="status" className="text-sm font-medium">{outcome}</p> : null}
            {proposal.history?.length ? (
              <details className="rounded-md border p-4 text-sm">
                <summary className="cursor-pointer font-medium">Versionet e mëparshme ({proposal.history.length})</summary>
                <div className="mt-3 space-y-3">
                  {proposal.history.map((version) => (
                    <details key={version.revision} className="border-t pt-3">
                      <summary className="cursor-pointer font-medium wrap-anywhere">Versioni {version.revision} · {knowledgeTitle(version.title, version.doc_type ?? proposal.doc_type)}</summary>
                      <div className="mt-3 space-y-3">
                        <ProposalText proposal={version} />
                        <ProposalOutcome proposal={version} />
                      </div>
                    </details>
                  ))}
                </div>
              </details>
            ) : null}
            {!mine && proposal.status === "PENDING" && proposal.kind !== "UPDATE" && !stale ? (
              <ProposalPlacement proposal={proposal} proposalPath={proposalPath} disabled={Boolean(saving)}
                onChanged={(next) => setResult({ ok: true, status: 200, value: {
                  ...proposal, ...next, history: next.history ?? proposal.history, attachments: next.attachments ?? proposal.attachments,
                } })} />
            ) : null}
            {!mine && proposal.status === "PENDING" ? (
              <>
                <div className="space-y-2 border-t pt-4">
                  <label htmlFor="proposal-decision-comment" className="text-sm font-medium">Komenti i vendimit</label>
                  <Textarea id="proposal-decision-comment" ref={rejectionComment} value={comment} rows={3} maxLength={2000}
                    aria-describedby="proposal-comment-help" disabled={Boolean(saving) || stale} onChange={(event) => setComment(event.target.value)} />
                  <p id="proposal-comment-help" className="text-xs text-muted-foreground">Komenti është i detyrueshëm për refuzim.</p>
                  {decisionError ? <p role="alert" className="text-sm text-destructive">{decisionError}</p> : null}
                </div>
                <DialogFooter>
                  {stale ? (
                    <Button onClick={refreshProposal}><RotateCw /> Rifresko propozimin</Button>
                  ) : (
                    <>
                      <Button variant="destructive" disabled={Boolean(saving)} onClick={() => void decide("REJECT")}>
                        <X /> {saving === "REJECT" ? "Po refuzohet…" : "Refuzo"}
                      </Button>
                      <Button disabled={Boolean(saving)} onClick={() => void decide("APPROVE")}>
                        <Check /> {saving === "APPROVE" ? "Po publikohet…" : "Mirato dhe publiko"}
                      </Button>
                    </>
                  )}
                </DialogFooter>
              </>
            ) : <DialogFooter><Button variant="outline" onClick={onClose}>Mbyll</Button></DialogFooter>}
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}

export function ProposalList({ mine = false }: { mine?: boolean }) {
  const { apiFetch } = useAuth()
  const [status, setStatus] = useState<ProposalStatus>("PENDING")
  const [offsets, setOffsets] = useState([0])
  const [reload, setReload] = useState(0)
  const [result, setResult] = useState<Result<ProposalPage>>()
  const [selected, setSelected] = useState<Proposal>()
  const filters = useRef<HTMLDivElement>(null)
  const offset = offsets[offsets.length - 1]

  useEffect(() => {
    const controller = new AbortController()
    const query = new URLSearchParams({ offset: String(offset) })
    if (!mine) query.set("status", status)
    const path = mine ? "/knowledge/intake/mine" : proposalsPath
    void readResult<ProposalPage>(apiFetch(`${path}?${query}`, { cache: "no-store", signal: controller.signal })).then((next) => {
      if (!controller.signal.aborted) setResult(next)
    })
    return () => controller.abort()
  }, [apiFetch, status, offset, reload, mine])

  function refreshList() {
    setResult(undefined)
    setOffsets([0])
    setReload((previous) => previous + 1)
  }

  function closeReview() {
    setSelected(undefined)
    requestAnimationFrame(() => filters.current?.querySelector<HTMLButtonElement>("[aria-pressed='true']")?.focus())
  }

  const nextOffset = result?.ok ? result.value.next_offset : null
  // "Mine" mixes statuses; the review list shows the reviewer once a proposal is decided.
  const decided = mine || status !== "PENDING"
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        {!mine && <div ref={filters} className="flex flex-wrap gap-2" role="group" aria-label="Filtro sipas statusit">
          {(Object.keys(statusLabels) as ProposalStatus[]).map((filter) => (
            <Button key={filter} size="sm" variant={filter === status ? "default" : "outline"} aria-pressed={filter === status} onClick={() => {
              if (filter !== status) {
                setStatus(filter)
                refreshList()
              }
            }}>{statusLabels[filter]}{filter === "PENDING" && result?.ok && typeof result.value.pending_total === "number"
              ? ` (${result.value.pending_total})` : ""}</Button>
          ))}
        </div>}
        <Button variant="outline" size="sm" onClick={refreshList}><RotateCw /> Rifresko</Button>
      </div>
      <div className="overflow-auto rounded-lg border bg-card" aria-busy={!result}>
        {result?.ok === false ? (
          <p role="alert" className="p-6 text-sm">{result.error}</p>
        ) : !result ? (
          <p role="status" className="p-6 text-sm text-muted-foreground">Po ngarkohen propozimet…</p>
        ) : result.value.proposals.length ? (
          <table className="w-full min-w-[900px] text-left text-sm">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr>
                <th scope="col" className="w-12 px-3 py-3 text-right font-medium">NR</th>
                <th scope="col" className="px-4 py-3 font-medium">Propozimi</th>
                <th scope="col" className="px-4 py-3 font-medium">Lloji · veprimi</th>
                <th scope="col" className="px-4 py-3 font-medium">Projekti</th>
                <th scope="col" className="px-4 py-3 font-medium">Propozuar nga</th>
                <th scope="col" className="px-4 py-3 font-medium">Dërguar më</th>
                {decided ? <th scope="col" className="px-4 py-3 font-medium">Shqyrtuar nga</th> : null}
                <th scope="col" className="px-4 py-3 font-medium">Statusi</th>
              </tr>
            </thead>
            <tbody className="divide-y">
              {result.value.proposals.map((proposal, index) => (
                <tr key={proposal.id} className="hover:bg-muted/30">
                  <td className="px-3 py-3 text-right align-top tabular-nums text-muted-foreground">{offset + index + 1}</td>
                  <th scope="row" className="max-w-96 px-4 py-3 align-top font-medium">
                    <button type="button" className="flex items-start gap-2 text-left hover:underline" onClick={() => setSelected(proposal)}>
                      <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" />
                      <KnowledgeName title={proposal.title} code={proposal.doc_type} knowledgeId={proposal.knowledge_id}
                        pendingId={proposal.status === "PENDING"}
                        detail={proposal.kind === "UPDATE" && !proposal.knowledge_id && proposal.target_path ? fileName(proposal.target_path) : undefined} />
                    </button>
                  </th>
                  <td className="px-4 py-3 align-top">
                    <span className="flex flex-col items-start gap-1">
                      {docType(proposal.doc_type) ? <span>{docType(proposal.doc_type)?.name}</span> : null}
                      <KindBadge proposal={proposal} />
                    </span>
                  </td>
                  <td className="px-4 py-3 align-top wrap-anywhere">{proposal.project_id}</td>
                  <td className="max-w-56 px-4 py-3 align-top"><ProposerLabel proposal={proposal} /></td>
                  <td className="px-4 py-3 align-top whitespace-nowrap">{dateLabel(proposal.created_at)}</td>
                  {decided ? <td className="px-4 py-3 align-top wrap-anywhere">{proposal.decided_by_name || "—"}</td> : null}
                  <td className="px-4 py-3 align-top"><ProposalStatusBadge status={proposal.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="p-6 text-sm text-muted-foreground">{mine ? "Ende nuk ke dërguar propozime." : "Nuk ka propozime me këtë status."}</p>
        )}
      </div>
      {offsets.length > 1 || typeof nextOffset === "number" ? (
        <div className="flex justify-end gap-2">
          <Button size="sm" variant="outline" disabled={offsets.length < 2} onClick={() => { setResult(undefined); setOffsets(offsets.slice(0, -1)) }}>Faqja e mëparshme</Button>
          <Button size="sm" variant="outline" disabled={typeof nextOffset !== "number"} onClick={() => {
            if (typeof nextOffset === "number") {
              setResult(undefined)
              setOffsets([...offsets, nextOffset])
            }
          }}>Faqja tjetër</Button>
        </div>
      ) : null}
      {selected ? <ProposalReview summary={selected} onClose={closeReview} onDecision={refreshList} mine={mine} /> : null}
    </>
  )
}
