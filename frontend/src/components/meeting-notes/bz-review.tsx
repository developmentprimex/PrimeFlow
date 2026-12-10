"use client"

import * as React from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { Table } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { dmy, readError } from "@/lib/meeting-notes"

type Answer = "yes" | "no" | "partial"
type ReviewEvent = {
  version: number
  kind: "answer" | "comment"
  question: string
  value: string
  author: string
  at: string
}
type Review = {
  questions: Record<string, string>
  events: ReviewEvent[]
  scheduled_for: string | null
  report_at: string | null
  confirmed_at: string | null
  sent_at: string | null
  queued_for_delivery: boolean
  can_edit: boolean
  can_send: boolean
  canceled: boolean
  tasks: { id: string; title: string; assignees: string[]; due_date: string | null }[]
  distribution: { value: Answer; pending: number; assigned: number; unassigned: number; skipped: number } | null
}
type ReviewAction =
  | { action: "answer"; question: string; value: Answer; expected_answer_version: number | null }
  | { action: "comment"; question: string; value: string }
  | { action: "confirm" | "send"; expected_version: number }

const ANSWERS: Record<Answer, string> = { yes: "Po", no: "Jo", partial: "Pjesërisht" }
const dateTime = new Intl.DateTimeFormat("sq-AL", { dateStyle: "short", timeStyle: "short" })

function stamp(value: string) {
  return dateTime.format(new Date(value))
}

export function BzReviewPanel({ meetingId, day, initiallyOpen, revision, onChanged }: {
  meetingId: string; day: string; initiallyOpen: boolean; revision: number; onChanged: () => void
}) {
  const { apiFetch } = useAuth()
  const anchor = React.useRef<HTMLElement>(null)
  const [open, setOpen] = React.useState(initiallyOpen)
  const [review, setReview] = React.useState<Review | null>(null)
  const [comments, setComments] = React.useState<Record<string, string>>({})
  const [error, setError] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [refresh, setRefresh] = React.useState(0)
  const path = `/meeting-notes/meetings/${meetingId}/bz-review?session=${day}`

  React.useEffect(() => {
    if (initiallyOpen) anchor.current?.scrollIntoView()
  }, [initiallyOpen])

  React.useEffect(() => {
    if (!open || busy) return
    const controller = new AbortController()
    async function load() {
      try {
        const response = await apiFetch(path, { cache: "no-store", signal: controller.signal })
        if (!response.ok) throw new Error(await readError(response, "Kontrolli nuk u ngarkua."))
        const data = await response.json() as Review
        if (!controller.signal.aborted) setReview(data)
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "Kontrolli nuk u ngarkua.")
      }
    }
    void load()
    const timer = window.setInterval(load, 30_000)
    return () => { controller.abort(); window.clearInterval(timer) }
  }, [apiFetch, busy, open, path, refresh, revision])

  async function submit(action: ReviewAction) {
    setBusy(true)
    setError("")
    try {
      const response = await apiFetch(path, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(action),
      })
      if (!response.ok) throw new Error(await readError(response, "Ndryshimi nuk u ruajt."))
      setReview(await response.json() as Review)
      if (action.action === "comment") setComments((previous) => ({ ...previous, [action.question]: "" }))
      onChanged()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Ndryshimi nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  const answers = Object.fromEntries(review?.events.filter((event) => event.kind === "answer")
    .map((event) => [event.question, event]) ?? [])
  const complete = review && Object.keys(review.questions).every((question) =>
    answers[question] || (question === "distributed" && review.distribution))
  return <section ref={anchor} id="bz-me" lang="sq" aria-labelledby="bz-me-heading" className="space-y-2 border-t pt-3 text-sm">
    <h3 id="bz-me-heading" className="text-sm font-semibold">
      <button type="button" aria-expanded={open} aria-controls="bz-me-content"
        className="rounded-sm text-left hover:underline focus-visible:outline focus-visible:outline-2"
        onClick={() => { setError(""); setOpen(!open) }}>
        <span aria-hidden="true">{open ? "▾ " : "▸ "}</span>BZ ME (Takim)
      </button>
    </h3>
    {open && <div id="bz-me-content" className="space-y-2">
      {error && <p role="alert" className="text-destructive">{error} {!review && <Button size="sm" variant="outline"
        onClick={() => { setError(""); setRefresh((value) => value + 1) }}>Riprovo</Button>}</p>}
      {!review && !error && <p role="status">Duke ngarkuar…</p>}
      {review && <>
        {review.scheduled_for && <p className="text-muted-foreground">1H pas takimit · {stamp(review.scheduled_for)}</p>}
        <Table aria-labelledby="bz-me-heading" className="min-w-[680px] table-fixed text-sm"
          containerClassName="rounded-md border" containerProps={{ tabIndex: 0 }}>
          <thead className="border-b bg-muted/50">
            <tr className="text-left [&>th]:px-2 [&>th]:py-1 [&>th]:font-semibold">
              <th scope="col" className="w-[29%]">Pyetja</th>
              <th scope="col" className="w-40">Përgjigjja</th>
              <th scope="col">Komentet</th>
              <th scope="col" className="w-[18%]">Historiku</th>
            </tr>
          </thead>
          <tbody className="divide-y">
            {Object.entries(review.questions).map(([question, label]) => {
              const current = answers[question]
              const history = review.events.filter((event) => event.kind === "answer" && event.question === question)
              const thread = review.events.filter((event) => event.kind === "comment" && event.question === question)
              const choices: Answer[] = question === "problems" ? ["yes", "no"] : ["yes", "no", "partial"]
              const automatic = question === "distributed" ? review.distribution : null
              return <tr key={question} className="divide-x [&>*]:px-2 [&>*]:py-1.5 [&>*]:align-top">
                <th scope="row" className="text-left font-medium">
                  {label}
                  {question === "distributed" && (review.tasks.length ? <details className="mt-0.5 text-xs font-normal">
                    <summary className="cursor-pointer text-muted-foreground">Detyrat e lidhura ({review.tasks.length})</summary>
                    <ul className="space-y-1 py-1">
                      {review.tasks.map((task) => <li key={task.id}>
                        <Link className="underline" href={`/tasks/${task.id}`}>{task.title}</Link>
                        {" · "}{task.assignees.length ? task.assignees.join(", ") : <strong>Pa përgjegjës</strong>}
                        {task.due_date && ` · Afati ${dmy(task.due_date)}`}
                      </li>)}
                    </ul>
                  </details> : <p className="text-xs font-normal text-muted-foreground">S’ka detyra të lidhura.</p>)}
                </th>
                <td>
                  {automatic ? <div className="text-xs">
                    <p className="font-semibold">{ANSWERS[automatic.value]}</p>
                    <p className="text-muted-foreground">{automatic.assigned} me përgjegjës · {automatic.unassigned} pa përgjegjës</p>
                    <p className="text-muted-foreground">{automatic.pending} për të vendosur · {automatic.skipped} pa detyrë</p>
                  </div> : <div role="group" aria-label={label} className="flex gap-1">
                    {choices.map((value) => <Button key={value} type="button" size="sm" className="h-7 px-2 text-xs"
                      variant={current?.value === value ? "default" : "outline"} aria-pressed={current?.value === value}
                      disabled={busy || !review.can_edit}
                      onClick={() => void submit({ action: "answer", question, value, expected_answer_version: current?.version ?? null })}>
                      {ANSWERS[value]}
                    </Button>)}
                  </div>}
                </td>
                <td>
                  {review.can_edit && <form className="flex items-start gap-1.5" onSubmit={(event) => {
                    event.preventDefault()
                    const value = comments[question]?.trim()
                    if (value && !busy) void submit({ action: "comment", question, value })
                  }}>
                    <Textarea rows={1} aria-label={`Koment për pyetjen: ${label}`} placeholder="Shkruaj koment"
                      className="min-h-7 min-w-0 resize-y px-2 py-1 text-xs leading-5 md:text-xs"
                      maxLength={2000} disabled={busy} value={comments[question] ?? ""}
                      onChange={(event) => setComments((previous) => ({ ...previous, [question]: event.target.value }))} />
                    <Button type="submit" variant="outline" size="sm" className="h-7 px-2 text-xs"
                      disabled={busy || !comments[question]?.trim()}>
                      Shto koment
                    </Button>
                  </form>}
                  {thread.length > 0 ? <details className="text-xs">
                    <summary className="cursor-pointer py-0.5 text-muted-foreground">Komentet ({thread.length})</summary>
                    <ul className="space-y-2 py-1">
                      {thread.map((event) => <li key={event.version} className="border-l-2 pl-2">
                        <p className="text-muted-foreground">{event.author} · {stamp(event.at)}</p>
                        <p className="whitespace-pre-wrap break-words">{event.value}</p>
                      </li>)}
                    </ul>
                  </details> : !review.can_edit && <span aria-hidden="true">—</span>}
                </td>
                <td className="text-xs text-muted-foreground">
                  {automatic ? <p>Nga pikat dhe detyrat e seancës</p>
                    : current ? <p>{current.author} · {stamp(current.at)}</p> : <span aria-hidden="true">—</span>}
                  {history.length > 1 && <details>
                    <summary className="cursor-pointer">Ndryshimet ({history.length})</summary>
                    <ul className="mt-1 space-y-1">
                      {history.slice().reverse().map((event) => <li key={event.version}>
                        {ANSWERS[event.value as Answer]} · {event.author} · {stamp(event.at)}
                      </li>)}
                    </ul>
                  </details>}
                </td>
              </tr>
            })}
          </tbody>
        </Table>
        <div className="flex flex-wrap items-center gap-2">
          {review.can_edit && !review.confirmed_at && <Button size="sm"
            disabled={busy || !complete}
            onClick={() => void submit({ action: "confirm", expected_version: review.events.length })}>
            Konfirmo përgjigjet
          </Button>}
          {review.can_send && <Button size="sm" disabled={busy}
            onClick={() => void submit({ action: "send", expected_version: review.events.length })}>Dërgo te GA</Button>}
          <p role="status" className="text-muted-foreground">
            {review.canceled ? "Seanca është anuluar."
              : review.sent_at ? `Dërguar te GA · ${stamp(review.sent_at)}`
              : review.queued_for_delivery ? "Përfshirë në dërgesën 1H për GA."
              : review.confirmed_at && review.report_at && !review.can_send
                ? `Konfirmuar për emailin e GA · ${stamp(review.report_at)}`
                : review.confirmed_at ? `Konfirmuar · ${stamp(review.confirmed_at)}` : null}
          </p>
        </div>
      </>}
    </div>}
  </section>
}
