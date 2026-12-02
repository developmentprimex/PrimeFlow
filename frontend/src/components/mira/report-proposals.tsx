"use client"

import { createContext, useCallback, useContext, useEffect, useState, type ReactNode } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { dailyRlzReasonLabel, TASK_POSTPONEMENT_REASONS } from "@/lib/daily-rlz-ui"
import { json } from "@/lib/mira"

type Proposal = {
  id: string; meeting_id: string; meeting_title: string; source_url: string; speaker: string
  reference: string; reason: string; comment: string; continuation: "" | "PO" | "JO"
  meeting_date: string; reports: ("M2" | "M3")[]
  partial?: boolean
  task_id: string | null; task_title: string | null; suggested_task_id?: string; suggested_task_title?: string
  reference_url?: string | null
}
type Inbox = { items: Proposal[]; has_more: boolean; recordings: { id: string; title: string }[] }
const changed = "mira-report-proposal-changed"
const ReportProposals = createContext<Proposal[]>([])

function notifyChanged(day: string) {
  window.dispatchEvent(new CustomEvent(changed, { detail: day }))
  try { localStorage.setItem(changed, JSON.stringify({ day, nonce: crypto.randomUUID() })) } catch {}
}

function subscribeToChanges(day: string, refresh: () => void) {
  const local = (event: Event) => { if ((event as CustomEvent<string>).detail === day) refresh() }
  const otherTab = (event: StorageEvent) => {
    if (event.key !== changed || !event.newValue) return
    try { if (JSON.parse(event.newValue).day === day) refresh() } catch {}
  }
  window.addEventListener(changed, local)
  window.addEventListener("storage", otherTab)
  return () => {
    window.removeEventListener(changed, local)
    window.removeEventListener("storage", otherTab)
  }
}

function useInbox(day: string, status: string, enabled: boolean, offset?: number) {
  const { apiFetch } = useAuth()
  const [inbox, setInbox] = useState<Inbox | null>(null)
  const [error, setError] = useState("")
  const [version, reload] = useState(0)
  useEffect(() => enabled ? subscribeToChanges(day, () => reload(v => v + 1)) : undefined, [day, enabled])
  useEffect(() => {
    if (!enabled) return
    let active = true
    async function load() {
      try {
        const read = async (index: number) => json<Inbox>(await apiFetch(
          `/mira/report-proposals?day=${day}&status=${status}&offset=${index}`))
        const first = await read(offset ?? 0)
        const items = [...first.items]
        let more = first.has_more
        for (let index = 50; active && offset === undefined && more; index += 50) {
          const page = await read(index)
          items.push(...page.items)
          more = page.has_more
        }
        if (active) { setInbox({ ...first, items }); setError("") }
      } catch (error) {
        if (active) setError(error instanceof Error ? error.message : "Propozimet nuk u ngarkuan.")
      }
    }
    void load()
    return () => { active = false }
  }, [apiFetch, day, enabled, offset, status, version])
  return { inbox, error }
}

const pathFor = (id: string) => `/mira/meeting-catalog/discord/${id}/task-comments`

function ProposalCard({ item, taskId }: { item: Proposal; taskId?: string }) {
  const { apiFetch } = useAuth()
  const [editing, setEditing] = useState(false)
  const selected = item.suggested_task_id
  const [reason, setReason] = useState(item.reason)
  const [comment, setComment] = useState(item.comment)
  const [continuation, setContinuation] = useState(item.continuation)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [done, setDone] = useState(false)
  const path = pathFor(item.meeting_id)

  async function act(action: "save" | "dismiss") {
    setBusy(true)
    setError("")
    try {
      if (action === "save") {
        await json(await apiFetch(`${path}/${item.id}`, { method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ task_id: selected, reason, comment, continuation }) }))
      } else {
        await json(await apiFetch(`/mira/report-proposals/${item.meeting_id}/${item.id}/dismiss`, { method: "POST" }))
      }
      setDone(true)
      notifyChanged(item.meeting_date)
    } catch (error) {
      setError(error instanceof Error ? error.message : "Veprimi nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  if (done) return null
  return <div className="space-y-2 rounded-md border border-violet-200 bg-background p-3 text-sm text-foreground">
    {!taskId && <p className="font-semibold">{item.task_title || item.suggested_task_title || item.reference}</p>}
    <p className="font-semibold">{item.task_id ? "Përditësim i aprovuar" : "Mira propozon"}</p>
    {!editing && <dl className="grid gap-x-4 gap-y-1.5 rounded-md bg-muted/60 px-2.5 py-2 sm:grid-cols-[max-content_minmax(0,1fr)]">
      <dt className="font-semibold">{item.task_id ? "Arsyeja" : "Arsyeja e propozuar"}</dt>
      <dd className={reason ? "text-foreground" : "text-muted-foreground"}>{dailyRlzReasonLabel(reason) || "Pa arsye"}</dd>
      <dt className="font-semibold">{item.task_id ? "Komenti" : "Komenti i propozuar"}</dt>
      <dd className="whitespace-pre-wrap break-words">{comment}</dd>
      {continuation && <><dt className="font-semibold">Vazhdon në PM</dt><dd>{continuation === "PO" ? "Po" : "Jo"}</dd></>}
    </dl>}
    <div className="flex flex-wrap gap-x-3 text-xs">
      <Link className="underline" href={item.source_url}>Shiko burimin · {item.speaker}</Link>
      {item.reference_url && <Link className="underline" href={item.reference_url}>Konteksti i detyrës</Link>}
      {item.partial && <span className="text-muted-foreground">Transkript i pjesshëm</span>}
      {!taskId && item.reports.map(report => <Link key={report} className="underline"
        href={`/${report.toLowerCase()}-reporting-points?date=${item.meeting_date}`}>Hap te {report} PIKAT</Link>)}
    </div>
    {!item.task_id && <>
      {editing && <div className="flex flex-wrap gap-2">
        <label className="flex flex-col gap-1 font-medium">Arsyeja e propozuar
        <select className="rounded-md border bg-background p-1 font-normal" value={reason} onChange={e => setReason(e.target.value)}>
          <option value="">Pa arsye</option>
          {TASK_POSTPONEMENT_REASONS.map(([code, label]) => <option value={code} key={code}>{label}</option>)}
        </select></label>
        <label className="flex flex-col gap-1 font-medium">Vazhdon në PM
        <select className="rounded-md border bg-background p-1 font-normal" value={continuation} onChange={e => setContinuation(e.target.value as Proposal["continuation"])}>
          <option value="">PM pa përgjigje</option><option value="PO">Vazhdon në PM</option><option value="JO">Nuk vazhdon në PM</option>
        </select></label>
        <label className="flex w-full flex-col gap-1 font-medium">Komenti i propozuar
          <textarea className="w-full rounded-md border bg-background p-2 font-normal" value={comment} maxLength={500} onChange={e => setComment(e.target.value)} />
        </label>
      </div>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy || !selected || !comment.trim()} onClick={() => void act("save")}>Aprovo</Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditing(value => !value)}>{editing ? "Mbyll redaktimin" : "Ndrysho"}</Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("dismiss")}>Hiqe</Button>
      </div>
    </>}
    {error && <p role="alert" className="text-destructive">{error}</p>}
  </div>
}

export function ReportProposalScope({ day, enabled, onApproved, children }: {
  day: string; enabled: boolean; onApproved: () => void; children: ReactNode
}) {
  const { inbox } = useInbox(day, "pending", enabled)
  useEffect(() => enabled ? subscribeToChanges(day, onApproved) : undefined, [day, enabled, onApproved])
  return <ReportProposals.Provider value={enabled ? inbox?.items ?? [] : []}>{children}</ReportProposals.Provider>
}

export function ReportProposalForTask({ taskId }: { taskId?: string }) {
  const proposals = useContext(ReportProposals)
  if (!taskId) return null
  return proposals.filter(item => item.suggested_task_id === taskId).map(item =>
    <div className="mt-2" key={`${item.meeting_id}/${item.id}`}><ProposalCard item={item} taskId={taskId} /></div>)
}

export function MiraReportInbox({ day }: { day: string }) {
  const { apiFetch } = useAuth()
  const [status, setStatus] = useState("pending")
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState("")
  const [analysisError, setAnalysisError] = useState("")
  const { inbox, error } = useInbox(day, status, true, offset)
  async function analyze(id: string) {
    setBusy(id)
    setAnalysisError("")
    try {
      await json(await apiFetch(pathFor(id), { method: "POST" }))
      notifyChanged(day)
    } catch (error) {
      setAnalysisError(error instanceof Error ? error.message : "Analiza dështoi. Provo përsëri.")
    } finally {
      setBusy("")
    }
  }
  return <section className="space-y-3">
    <select aria-label="Gjendja" className="rounded-md border bg-background p-2" value={status} onChange={e => { setStatus(e.target.value); setOffset(0) }}>
      <option value="pending">Për aprovim</option><option value="saved">Të aprovuara</option>
    </select>
    {(error || analysisError) && <p role="alert" className="text-destructive">{error || analysisError}</p>}
    {!inbox && !error && <p role="status">Duke ngarkuar propozimet…</p>}
    {inbox?.items.map(item => <ProposalCard key={`${item.meeting_id}/${item.id}`} item={item} />)}
    {inbox && !inbox.items.length && <p className="text-sm text-muted-foreground">Nuk ka propozime për këtë datë dhe gjendje.</p>}
    {(offset > 0 || inbox?.has_more) && <div className="flex gap-2">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(value => value - 50)}>Mëparshëm</Button>
      <Button variant="outline" disabled={!inbox?.has_more} onClick={() => setOffset(value => value + 50)}>Tjetër</Button>
    </div>}
    {status === "pending" && !!inbox?.recordings.length && <div className="space-y-2">
      <h2 className="font-semibold">Regjistrime 1H për analizë</h2>
      {inbox.recordings.map(recording => <div key={recording.id} className="flex flex-wrap items-center gap-2">
        <span>{recording.title}</span>
        <Button size="sm" variant="outline" disabled={!!busy} onClick={() => void analyze(recording.id)}>
          {busy === recording.id ? "Duke analizuar…" : "Analizo transkriptin"}
        </Button>
      </div>)}
    </div>}
  </section>
}
