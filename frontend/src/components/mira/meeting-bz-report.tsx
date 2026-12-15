"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"
import { json, transcriptTime } from "@/lib/mira"
import { getPlainMarkedText } from "@/lib/note-markup"

const labels = {
  matched: "Barazohet",
  partial: "Barazohet pjesërisht",
  missing: "Mungon",
  changed: "Ka ndryshim",
  clarify: "Kërkohet sqarim",
  unlinked: "Detyra për t’u identifikuar",
  unverified: "Pa verifikuar",
}
const fields: Record<string, string> = {
  title: "Titulli", description: "Përshkrimi", internal_notes: "Internal Notes",
  due_date: "Afati", checklist: "Checklista", comments: "Komentet",
  priority: "Prioriteti", status: "Statusi", assignees: "Përgjegjësit",
}
const taskStatuses: Record<string, { label: string; colors: string }> = {
  TODO: { label: "To do", colors: "bg-pink-200 text-pink-900 dark:bg-pink-950 dark:text-pink-200" },
  IN_PROGRESS: { label: "In progress", colors: "bg-yellow-200 text-yellow-900 dark:bg-yellow-950 dark:text-yellow-200" },
  WAITING_CLIENT: { label: "WFE", colors: "bg-[#e2c15b] text-yellow-950 dark:bg-amber-950 dark:text-amber-200" },
  WAITING_CONFIRMATION: { label: "WFC INT", colors: "bg-teal-100 text-teal-900 dark:bg-teal-950 dark:text-teal-200" },
  DONE: { label: "Done", colors: "bg-green-200 text-green-800 dark:bg-green-950 dark:text-green-200" },
  PAUSED: { label: "Stopped", colors: "bg-slate-300 text-slate-800 dark:bg-slate-800 dark:text-slate-200" },
}
const comparisonColors: Partial<Record<keyof typeof labels, string>> = {
  matched: "bg-green-200 text-green-800 dark:bg-green-950 dark:text-green-200",
  partial: "bg-yellow-200 text-yellow-900 dark:bg-yellow-950 dark:text-yellow-200",
  missing: "bg-red-100 text-red-800 dark:bg-red-950 dark:text-red-200",
  changed: "bg-orange-100 text-orange-900 dark:bg-orange-950 dark:text-orange-200",
  clarify: "bg-violet-100 text-violet-900 dark:bg-violet-950 dark:text-violet-200",
  unlinked: "bg-blue-100 text-blue-900 dark:bg-blue-950 dark:text-blue-200",
}

type Candidate = { id: string; title: string; assignee: string | null; project: string | null }
type TaskDetails = { status: string }
type AcceptedProposal = { task_id: string; segment_id: string; proposal: string }
type Point = {
  segment: number
  text: string
  owner: string | null
  due: string | null
  task_id: string | null
  search: string | null
  proposed_title: string | null
  segment_id: string
  start_ms: number
  task_title: string | null
  status: keyof typeof labels
  field: string | null
  evidence: string | null
  reason?: string | null
  proposal: string | null
  candidates: Candidate[]
}
type Report = {
  model: string
  partial: boolean
  info: { label: string; result: string }[]
  points: Point[]
  task_details?: Record<string, TaskDetails>
}

type Value = string | string[] | null
type ChangedField = { before: Value; after: Value; audit?: { actor: string | null; at: string } }
type AutomaticReport = Report & {
  captured_at: string
  generated_at: string
  assignees: Record<string, string>
  before_unavailable: string[]
  changes: { task_id: string; title: string; kind: "new" | "updated"; fields: Record<string, ChangedField> }[]
}

type SavedChecks = {
  ko1: Report | null
  ko2: Report | null
  automatic: AutomaticReport | null
  current_task_details?: Record<string, TaskDetails>
  accepted_proposals?: AcceptedProposal[]
}

function formatValue(value: Value, assignees: Record<string, string>) {
  return (Array.isArray(value) ? value.map(id => assignees[id] || id).join(", ") : getPlainMarkedText(value ?? "")) || "—"
}

function taskHeading(value: string | null) {
  return getPlainMarkedText(value ?? "").split(/\r?\n/).find(line => line.trim())?.trim() || "Detyra"
}

function TaskStatusBadge({ details }: { details?: TaskDetails }) {
  if (!details) return "—"
  const status = taskStatuses[details.status]
  return <Badge variant="secondary" className={status?.colors}>{status?.label ?? details.status}</Badge>
}

function ComparisonBadge({ status, count }: { status: Point["status"]; count?: number }) {
  return <Badge variant="secondary" className={comparisonColors[status]}>
    {labels[status]}{count != null && ` · ${count}`}
  </Badge>
}

function DiscussedPoint({ point, transcriptUrl }: { point: Point; transcriptUrl: string }) {
  return <>
    <p>{point.text}</p>
    <p className="text-muted-foreground">
      <Link className="underline" href={`${transcriptUrl}#segment-${point.segment_id}`}>{transcriptTime(point.start_ms)}</Link>
      {point.owner && ` · ${point.owner}`}{point.due && ` · ${point.due}`}
    </p>
  </>
}

function BzComparison({ point }: { point: Point }) {
  return <div className="space-y-1">
    <ComparisonBadge status={point.status} />
    {point.reason && <p>{point.reason}</p>}
    {point.field && point.evidence && <p className="text-muted-foreground">
      {fields[point.field] ?? point.field} · {getPlainMarkedText(point.evidence)}
    </p>}
    {!point.reason && point.proposal && point.status !== "matched" && <p className="text-muted-foreground">
      Plotësimi i propozuar · {point.proposal}
    </p>}
  </div>
}

export function MeetingBzReport({ meetingId, transcriptUrl }: { meetingId: string; transcriptUrl: string }) {
  const { apiFetch } = useAuth()
  const [saved, setSaved] = useState<SavedChecks | null>(null)
  const [showComparison, setShowComparison] = useState(false)
  const [loadError, setLoadError] = useState("")
  const [reload, setReload] = useState(0)
  const [chosen, setChosen] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [accepting, setAccepting] = useState<number | null>(null)
  const [acceptError, setAcceptError] = useState("")
  const [error, setError] = useState("")
  const path = `/mira/meeting-catalog/discord/${meetingId}/bz-report`
  const automatic = saved?.automatic ?? null
  const first = saved?.ko1 ?? (showComparison ? automatic : null)
  const second = saved?.ko2 ?? null

  useEffect(() => {
    if (busy || accepting !== null) return
    const controller = new AbortController()
    async function refresh() {
      try {
        const checks = await json<SavedChecks>(await apiFetch(`${path}/checks`, { cache: "no-store", signal: controller.signal }))
        if (!controller.signal.aborted) {
          setSaved(checks)
          setLoadError("")
        }
      } catch (failure) {
        if (!controller.signal.aborted) setLoadError(failure instanceof Error ? failure.message : "Raporti i ruajtur nuk u ngarkua.")
      }
    }
    void refresh()
    const poll = window.setInterval(() => void refresh(), 60_000)
    return () => { controller.abort(); window.clearInterval(poll) }
  }, [apiFetch, path, busy, accepting, reload])

  function selectedTask(point: Point, index: number) {
    return chosen[index] ?? second?.points[index]?.task_id ?? point.task_id
  }

  async function generate(previous: Report | null) {
    setError("")
    setBusy(true)
    try {
      const result = await json<Report>(await apiFetch(
        path, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({
            previous: previous?.points.map((point, index) => ({
              segment: point.segment, text: point.text, owner: point.owner, due: point.due,
              task_id: selectedTask(point, index) || null, search: point.search, proposed_title: point.proposed_title,
            })) ?? null,
          }),
        },
      ))
      setSaved(current => current && (previous
        ? { ...current, ko1: previous, ko2: result }
        : { ...current, ko1: result }))
      setChosen({})
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Raporti BZ nuk u gjenerua.")
    } finally {
      setBusy(false)
    }
  }

  async function accept(point: Point, index: number) {
    if (busy || accepting !== null || !point.task_id || !point.proposal) return
    setAcceptError("")
    setAccepting(index)
    try {
      const accepted = await json<AcceptedProposal>(await apiFetch(`${path}/accept`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ index, task_id: point.task_id, segment_id: point.segment_id, proposal: point.proposal }),
      }))
      setSaved(current => current && {
        ...current, accepted_proposals: [...(current.accepted_proposals ?? []), accepted],
      })
    } catch (failure) {
      setAcceptError(failure instanceof Error ? failure.message : "Plotësimi nuk u shtua te detyra.")
    } finally {
      setAccepting(null)
    }
  }

  const current = second ?? first
  function taskDetails(taskId: string | null) {
    if (!taskId) return undefined
    return (current?.task_details ?? saved?.current_task_details)?.[taskId]
  }
  const usesCurrentDetails = current && !current.task_details && Object.keys(saved?.current_task_details ?? {}).length > 0
  const proposalsByTask = new Map<string, { point: Point; index: number }[]>()
  current?.points.forEach((point, index) => {
    if (!point.task_id || !point.proposal) return
    const points = proposalsByTask.get(point.task_id)
    if (points) points.push({ point, index })
    else proposalsByTask.set(point.task_id, [{ point, index }])
  })
  return <section className="space-y-4 text-sm" aria-label="Raporti BZ">
    {automatic && <section className="space-y-2">
      <h3 className="font-semibold">Ndryshimet pas takimit</h3>
      <p className="text-muted-foreground">Gjendja para takimit · {new Date(automatic.captured_at).toLocaleString("sq-AL")}</p>
      <p className="text-muted-foreground">Kontrolluar më · {new Date(automatic.generated_at).toLocaleString("sq-AL")}</p>
      {automatic.changes.length ? <Table containerClassName="rounded-md border" className="min-w-[42rem] table-fixed [&_td]:align-top [&_td]:[overflow-wrap:anywhere]">
        <TableHeader><TableRow><TableHead className="w-1/5">Detyra</TableHead><TableHead className="w-1/6">Fusha</TableHead>
          <TableHead>Para takimit</TableHead><TableHead>Gjendja aktuale</TableHead></TableRow></TableHeader>
        <TableBody>{automatic.changes.flatMap(change => Object.entries(change.fields).map(([field, values]) =>
          <TableRow key={`${change.task_id}:${field}`}>
            <TableCell className="whitespace-normal"><Link href={`/tasks/${change.task_id}`} target="_blank" rel="noopener" className="line-clamp-3 underline">
              {taskHeading(change.title)}</Link>{change.kind === "new" && <p>Detyrë e re</p>}</TableCell>
            <TableCell>{fields[field] ?? field}
              {automatic.points.filter(point => point.task_id === change.task_id && point.field === field)
                .map(point => <Link key={point.segment_id} className="ml-2 underline"
                  href={`${transcriptUrl}#segment-${point.segment_id}`}>{transcriptTime(point.start_ms)}</Link>)}
            </TableCell>
            <TableCell className="whitespace-pre-wrap">{formatValue(values.before, automatic.assignees)}</TableCell>
            <TableCell className="whitespace-pre-wrap">{formatValue(values.after, automatic.assignees)}
              {values.audit && <p className="mt-1 text-xs text-muted-foreground">
                {values.audit.actor && `${values.audit.actor} · `}{new Date(values.audit.at).toLocaleString("sq-AL")}
              </p>}
            </TableCell>
          </TableRow>))}</TableBody>
      </Table> : <p>S’ka ndryshime të verifikuara te detyrat e lidhura me takimin.</p>}
      {automatic.before_unavailable.length > 0 && <p>Gjendja para takimit mungon për {automatic.before_unavailable.length} detyra.</p>}
      {automatic.points.some(point => point.status !== "matched") && <div>
        <h4 className="font-medium">Pikat e hapura nga takimi</h4>
        <ul className="ml-5 list-disc">
          {automatic.points.filter(point => point.status !== "matched").map((point, index) => <li key={index}>
            {point.text} <ComparisonBadge status={point.status} />{" "}
            <Link className="underline" href={`${transcriptUrl}#segment-${point.segment_id}`}>{transcriptTime(point.start_ms)}</Link>
          </li>)}
        </ul>
      </div>}
      {!first && automatic.points.length > 0 && <Button size="sm" variant="outline"
        onClick={() => setShowComparison(true)}>Hap krahasimin me transkriptin</Button>}
    </section>}
    <div className="flex flex-wrap items-center gap-2">
      {saved && !saved.ko1 && !automatic &&
        <Button size="sm" disabled={busy} onClick={() => void generate(null)}>Gjenero raportin BZ</Button>}
      {first && <Button size="sm" variant="outline" disabled={busy || accepting !== null || !first.points.some(selectedTask)}
        onClick={() => void generate(first)}>Rikontrollo detyrat (KO2)</Button>}
      {busy && <span role="status">Mira po krahason takimin me detyrat…</span>}
    </div>
    {!saved && !loadError && <p role="status">Po ngarkohet raporti BZ…</p>}
    {loadError && <div className="flex flex-wrap items-center gap-2">
      <p role="alert">{loadError}</p>
      <Button size="sm" variant="outline" disabled={busy} onClick={() => setReload(value => value + 1)}>Provo përsëri</Button>
    </div>}
    {error && <p role="alert">{error}</p>}
    {first && current && <>
      {current.partial && <p>Raporti bazohet në transkriptin e pjesshëm.</p>}
      {first.info.length > 0 && <section className="space-y-1">
        <h3 className="font-semibold">Informata të përgjithshme</h3>
        <dl>{first.info.map(({ label, result }, index) => <div className="flex gap-2" key={index}>
          <dt className="font-medium">{label}</dt><dd>{result}</dd>
        </div>)}</dl>
      </section>}
      <section className="space-y-2">
        <h3 className="font-semibold">Vendimet dhe barazimi me detyrat në PrimeFlow</h3>
        {usesCurrentDetails && <p className="text-muted-foreground">
          Statusi i detyrës pasqyron gjendjen aktuale në PrimeFlow. Barazimi është nga kontrolli i ruajtur.
        </p>}
        {current.points.length ? <Table containerClassName="rounded-md border" className="min-w-[52rem] table-fixed [&_td]:align-top [&_td]:whitespace-normal [&_td]:[overflow-wrap:anywhere]">
          <TableHeader><TableRow>
            <TableHead className="w-[23%]">Titulli</TableHead>
            <TableHead className="w-[35%]">Pika e diskutuar</TableHead>
            <TableHead className="w-24">Statusi</TableHead><TableHead>Barazimi</TableHead>
          </TableRow></TableHeader>
          <TableBody>{current.points.map((point, index) => <TableRow key={index}>
            <TableCell className="whitespace-normal">
              {point.task_id && point.task_title ? <Link href={`/tasks/${point.task_id}`} target="_blank" rel="noopener" className="line-clamp-3 underline">
                {taskHeading(point.task_title)}
              </Link> : <span>{point.search ? `Kërkimi · ${point.search}` : "Për identifikim"}</span>}
              {first.points[index].candidates.length > 0 && <div className="mt-1">
                <select aria-label={`Zgjidh detyrën për pikën ${index + 1}`} className="max-w-full rounded border bg-background p-1"
                  disabled={busy} value={selectedTask(first.points[index], index) || ""} onChange={event => {
                    const id = event.target.value
                    setChosen(value => ({ ...value, [index]: id }))
                  }}>
                  <option value="">Zgjidh detyrën</option>
                  {first.points[index].candidates.map(task => <option key={task.id} value={task.id}>
                    {[taskHeading(task.title), task.assignee, task.project].filter(Boolean).join(" · ")}
                  </option>)}
                </select>
              </div>}
            </TableCell>
            <TableCell><DiscussedPoint point={point} transcriptUrl={transcriptUrl} /></TableCell>
            <TableCell><TaskStatusBadge details={taskDetails(point.task_id)} /></TableCell>
            <TableCell className="space-y-2">
              <div>
                <p className="text-xs text-muted-foreground">KO1</p>
                {second && first.points[index].task_id !== point.task_id && first.points[index].task_title &&
                  <p className="text-muted-foreground">Detyra në KO1 · {taskHeading(first.points[index].task_title)}</p>}
                <BzComparison point={first.points[index]} />
              </div>
              {second && <div>
                <p className="text-xs text-muted-foreground">KO2</p>
                <BzComparison point={point} />
              </div>}
            </TableCell>
          </TableRow>)}</TableBody>
        </Table> : <p>Nuk u identifikuan pika operative.</p>}
      </section>
      <section className="space-y-1">
        <h3 className="font-semibold">Shënime për shtim ose korrigjim</h3>
        {acceptError && <p role="alert">{acceptError}</p>}
        {proposalsByTask.size > 0 ? <Table containerClassName="rounded-md border" className="min-w-[44rem] table-fixed [&_td]:align-top [&_td]:whitespace-normal [&_td]:[overflow-wrap:anywhere]">
          <TableHeader><TableRow>
            <TableHead className="w-[23%]">Titulli</TableHead><TableHead className="w-[35%]">Plotësimi i propozuar</TableHead>
            <TableHead className="w-24">Statusi</TableHead><TableHead>Barazimi</TableHead>
          </TableRow></TableHeader>
          <TableBody>{Array.from(proposalsByTask, ([taskId, points]) => points.map(({ point, index }, groupIndex) => {
            const accepted = saved?.accepted_proposals?.some(item =>
              item.task_id === taskId && item.segment_id === point.segment_id && item.proposal === point.proposal)
            return <TableRow key={index}>
              {groupIndex === 0 && <TableCell rowSpan={points.length}><Link href={`/tasks/${taskId}`} target="_blank" rel="noopener"
                className="line-clamp-3 underline">{taskHeading(point.task_title)}</Link></TableCell>}
              <TableCell>
                <p>{point.proposal}</p>
                <Link className="text-muted-foreground underline" href={`${transcriptUrl}#segment-${point.segment_id}`}>
                  {transcriptTime(point.start_ms)}
                </Link>
              </TableCell>
              {groupIndex === 0 && <TableCell rowSpan={points.length}><TaskStatusBadge details={taskDetails(taskId)} /></TableCell>}
              <TableCell className="space-y-1">
                <ComparisonBadge status={point.status} />
                {point.reason && <p>{point.reason}</p>}
                <div>{accepted
                  ? <Badge variant="secondary" className={comparisonColors.unlinked}>U shtua në titull</Badge>
                  : <Button size="sm" variant="outline" disabled={busy || accepting !== null}
                      onClick={() => void accept(point, index)}>
                      {accepting === index ? "Duke shtuar…" : "Prano"}
                    </Button>}
                </div>
              </TableCell>
            </TableRow>
          }))}</TableBody>
        </Table> : <p>Nuk ka shënime të propozuara.</p>}
      </section>
      <section className="space-y-1">
        <h3 className="font-semibold">Detyra të reja për verifikim</h3>
        {current.points.some((point, index) => !point.task_id && point.proposed_title && !first.points[index].candidates.length) ?
          <ul className="list-disc space-y-1 pl-5">
            {current.points.filter((point, index) => !point.task_id && point.proposed_title && !first.points[index].candidates.length)
              .map((point, index) => <li key={index}>{point.proposed_title}</li>)}
          </ul> : <p>Asnjë detyrë e re e konfirmuar për krijim.</p>}
      </section>
      <section className="space-y-1">
        <h3 className="font-semibold">Rezultati final</h3>
        <p>Gjithsej {current.points.length} pika operative{current.points.length > 0 &&
          ` · ${(100 * current.points.filter(point => point.status === "matched").length / current.points.length).toLocaleString("sq-AL", { maximumFractionDigits: 2 })}% të barazuara plotësisht`}</p>
        <ul className="flex flex-wrap gap-x-4 gap-y-1">
          {(Object.keys(labels) as Point["status"][]).map(status => <li key={status}>
            <ComparisonBadge status={status} count={current.points.filter(point => point.status === status).length} />
          </li>)}
        </ul>
        <p>Detyra me plotësime të propozuara · {proposalsByTask.size}</p>
        <p className="text-muted-foreground">Burimet · Transkripti i takimit dhe detyrat e lexuara nga PrimeFlow</p>
      </section>
    </>}
  </section>
}
