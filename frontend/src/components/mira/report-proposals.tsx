"use client"

import { createContext, useContext, useEffect, useState, type ReactNode } from "react"
import Link from "next/link"
import { AssignMiraComment } from "@/components/mira/comment-inbox"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"
import { dailyRlzReasonLabel, TASK_POSTPONEMENT_REASONS } from "@/lib/daily-rlz-ui"
import { formatDateDMY } from "@/lib/dates"
import { json } from "@/lib/mira"

type Proposal = {
  id: string; meeting_id: string; meeting_title: string; source_url: string; speaker: string
  reference: string; reason: string; comment: string; continuation: "" | "PO" | "JO"
  meeting_date: string; reports: ("M2" | "M3")[]
  partial?: boolean
  task_id: string | null; task_title: string | null; suggested_task_id?: string; suggested_task_title?: string
  reference_url?: string | null
  meeting_kind?: "1h" | "development"
}
type MeetingKind = "all" | "1h" | "development"
type Inbox = { items: Proposal[]; has_more: boolean; recordings: { id: string; title: string }[] }
const changed = "mira-report-proposal-changed"
const ReportProposals = createContext<Proposal[]>([])

function notifyChanged(day: string) {
  window.dispatchEvent(new CustomEvent(changed, { detail: day }))
  try { localStorage.setItem(changed, JSON.stringify({ day, nonce: crypto.randomUUID() })) } catch {}
}

function subscribeToChanges(day: string, refresh: () => void) {
  const local = (event: Event) => { if (!day || (event as CustomEvent<string>).detail === day) refresh() }
  const otherTab = (event: StorageEvent) => {
    if (event.key !== changed || !event.newValue) return
    try { if (!day || JSON.parse(event.newValue).day === day) refresh() } catch {}
  }
  window.addEventListener(changed, local)
  window.addEventListener("storage", otherTab)
  return () => {
    window.removeEventListener(changed, local)
    window.removeEventListener("storage", otherTab)
  }
}

function useInbox(day: string, status: string, enabled: boolean, offset?: number, kind: MeetingKind = "1h") {
  const { apiFetch } = useAuth()
  const [result, setResult] = useState<{ key: string; inbox: Inbox } | null>(null)
  const [error, setError] = useState("")
  const [version, reload] = useState(0)
  const key = `${day}/${status}/${offset ?? "all"}/${kind}`
  useEffect(() => enabled ? subscribeToChanges(day, () => reload(v => v + 1)) : undefined, [day, enabled])
  useEffect(() => {
    if (!enabled) return
    let active = true
    async function load() {
      try {
        const read = async (index: number) => {
          const params = new URLSearchParams({ status, offset: String(index), kind })
          if (day) params.set("day", day)
          return json<Inbox>(await apiFetch(`/mira/report-proposals?${params}`))
        }
        const first = await read(offset ?? 0)
        const items = [...first.items]
        let more = first.has_more
        for (let index = 50; active && offset === undefined && more; index += 50) {
          const page = await read(index)
          items.push(...page.items)
          more = page.has_more
        }
        if (active) { setResult({ key, inbox: { ...first, items } }); setError("") }
      } catch (error) {
        if (active) setError(error instanceof Error ? error.message : "Propozimet nuk u ngarkuan.")
      }
    }
    void load()
    return () => { active = false }
  }, [apiFetch, day, enabled, key, kind, offset, status, version])
  return { inbox: result?.key === key ? result.inbox : null, error }
}

const pathFor = (id: string) => `/mira/meeting-catalog/discord/${id}/task-comments`

function ProposalCard({ item, taskId, inTable = false }: { item: Proposal; taskId?: string; inTable?: boolean }) {
  const { apiFetch } = useAuth()
  const [editing, setEditing] = useState(false)
  const selected = item.suggested_task_id
  const [reason, setReason] = useState(item.reason)
  const [comment, setComment] = useState(item.comment)
  const [continuation, setContinuation] = useState(item.continuation)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const [done, setDone] = useState(false)
  const development = item.meeting_kind === "development"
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
  const title = item.task_title || item.suggested_task_title || item.reference
  const status = development
    ? item.task_id ? "I ruajtur" : "Pret lidhje me detyrën"
    : item.task_id ? "Përditësim i aprovuar" : "Mira propozon"
  const reasonLabel = dailyRlzReasonLabel(reason) || "Pa arsye"
  const sources = <div className="flex flex-wrap gap-x-3 text-xs">
      <Link className="underline" href={item.source_url}>Shiko burimin · {item.speaker}</Link>
      {item.reference_url && <Link className="underline" href={item.reference_url}>Konteksti i detyrës</Link>}
      {item.partial && <span className="text-muted-foreground">Transkript i pjesshëm</span>}
      {!taskId && item.reports.map(report => <Link key={report} className="underline"
        href={`/${report.toLowerCase()}-reporting-points?date=${item.meeting_date}`}>Hap te {report} PIKAT</Link>)}
    </div>
  const editor = editing && !item.task_id && (development
    ? <AssignMiraComment row={item} onSaved={() => { setDone(true); notifyChanged(item.meeting_date) }} />
    : <div className="flex flex-wrap gap-2">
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
      </div>)
  const actions = !item.task_id && (development ? <Button size="sm" variant="outline" aria-expanded={editing}
    onClick={() => setEditing(value => !value)}>{editing ? "Mbyll zgjedhjen" : "Lidh me detyrën"}</Button>
    : <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy || !selected || !comment.trim()} onClick={() => void act("save")}>Aprovo</Button>
        <Button size="sm" variant="outline" disabled={busy} onClick={() => setEditing(value => !value)}>{editing ? "Mbyll redaktimin" : "Ndrysho"}</Button>
        <Button size="sm" variant="ghost" disabled={busy} onClick={() => void act("dismiss")}>Hiqe</Button>
      </div>)
  const actionError = error && <p role="alert" className="text-destructive">{error}</p>
  if (inTable) return <TableRow>
    <TableCell className="align-top tabular-nums"><time dateTime={item.meeting_date}>{formatDateDMY(item.meeting_date)}</time></TableCell>
    <TableCell className="align-top whitespace-normal">
      <span className="text-xs text-muted-foreground">{development ? "ZHVILLIM" : "1H"}</span>
      <p className="font-medium">{item.meeting_title}</p>
      {sources}
    </TableCell>
    <TableCell className="align-top whitespace-normal break-words font-medium">{item.task_id
      ? <Link className="underline" href={`/tasks/${item.task_id}`}>{title}</Link> : title}</TableCell>
    <TableCell className="align-top whitespace-normal">{development && !reason ? "—" : reasonLabel}</TableCell>
    <TableCell className="align-top whitespace-normal">
      {editing && !development ? editor : <>
        <p className="whitespace-pre-wrap break-words">{comment}</p>
        {continuation && <p className="mt-1 text-xs text-muted-foreground">Vazhdon në PM: {continuation === "PO" ? "Po" : "Jo"}</p>}
        {development && <div className="mt-2">{editor}</div>}
      </>}
    </TableCell>
    <TableCell className="align-top whitespace-normal text-xs text-muted-foreground">{status}</TableCell>
    <TableCell className="align-top whitespace-normal">{actions}{actionError}</TableCell>
  </TableRow>
  return <div className="space-y-2 rounded-md border border-violet-200 bg-background p-3 text-sm text-foreground">
    {!taskId && <p className="font-semibold">{title}</p>}
    <p className="font-semibold">{status}</p>
    {!editing && <dl className="grid gap-x-4 gap-y-1.5 rounded-md bg-muted/60 px-2.5 py-2 sm:grid-cols-[max-content_minmax(0,1fr)]">
      <dt className="font-semibold">{item.task_id ? "Arsyeja" : "Arsyeja e propozuar"}</dt>
      <dd className={reason ? "text-foreground" : "text-muted-foreground"}>{reasonLabel}</dd>
      <dt className="font-semibold">{item.task_id ? "Komenti" : "Komenti i propozuar"}</dt>
      <dd className="whitespace-pre-wrap break-words">{comment}</dd>
      {continuation && <><dt className="font-semibold">Vazhdon në PM</dt><dd>{continuation === "PO" ? "Po" : "Jo"}</dd></>}
    </dl>}
    {sources}{editor}{actions}{actionError}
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

export function MiraReportInbox({ initialDay = "", initialKind = "all" }: { initialDay?: string; initialKind?: MeetingKind }) {
  const { apiFetch } = useAuth()
  const [day, setDay] = useState(initialDay)
  const [status, setStatus] = useState("all")
  const [kind, setKind] = useState(initialKind)
  const [offset, setOffset] = useState(0)
  const [busy, setBusy] = useState("")
  const [analysisError, setAnalysisError] = useState("")
  const { inbox, error } = useInbox(day, status, true, offset, kind)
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
  return <section className="mt-5 space-y-4">
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm font-medium">Data
        <input type="date" value={day} onChange={e => { setDay(e.target.value); setOffset(0) }}
          className="h-9 rounded-md border bg-background px-2 font-normal" />
      </label>
      <label className="grid gap-1 text-sm font-medium">Gjendja
        <select className="h-9 rounded-md border bg-background px-2 font-normal" value={status} onChange={e => { setStatus(e.target.value); setOffset(0) }}>
          <option value="all">Të gjitha</option><option value="pending">Për aprovim</option><option value="saved">Të aprovuara</option>
        </select>
      </label>
      <label className="grid gap-1 text-sm font-medium">Lloji i takimit
        <select className="h-9 rounded-md border bg-background px-2 font-normal" value={kind}
          onChange={e => { setKind(e.target.value as MeetingKind); setOffset(0) }}>
          <option value="all">Të gjitha</option><option value="1h">1H</option><option value="development">ZHVILLIM</option>
        </select>
      </label>
      {day && <Button variant="ghost" onClick={() => { setDay(""); setOffset(0) }}>Të gjitha datat</Button>}
    </div>
    {(error || analysisError) && <p role="alert" className="text-destructive">{error || analysisError}</p>}
    {!inbox && !error && <p role="status">Duke ngarkuar propozimet…</p>}
    {!!inbox?.items.length && <Table aria-label="Propozimet e Mira-s" containerClassName="rounded-md border" className="min-w-[920px]">
      <TableHeader className="bg-muted/70"><TableRow>
        <TableHead>Data</TableHead><TableHead>Takimi dhe burimi</TableHead><TableHead>Detyra</TableHead>
        <TableHead>Arsyeja</TableHead><TableHead className="w-[30%]">Komenti</TableHead>
        <TableHead>Gjendja</TableHead><TableHead>Veprimet</TableHead>
      </TableRow></TableHeader>
      <TableBody>{inbox.items.map(item => <ProposalCard key={`${item.meeting_id}/${item.id}/${item.task_id ?? ""}`} item={item} inTable />)}</TableBody>
    </Table>}
    {inbox && !inbox.items.length && <p className="text-sm text-muted-foreground">Nuk ka propozime për filtrat e zgjedhur.</p>}
    {(offset > 0 || inbox?.has_more) && <div className="flex gap-2">
      <Button variant="outline" disabled={!offset} onClick={() => setOffset(value => value - 50)}>Mëparshëm</Button>
      <Button variant="outline" disabled={!inbox?.has_more} onClick={() => setOffset(value => value + 50)}>Tjetër</Button>
    </div>}
    {status !== "saved" && !!inbox?.recordings.length && <div className="space-y-2">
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
