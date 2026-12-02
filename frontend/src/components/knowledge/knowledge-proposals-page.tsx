"use client"

import { useEffect, useRef, useState } from "react"
import { Check, Download, FileText, Loader2, RotateCw, X } from "lucide-react"

import { KnowledgeDestination } from "@/components/knowledge/knowledge-destination"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"

const proposalsPath = "/knowledge/proposals"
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
}

type ProposalAttachment = { name: string; sha256: string }
type ProposalDetail = Proposal & { history?: Proposal[]; attachments?: ProposalAttachment[] }
type ProposalPage = { proposals: Proposal[]; next_offset: number | null }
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

function ProposalText({ proposal }: { proposal: Proposal }) {
  return (
    <div className="space-y-4">
      <dl className="grid gap-3 text-sm sm:grid-cols-2">
        <div className="min-w-0"><dt className="text-muted-foreground">Projekti</dt><dd className="break-words font-medium">{proposal.project_id}</dd></div>
        <div className="min-w-0"><dt className="text-muted-foreground">Dërguar nga</dt><dd className="break-words font-medium">{proposal.submitted_by}</dd></div>
        <div><dt className="text-muted-foreground">Data e dërgimit</dt><dd>{dateLabel(proposal.created_at)}</dd></div>
        <div><dt className="text-muted-foreground">Versioni</dt><dd>{proposal.revision}</dd></div>
      </dl>
      {proposal.target_path ? <KnowledgeDestination path={proposal.target_path} /> : null}
      <section className="space-y-1">
        <h3 className="text-sm font-semibold">Përmbajtja</h3>
        <div className="max-h-80 overflow-auto rounded-md border bg-muted/30 p-4 text-sm whitespace-pre-wrap wrap-anywhere" tabIndex={0}>{proposal.content}</div>
      </section>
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
      {proposal.decided_by ? <p className="wrap-anywhere"><span className="text-muted-foreground">Shqyrtuar nga</span> {proposal.decided_by}</p> : null}
      {proposal.decision_comment ? <p className="whitespace-pre-wrap wrap-anywhere">{proposal.decision_comment}</p> : null}
      {proposal.document_id ? <p className="wrap-anywhere"><span className="text-muted-foreground">Dokumenti</span> {proposal.document_id}</p> : null}
    </section>
  )
}

function ProposalAttachments({ proposalId, attachments }: { proposalId: string; attachments: ProposalAttachment[] }) {
  const { apiFetch } = useAuth()
  const [downloading, setDownloading] = useState<string | null>(null)
  const [downloadError, setDownloadError] = useState("")

  async function download(attachment: ProposalAttachment) {
    if (downloading) return
    setDownloading(attachment.sha256)
    setDownloadError("")
    try {
      const path = `${proposalsPath}/${encodeURIComponent(proposalId)}/attachments/${encodeURIComponent(attachment.sha256)}`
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
      <h3 className="font-semibold">Skedarët origjinalë</h3>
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

function ProposalReview({ summary, onClose, onDecision }: {
  summary: Proposal
  onClose: () => void
  onDecision: () => void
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
  const proposalPath = `${proposalsPath}/${summary.id}`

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
      <DialogContent className="sm:max-w-3xl" showCloseButton={!saving}>
        <DialogHeader>
          <DialogTitle className="pr-5 wrap-anywhere">{proposal?.title ?? summary.title}</DialogTitle>
          <DialogDescription>Shqyrtimi i propozimit për Knowledge PX</DialogDescription>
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
            <ProposalText proposal={proposal} />
            {proposal.attachments?.length ? <ProposalAttachments proposalId={proposal.id} attachments={proposal.attachments} /> : null}
            <ProposalOutcome proposal={proposal} />
            {outcome ? <p role="status" className="text-sm font-medium">{outcome}</p> : null}
            {proposal.history?.length ? (
              <details className="rounded-md border p-4 text-sm">
                <summary className="cursor-pointer font-medium">Versionet e mëparshme ({proposal.history.length})</summary>
                <div className="mt-3 space-y-3">
                  {proposal.history.map((version) => (
                    <details key={version.revision} className="border-t pt-3">
                      <summary className="cursor-pointer font-medium wrap-anywhere">Versioni {version.revision} · {version.title}</summary>
                      <div className="mt-3 space-y-3">
                        <ProposalText proposal={version} />
                        <ProposalOutcome proposal={version} />
                      </div>
                    </details>
                  ))}
                </div>
              </details>
            ) : null}
            {proposal.status === "PENDING" ? (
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

function ProposalList() {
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
    const query = new URLSearchParams({ status, offset: String(offset) })
    void readResult<ProposalPage>(apiFetch(`${proposalsPath}?${query}`, { cache: "no-store", signal: controller.signal })).then((next) => {
      if (!controller.signal.aborted) setResult(next)
    })
    return () => controller.abort()
  }, [apiFetch, status, offset, reload])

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
  return (
    <>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div ref={filters} className="flex flex-wrap gap-2" role="group" aria-label="Filtro sipas statusit">
          {(Object.keys(statusLabels) as ProposalStatus[]).map((filter) => (
            <Button key={filter} size="sm" variant={filter === status ? "default" : "outline"} aria-pressed={filter === status} onClick={() => {
              if (filter !== status) {
                setStatus(filter)
                refreshList()
              }
            }}>{statusLabels[filter]}</Button>
          ))}
        </div>
        <Button variant="outline" size="sm" onClick={refreshList}><RotateCw /> Rifresko</Button>
      </div>
      <div className="overflow-auto rounded-lg border bg-card" aria-busy={!result}>
        {result?.ok === false ? (
          <p role="alert" className="p-6 text-sm">{result.error}</p>
        ) : !result ? (
          <p role="status" className="p-6 text-sm text-muted-foreground">Po ngarkohen propozimet…</p>
        ) : result.value.proposals.length ? (
          <table className="w-full min-w-[620px] text-left text-sm">
            <thead className="border-b bg-muted/40 text-muted-foreground">
              <tr><th scope="col" className="px-4 py-3 font-medium">Propozimi</th><th scope="col" className="px-4 py-3 font-medium">Projekti</th><th scope="col" className="px-4 py-3 font-medium">Dërguar më</th><th scope="col" className="px-4 py-3 font-medium">Statusi</th></tr>
            </thead>
            <tbody className="divide-y">
              {result.value.proposals.map((proposal) => (
                <tr key={proposal.id} className="hover:bg-muted/30">
                  <th scope="row" className="max-w-96 px-4 py-3 font-medium">
                    <button type="button" className="flex items-start gap-2 text-left wrap-anywhere hover:underline" onClick={() => setSelected(proposal)}>
                      <FileText className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden="true" /> {proposal.title}
                    </button>
                  </th>
                  <td className="px-4 py-3">{proposal.project_id}</td>
                  <td className="px-4 py-3 whitespace-nowrap">{dateLabel(proposal.created_at)}</td>
                  <td className="px-4 py-3"><ProposalStatusBadge status={proposal.status} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        ) : (
          <p className="p-6 text-sm text-muted-foreground">Nuk ka propozime me këtë status.</p>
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
      {selected ? <ProposalReview summary={selected} onClose={closeReview} onDecision={refreshList} /> : null}
    </>
  )
}

export function KnowledgeProposalsPage() {
  const { user, loading } = useAuth()
  const allowed = user?.role === "ADMIN" || user?.role === "MANAGER"

  return (
    <div className="mx-auto max-w-[1600px] space-y-5">
      <header>
        <p className="text-xs font-semibold uppercase tracking-wider text-muted-foreground">Knowledge PX</p>
        <h1 className="text-2xl font-bold tracking-tight">Propozimet</h1>
        {allowed ? <p className="mt-1 text-sm text-muted-foreground">Shqyrto propozimet për publikim në Knowledge PX.</p> : null}
      </header>
      {loading ? <p role="status" className="text-sm text-muted-foreground">Po kontrollohet qasja…</p> : allowed ? <ProposalList /> : <p role="alert" className="text-sm">Kjo faqe është vetëm për menaxherët dhe administratorët.</p>}
    </div>
  )
}
