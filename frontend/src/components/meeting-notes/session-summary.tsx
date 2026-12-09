"use client"

import * as React from "react"
import Link from "next/link"
import { useAuth } from "@/lib/auth"
import { clock, dmy, readError, type MeetingNote, type NoteSessionContext } from "@/lib/meeting-notes"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"

type Finding = {
  topic: string
  status: "MENTIONED" | "DISCUSSED" | "PARTIAL" | "ANSWERED" | "DEFERRED"
  discussion: string
  answer: string | null
  remaining: string | null
  evidence: { recording_id: string; seconds: number; quote: string }[]
}

type Summary = {
  status: "NONE" | "QUEUED" | "GENERATING" | "READY" | "STALE" | "FAILED"
  configured: boolean
  can_shorten?: boolean
  has_transcript: boolean
  partial: boolean
  recordings: { id: string; title: string; media_status: string; analysis_status: string | null }[]
  result: { notes: { id: string; content: string; findings: Finding[] }[]; topics: Finding[] } | null
}

const statusLabel: Record<Finding["status"], string> = {
  MENTIONED: "Mentioned",
  DISCUSSED: "Discussed",
  PARTIAL: "Partially answered",
  ANSWERED: "Answered",
  DEFERRED: "Deferred",
}

export function useSessionSummary(meetingId: string, day: string | null, revision: string) {
  const { apiFetch } = useAuth()
  const path = day ? `/meeting-notes/meetings/${meetingId}/session-summary?session=${day}` : ""
  const [state, setState] = React.useState<{ path: string; data?: Summary; error?: string }>()
  const [pendingPath, setPendingPath] = React.useState("")
  const data = state?.path === path ? state.data : undefined
  const polling = data?.status === "QUEUED" || data?.status === "GENERATING"
  const transcribing = data?.recordings.some(recording =>
    ["QUEUED", "TRANSCRIBING", "SUMMARIZING"].includes(recording.analysis_status || ""))

  const refresh = React.useCallback(async (method: "GET" | "POST", signal?: AbortSignal) => {
    try {
      const response = await apiFetch(path, { method, cache: "no-store", signal })
      if (!response.ok) throw new Error(await readError(response, "The session summary could not be loaded."))
      const next = await response.json() as Summary
      if (!signal?.aborted) setState({ path, data: next })
    } catch (error) {
      if (!signal?.aborted) setState(previous => ({
        path, data: previous?.path === path ? previous.data : undefined,
        error: error instanceof Error ? error.message : "The session summary could not be loaded.",
      }))
    }
  }, [apiFetch, path])

  React.useEffect(() => {
    if (!path || pendingPath === path) return
    const controller = new AbortController()
    void refresh("GET", controller.signal)
    return () => controller.abort()
  }, [path, pendingPath, refresh, revision])

  React.useEffect(() => {
    if (!path || pendingPath === path) return
    const controller = new AbortController()
    const check = () => void refresh("GET", controller.signal)
    const timer = polling || transcribing ? window.setInterval(check, 4000) : undefined
    window.addEventListener("focus", check)
    return () => {
      controller.abort()
      window.removeEventListener("focus", check)
      if (timer !== undefined) window.clearInterval(timer)
    }
  }, [path, pendingPath, polling, refresh, transcribing])

  const generate = async () => {
    setPendingPath(path)
    try { await refresh("POST") }
    finally { setPendingPath(previous => previous === path ? "" : previous) }
  }
  return { data, error: state?.path === path ? state.error : undefined, polling, busy: pendingPath === path, generate }
}

function FindingsList({ findings, compact = false }: { findings: Finding[]; compact?: boolean }) {
  return <ul className="space-y-2">
    {findings.map((item, index) => {
      const sources = item.evidence.filter((evidence, index, all) => all.findIndex(source =>
        source.recording_id === evidence.recording_id && source.seconds === evidence.seconds) === index)
      return <li key={index} className="space-y-1">
        <p className="font-medium">{item.topic} <span className="font-normal text-muted-foreground">· {statusLabel[item.status]}</span></p>
        {item.discussion && (!compact || (!item.answer && !item.remaining)) && <p>{item.discussion}</p>}
        {item.answer && <p>{item.answer}</p>}
        {item.remaining && <p><strong>Open</strong> · {item.remaining}</p>}
        <div className="flex flex-wrap gap-3">
          {sources.map((evidence, evidenceIndex) => <Link key={evidenceIndex}
            href={`/meeting-recordings/${evidence.recording_id}?t=${evidence.seconds}`}
            title={evidence.quote} className="text-violet-800 underline dark:text-violet-300">
            ▶ {clock(evidence.seconds)}{sources.length > 1 ? ` · Source ${evidenceIndex + 1}` : ""}
          </Link>)}
        </div>
      </li>
    })}
  </ul>
}

function SummaryHighlights({ title, items, field }: {
  title: string
  items: Finding[]
  field: "answer" | "remaining"
}) {
  if (!items.length) return null
  return <div className="space-y-1">
    <h3 className="font-semibold">{title}</h3>
    <ul className="list-disc space-y-1 pl-5">{items.slice(0, 3).map((item, index) =>
      <li key={index}>{item[field]}</li>)}</ul>
    {items.length > 3 && <p className="text-xs text-muted-foreground">+{items.length - 3} in the details below</p>}
  </div>
}

export function SessionSummaryPanel({ summary, day, notes, visibleNotes }: {
  summary: ReturnType<typeof useSessionSummary>
  day: string
  notes: MeetingNote[]
  visibleNotes: MeetingNote[]
}) {
  const { data, error, busy, polling, generate } = summary
  const byId = new Map(notes.map(note => [note.id, note]))
  const visible = new Set(visibleNotes.map(note => note.id))
  const findings = data?.result ? [...data.result.topics, ...data.result.notes.flatMap(note => note.findings)] : []
  const answers = findings.filter(item => item.status === "ANSWERED" && item.answer && !item.remaining)
  const open = findings.filter(item => item.remaining)
  const questionCount = data?.result?.notes.length ?? 0
  return <section aria-label="Session Summary" className="space-y-3 rounded-md border p-3 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 className="font-semibold">Session Summary <span className="font-normal text-muted-foreground">· {dmy(day)}</span></h2>
      {data && (data.status !== "READY" || data.can_shorten) && <Button size="sm" variant="outline" disabled={busy || polling || !data.has_transcript || !data.configured}
        onClick={() => void generate()}>
        {data.status === "QUEUED" ? "Queued…" : busy || polling ? "Generating…" : data.status === "STALE" ? "Refresh summary" : data.status === "FAILED" ? "Retry summary" : data.status === "READY" ? "Shorten answers" : "Generate Session Summary"}
      </Button>}
    </div>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {!data && !error && <p role="status">Loading summary…</p>}
    {data?.status === "QUEUED" && <p role="status" className="text-muted-foreground">Waiting for the background worker.</p>}
    {data?.status === "FAILED" && <p role="alert">The summary could not be verified. Retry generation.</p>}
    {data?.status === "STALE" && <p role="status">The meeting notes or recordings changed. Refresh the summary.</p>}
    {data && !data.configured && <p className="text-muted-foreground">Recording analysis is unavailable.</p>}
    {data && !data.recordings.length && <p className="text-muted-foreground">Link a recording to this session to generate its summary.</p>}
    {data?.recordings.filter(recording => recording.media_status === "READY" && recording.analysis_status !== "READY")
      .map(recording => <p key={recording.id}><Link href={`/meeting-recordings/${recording.id}`} className="underline">
        {recording.title} · Open recording to transcribe or check progress
      </Link></p>)}
    {data?.partial && data.has_transcript && <p role="status" className="text-muted-foreground">The summary uses the available transcript. Some audio may be missing.</p>}
    {data?.result && <>
      {(answers.length > 0 || open.length > 0) && <div className="grid gap-3 md:grid-cols-2">
        <SummaryHighlights title="Key answers" items={answers} field="answer" />
        <SummaryHighlights title="Open points" items={open} field="remaining" />
      </div>}
      {(questionCount > 0 || data.result.topics.length > 0) && <details className="space-y-2">
        <summary className="cursor-pointer font-medium underline">
          {questionCount ? `View all ${questionCount} ${questionCount === 1 ? "question" : "questions"}` : "View discussion details"}
        </summary>
        {data.result.topics.length > 0 && <div className="space-y-2">
          <h3 className="font-semibold">Other topics and decisions</h3><FindingsList findings={data.result.topics} />
        </div>}
        {data.result.notes.map(note => <details key={note.id} className="rounded border px-3 py-2">
          <summary className="cursor-pointer">
            <span className="font-medium">{note.content.trim().split("\n")[0].replace(/^\s*[-*]\s+/, "").replaceAll("**", "").slice(0, 150)}</span>
            <span className="text-muted-foreground"> · {note.findings.length
              ? [...new Set(note.findings.map(item => statusLabel[item.status]))].join(", ")
              : "No evidence in the available transcript"}
            </span>
          </summary>
          {note.findings.length > 0 && <div className="mt-2"><FindingsList findings={note.findings} /></div>}
          {byId.get(note.id)?.answer?.trim() && <p className="mt-2 whitespace-pre-wrap">
            <strong>Manual answer</strong> · {byId.get(note.id)?.answer}
          </p>}
          {visible.has(note.id) && <Link href={`#note-${note.id}`} className="mt-2 inline-block underline">Go to note</Link>}
        </details>)}
      </details>}
      {!data.result.notes.length && !data.result.topics.length && <p>No verifiable findings in the available transcript.</p>}
    </>}
  </section>
}

export function TranscriptAnswer({ note, findings, context, onChanged, onConflict }: {
  note: MeetingNote
  findings: Finding[]
  context?: NoteSessionContext
  onChanged: (note: MeetingNote) => void
  onConflict: () => void
}) {
  const { apiFetch } = useAuth()
  const [draft, setDraft] = React.useState<{ text: string; version: string }>()
  const [error, setError] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const proposal = [...new Set(findings.map(item => item.answer).filter(Boolean))].join("\n")
  const original = note.answer?.trim() || ""
  const conflict = draft && draft.version !== note.updated_at
  if (!findings.length) return null
  const prepare = (append: boolean) => {
    setError("")
    setDraft({ text: append && original ? `${original}\n\n${proposal}` : proposal, version: note.updated_at })
  }
  const save = async () => {
    if (!draft || conflict) return
    setSaving(true)
    setError("")
    try {
      const response = await apiFetch(`/meeting-notes/${note.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ answer: draft.text, expected_updated_at: draft.version, session_context: context }),
      })
      if (!response.ok) {
        if (response.status === 409) onConflict()
        throw new Error(await readError(response, "The answer could not be saved."))
      }
      onChanged(await response.json() as MeetingNote)
      setDraft(undefined)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "The answer could not be saved.")
    } finally { setSaving(false) }
  }
  return <details className="mt-2 border-t pt-2 text-sm">
    <summary className="cursor-pointer font-medium">From transcript</summary>
    <div className="mt-2 space-y-2">
      <FindingsList findings={findings} compact />
      {proposal && <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => prepare(Boolean(original))}>
          {original ? "Add to Answer" : "Use in Answer"}
        </Button>
        {original && <Button type="button" variant="outline" size="sm" disabled={saving} onClick={() => prepare(false)}>Review replacement</Button>}
      </div>}
      {draft && <div className="space-y-2">
        <Textarea aria-label="Review answer" maxLength={10000} value={draft.text} disabled={saving}
          onChange={event => setDraft({ ...draft, text: event.target.value })} />
        {conflict && <p role="alert">The manual answer changed. Review the current text before preparing a new draft.</p>}
        <div className="flex gap-2">
          <Button size="sm" disabled={saving || Boolean(conflict) || !draft.text.trim() || draft.text.length > 10000}
            onClick={() => void save()}>Save Answer</Button>
          <Button size="sm" variant="ghost" disabled={saving} onClick={() => { setDraft(undefined); setError("") }}>Cancel</Button>
        </div>
      </div>}
      {error && <p role="alert" className="text-destructive">{error}</p>}
    </div>
  </details>
}
