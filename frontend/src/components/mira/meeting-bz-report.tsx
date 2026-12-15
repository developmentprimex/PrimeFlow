"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"
import { json, transcriptTime } from "@/lib/mira"

const labels = {
  matched: "Barazohet",
  partial: "Barazohet pjesërisht",
  missing: "Mungon",
  changed: "Ka ndryshim",
  clarify: "Kërkohet sqarim",
  unverified: "Pa verifikuar",
}
const fields: Record<string, string> = {
  title: "Titulli", description: "Description", internal_notes: "Internal Notes",
  due_date: "Afati", checklist: "Checklista", comments: "Komentet",
  priority: "Prioriteti", status: "Statusi", assignees: "Përgjegjësit",
}

type Candidate = { id: string; title: string; assignee: string | null; project: string | null }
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
  proposal: string | null
  candidates: Candidate[]
}
type Report = {
  model: string
  partial: boolean
  info: { label: string; result: string }[]
  points: Point[]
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

function formatValue(value: Value, assignees: Record<string, string>) {
  return (Array.isArray(value) ? value.map(id => assignees[id] || id).join(", ") : value) || "—"
}

export function MeetingBzReport({ meetingId, transcriptUrl }: { meetingId: string; transcriptUrl: string }) {
  const { apiFetch } = useAuth()
  const [first, setFirst] = useState<Report | null>(null)
  const [automatic, setAutomatic] = useState<AutomaticReport | null>(null)
  const [second, setSecond] = useState<Report | null>(null)
  const [chosen, setChosen] = useState<Record<number, string>>({})
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const path = `/mira/meeting-catalog/discord/${meetingId}/bz-report`

  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const report = await json<AutomaticReport | null>(await apiFetch(path, { cache: "no-store", signal: controller.signal }))
        if (!controller.signal.aborted) setAutomatic(report)
      } catch {
        // The on-demand report is still available if the saved check is unavailable.
      }
    }
    void refresh()
    const poll = window.setInterval(() => void refresh(), 60_000)
    return () => { controller.abort(); window.clearInterval(poll) }
  }, [apiFetch, path])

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
              task_id: chosen[index] || point.task_id, search: point.search, proposed_title: point.proposed_title,
            })) ?? null,
          }),
        },
      ))
      if (previous) setSecond(result)
      else {
        setFirst(result)
        setSecond(null)
        setChosen({})
      }
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Raporti BZ nuk u gjenerua.")
    } finally {
      setBusy(false)
    }
  }

  const current = second ?? first
  const tasksToUpdate = new Set(current?.points.filter(point => point.proposal && point.task_id).map(point => point.task_id)).size
  return <section className="space-y-4 text-sm" aria-label="Raporti BZ">
    {automatic && <section className="space-y-2">
      <h3 className="font-semibold">Ndryshimet pas takimit</h3>
      <p className="text-muted-foreground">Gjendja para takimit · {new Date(automatic.captured_at).toLocaleString("sq-AL")}</p>
      <p className="text-muted-foreground">Kontrolluar më · {new Date(automatic.generated_at).toLocaleString("sq-AL")}</p>
      {automatic.changes.length ? <Table containerClassName="rounded-md border">
        <TableHeader><TableRow><TableHead>Detyra</TableHead><TableHead>Fusha</TableHead>
          <TableHead>Para takimit</TableHead><TableHead>Gjendja aktuale</TableHead></TableRow></TableHeader>
        <TableBody>{automatic.changes.flatMap(change => Object.entries(change.fields).map(([field, values]) =>
          <TableRow key={`${change.task_id}:${field}`}>
            <TableCell className="whitespace-normal"><Link href={`/tasks/${change.task_id}`} target="_blank" rel="noopener" className="underline">
              {change.title}</Link>{change.kind === "new" && <p>Detyrë e re</p>}</TableCell>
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
            {point.text} · {labels[point.status]}{" "}
            <Link className="underline" href={`${transcriptUrl}#segment-${point.segment_id}`}>{transcriptTime(point.start_ms)}</Link>
          </li>)}
        </ul>
      </div>}
      {automatic.points.length > 0 && <Button size="sm" variant="outline" disabled={busy} onClick={() => {
        setFirst(automatic)
        setSecond(null)
        setChosen({})
      }}>Hap krahasimin me transkriptin</Button>}
    </section>}
    <div className="flex flex-wrap items-center gap-2">
      <Button size="sm" disabled={busy} onClick={() => void generate(null)}>Gjenero raportin BZ</Button>
      {first && <Button size="sm" variant="outline" disabled={busy || !first.points.some((point, index) => point.task_id || chosen[index])}
        onClick={() => void generate(first)}>Rikontrollo detyrat (KO2)</Button>}
      {busy && <span role="status">Mira po krahason takimin me detyrat…</span>}
    </div>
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
        {current.points.length ? <Table containerClassName="rounded-md border">
          <TableHeader><TableRow>
            <TableHead>Pika e diskutuar</TableHead><TableHead>Detyra</TableHead>
            <TableHead>Çfarë figuron në detyrë</TableHead><TableHead>KO1</TableHead>
            {second && <TableHead>KO2</TableHead>}
          </TableRow></TableHeader>
          <TableBody>{current.points.map((point, index) => <TableRow key={index}>
            <TableCell className="whitespace-normal">
              <p>{point.text}</p>
              <p className="text-muted-foreground">
                <Link className="underline" href={`${transcriptUrl}#segment-${point.segment_id}`}>{transcriptTime(point.start_ms)}</Link>
                {point.owner && ` · ${point.owner}`}{point.due && ` · ${point.due}`}
              </p>
            </TableCell>
            <TableCell className="whitespace-normal">
              {point.task_id && point.task_title ? <Link href={`/tasks/${point.task_id}`} target="_blank" rel="noopener" className="underline">
                {point.task_title}
              </Link> : <span>{point.search || "Për identifikim"}</span>}
              {first.points[index].candidates.length > 0 && <div className="mt-1">
                <select aria-label={`Zgjidh detyrën për pikën ${index + 1}`} className="max-w-full rounded border bg-background p-1"
                  disabled={busy} value={chosen[index] || ""} onChange={event => {
                    const id = event.target.value
                    setChosen(value => ({ ...value, [index]: id }))
                    setSecond(null)
                  }}>
                  <option value="">Zgjidh detyrën</option>
                  {first.points[index].candidates.map(task => <option key={task.id} value={task.id}>
                    {[task.title, task.assignee, task.project].filter(Boolean).join(" · ")}
                  </option>)}
                </select>
              </div>}
            </TableCell>
            <TableCell className="whitespace-normal">
              {point.field && point.evidence ? <><strong>{fields[point.field]}</strong><p>{point.evidence}</p></> : "—"}
            </TableCell>
            <TableCell>{labels[first.points[index].status]}</TableCell>
            {second && <TableCell>{labels[point.status]}</TableCell>}
          </TableRow>)}</TableBody>
        </Table> : <p>Nuk u identifikuan pika operative.</p>}
      </section>
      <section className="space-y-1">
        <h3 className="font-semibold">Shënime për shtim ose korrigjim</h3>
        {current.points.some(point => point.proposal) ? <ul className="list-disc space-y-1 pl-5">
          {current.points.filter(point => point.proposal).map((point, index) => <li key={index}>
            <strong>{point.task_title}</strong> · {point.proposal}
          </li>)}
        </ul> : <p>Nuk ka shënime të propozuara.</p>}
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
          {Object.entries(labels).map(([status, label]) => <li key={status}>
            {label} · {current.points.filter(point => point.status === status).length}
          </li>)}
        </ul>
        <p>Detyra me plotësime të propozuara · {tasksToUpdate}</p>
        <p className="text-muted-foreground">Burimet · Transkripti i takimit dhe detyrat e lexuara nga PrimeFlow</p>
      </section>
    </>}
  </section>
}
