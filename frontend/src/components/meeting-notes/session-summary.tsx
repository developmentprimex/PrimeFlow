"use client"

import * as React from "react"
import Link from "next/link"
import { useAuth } from "@/lib/auth"
import { clock, readError, type MeetingNote, type NoteSessionContext } from "@/lib/meeting-notes"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { TranscriptSummaryDialog, type TranscriptRequest } from "./transcript-summary-dialog"

type Finding = {
  topic: string
  status: "MENTIONED" | "DISCUSSED" | "PARTIAL" | "ANSWERED" | "DEFERRED"
  discussion: string
  answer: string | null
  remaining: string | null
  evidence: { recording_id: string; seconds: number; quote: string }[]
}

type SummaryResult = { notes: { id: string; content: string; findings: Finding[] }[]; topics: Finding[] }
type RecordingHref = (recordingId: string, seconds?: number) => string

type Summary = {
  status: "NONE" | "WAIT_TRANSCRIPT" | "QUEUED" | "GENERATING" | "READY" | "STALE" | "FAILED"
  configured: boolean
  can_shorten?: boolean
  has_transcript: boolean
  partial: boolean
  transcript_failed?: boolean
  recordings: { id: string; title: string; media_status: string; analysis_status: string | null; analysis_language?: string | null; no_audio?: boolean }[]
  result: SummaryResult | null
  result_sq?: SummaryResult | null
  result_version?: string | null
}


export function useSessionSummary(meetingId: string, day: string | null, revision: string) {
  const { apiFetch } = useAuth()
  const path = day ? `/meeting-notes/meetings/${meetingId}/session-summary?session=${day}` : ""
  const [state, setState] = React.useState<{ path: string; data?: Summary; error?: string }>()
  const [actionError, setActionError] = React.useState<{ path: string; message: string }>()
  const [pendingPath, setPendingPath] = React.useState("")
  const data = state?.path === path ? state.data : undefined
  const polling = data?.status === "WAIT_TRANSCRIPT" || data?.status === "QUEUED" || data?.status === "GENERATING"
  const transcribing = data?.recordings.some(recording =>
    ["QUEUED", "TRANSCRIBING", "SUMMARIZING"].includes(recording.analysis_status || ""))

  const refresh = React.useCallback(async (method: "GET" | "POST", signal?: AbortSignal, transcript?: TranscriptRequest) => {
    try {
      const response = await apiFetch(path, {
        method, cache: "no-store", signal,
        ...(transcript && { headers: { "Content-Type": "application/json" }, body: JSON.stringify(transcript) }),
      })
      if (!response.ok) throw new Error(await readError(response, "The session summary could not be loaded."))
      const next = await response.json() as Summary
      if (!signal?.aborted) setState({ path, data: next })
      return true
    } catch (error) {
      if (!signal?.aborted) {
        const message = error instanceof Error ? error.message : "The session summary could not be loaded."
        if (method === "POST") setActionError({ path, message })
        else setState(previous => ({ path, data: previous?.path === path ? previous.data : undefined, error: message }))
      }
      return false
    }
  }, [apiFetch, path])

  React.useEffect(() => {
    if (!path || pendingPath === path) return
    const controller = new AbortController()
    void Promise.resolve().then(() => refresh("GET", controller.signal))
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

  const generate = async (transcript?: TranscriptRequest) => {
    setActionError(undefined)
    setPendingPath(path)
    try { return await refresh("POST", undefined, transcript) }
    finally { setPendingPath(previous => previous === path ? "" : previous) }
  }
  const error = actionError?.path === path ? actionError.message : state?.path === path ? state.error : undefined
  return { data, error, polling, busy: pendingPath === path, generate }
}

type SummaryPoint = { text: string; source?: Finding["evidence"][number] }

function summaryPoints(findings: Finding[], textFor: (finding: Finding) => string | null, seen: Set<string>) {
  const points: SummaryPoint[] = []
  for (const finding of findings) {
    const text = textFor(finding)?.trim()
    if (!text) continue
    const key = text.toLowerCase().replace(/\s+/g, " ").replace(/[.!?]+$/, "")
    if (seen.has(key)) continue
    seen.add(key)
    points.push({ text, source: finding.evidence[0] })
  }
  return points
}

function SummaryPoints({ title, points, shqip, recordingHref }: {
  title?: string; points: SummaryPoint[]; shqip: boolean; recordingHref: RecordingHref
}) {
  if (!points.length) return null
  return <div className="min-w-0 space-y-1">
    {title && <h3 className="font-semibold">{title}</h3>}
    <ul className="list-disc space-y-1 pl-5">
      {points.map(({ text, source }) => {
        const time = source && clock(source.seconds)
        return <li key={text}>
          {text}
          {source && <>{" "}<Link href={recordingHref(source.recording_id, source.seconds)}
            aria-label={`${shqip ? "Hap regjistrimin në" : "Open recording at"} ${time}`}
            className="group relative inline-flex min-h-5 min-w-5 items-center justify-center rounded text-xs text-violet-800 hover:bg-violet-100 focus-visible:ring-2 focus-visible:ring-ring dark:text-violet-300 dark:hover:bg-violet-950">
            <span aria-hidden="true">▶</span>
            <span aria-hidden="true" className="pointer-events-none invisible absolute bottom-full left-0 z-10 whitespace-nowrap rounded border bg-popover px-1.5 py-0.5 text-popover-foreground shadow-sm group-hover:visible group-focus-visible:visible">
              {time}
            </span>
          </Link></>}
        </li>
      })}
    </ul>
  </div>
}

export function SessionSummaryPanel({ summary, meetingId, day, notes, recordingHref, children }: {
  summary: ReturnType<typeof useSessionSummary>
  meetingId: string
  day: string
  notes: MeetingNote[]
  recordingHref: RecordingHref
  children?: React.ReactNode
}) {
  const { data, error, busy, polling, generate } = summary
  const { apiFetch } = useAuth()
  const [shqip, setShqip] = React.useState(false)
  const [attempt, setAttempt] = React.useState(0)
  const [translation, setTranslation] = React.useState<{ version: string; result?: SummaryResult; error?: string }>()
  const version = data?.result_version
  const localized = data?.result_sq || (translation?.version === version ? translation?.result : undefined)
  const translationError = translation?.version === version ? translation?.error : undefined

  React.useEffect(() => {
    if (!shqip || !version || localized) return
    const controller = new AbortController()
    const translate = async () => {
      try {
        const response = await apiFetch(`/meeting-notes/meetings/${meetingId}/session-summary/translate?session=${day}`,
          { method: "POST", signal: controller.signal })
        if (!response.ok) throw new Error(await readError(response, "Përmbledhja në shqip nuk u përgatit."))
        const next = await response.json() as { version: string; result: SummaryResult }
        if (next.version !== version) throw new Error("Përmbledhja ndryshoi. Rifresko faqen dhe provo përsëri.")
        if (!controller.signal.aborted) setTranslation(next)
      } catch (failure) {
        if (!controller.signal.aborted) setTranslation({
          version, error: failure instanceof Error ? failure.message : "Përmbledhja në shqip nuk u përgatit.",
        })
      }
    }
    void translate()
    return () => controller.abort()
  }, [apiFetch, attempt, day, localized, meetingId, shqip, version])

  const savedResult = shqip && !translationError ? localized : data?.result
  const sessionNoteIds = new Set(notes.filter(note => note.meeting_id === meetingId && note.occurrence_date === day).map(note => note.id))
  const findings = savedResult
    ? [...savedResult.topics, ...savedResult.notes.filter(note => sessionNoteIds.has(note.id)).flatMap(note => note.findings)]
    : []
  const seen = new Set<string>()
  const open = summaryPoints(findings, item => item.remaining, seen)
  const answers = summaryPoints(findings, item => item.status === "ANSWERED" && !item.remaining ? item.answer : null, seen)
  const discussion = open.length || answers.length ? [] : summaryPoints(findings, item => item.answer || item.discussion || item.topic, seen)
  const title = shqip ? "Përmbledhja e seancës" : "Session Summary"
  const readyMedia = data?.recordings.filter(recording => recording.media_status === "READY" && !recording.no_audio) ?? []
  const generateLabel = data?.status === "WAIT_TRANSCRIPT" ? (shqip ? "Duke transkriptuar…" : "Transcribing…")
    : data?.status === "QUEUED" ? (shqip ? "Në radhë…" : "Queued…")
    : busy || polling ? (shqip ? "Duke përgatitur…" : "Generating…")
    : data?.status === "STALE" ? (shqip ? "Rifresko përmbledhjen" : "Refresh summary")
    : data?.status === "FAILED" ? (shqip ? "Riprovo përmbledhjen" : "Retry summary")
    : data?.status === "READY" ? (shqip ? "Shkurto përgjigjet" : "Shorten answers")
    : (shqip ? "Përgatit përmbledhjen" : "Generate Session Summary")
  return <section lang={shqip ? "sq" : "en"} aria-labelledby="meeting-session-summary-heading"
    className="space-y-3 rounded-md border p-3 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <h2 id="meeting-session-summary-heading" className="font-semibold">{title}</h2>
      <div className="flex flex-wrap items-center gap-2">
        <div role="group" aria-label={shqip ? "Gjuha e përmbledhjes" : "Summary language"} className="flex gap-1">
          <Button type="button" size="sm" variant={shqip ? "default" : "outline"} className="h-7 px-2 text-xs"
            aria-pressed={shqip} onClick={() => setShqip(true)}>Shqip</Button>
          <Button type="button" size="sm" variant={shqip ? "outline" : "default"} className="h-7 px-2 text-xs"
            aria-pressed={!shqip} onClick={() => setShqip(false)}>English</Button>
        </div>
        {data && (data.status !== "READY" || data.can_shorten) && (
          !data.has_transcript && readyMedia.length > 0 && data.configured
            ? <TranscriptSummaryDialog key={`${meetingId}:${day}`} recordings={readyMedia} shqip={shqip} busy={busy}
              error={error} generate={generate} trigger={<Button size="sm" variant="outline" disabled={busy || polling}>{generateLabel}</Button>} />
            : <Button size="sm" variant="outline" disabled={busy || polling || !data.has_transcript || !data.configured}
              onClick={() => void generate()}>{generateLabel}</Button>
        )}
      </div>
    </div>
    {error && <p role="alert" className="text-destructive">{error}</p>}
    {!data && !error && <p role="status">{shqip ? "Duke ngarkuar përmbledhjen…" : "Loading summary…"}</p>}
    {data?.status === "WAIT_TRANSCRIPT" && <p role="status" className="text-muted-foreground">
      {shqip ? "Përmbledhja nis automatikisht kur të përfundojë transkriptimi." : "The summary will start automatically after transcription."}
    </p>}
    {data?.status === "FAILED" && <p role="alert">
      {data.transcript_failed
        ? (shqip ? "Transkriptimi nuk përfundoi. Hape regjistrimin për hollësi ose provo përsëri."
          : "Transcription did not finish. Open the recording for details or retry.")
        : (shqip ? "Përmbledhja nuk u verifikua. Provo përsëri." : "The summary could not be verified. Retry generation.")}
    </p>}
    {data?.status === "STALE" && <p role="status">
      {shqip ? "Shënimet ose regjistrimet ndryshuan. Rifresko përmbledhjen." : "The meeting notes or recordings changed. Refresh the summary."}
    </p>}
    {data && !data.configured && <p className="text-muted-foreground">
      {shqip ? "Analiza e regjistrimit nuk është e disponueshme." : "Recording analysis is unavailable."}
    </p>}
    {data && !data.recordings.length && <p className="text-muted-foreground">
      {shqip ? "Lidh një regjistrim me këtë seancë për të përgatitur përmbledhjen." : "Link a recording to this session to generate its summary."}
    </p>}
    {data?.recordings.filter(recording => recording.media_status === "READY" && recording.analysis_status !== "READY")
      .map(recording => <p key={recording.id}><Link href={recordingHref(recording.id)} className="underline">
        {recording.title} · {recording.no_audio ? (shqip ? "Video pa audio" : "Video without audio")
          : (shqip ? "Hap regjistrimin për transkriptimin ose ecurinë" : "Open recording to transcribe or check progress")}
      </Link></p>)}
    {data?.partial && data.has_transcript && <p role="status" className="text-muted-foreground">
      {shqip ? "Përmbledhja përdor transkriptin e disponueshëm. Mund të mungojnë pjesë të audios."
        : "The summary uses the available transcript. Some audio may be missing."}
    </p>}
    {shqip && data?.result && !localized && (translationError ? <p role="alert" className="text-destructive">
      {translationError} Po shfaqet versioni anglisht. <Button type="button" variant="outline" size="sm" className="h-7 px-2"
        onClick={() => { setTranslation(undefined); setAttempt((value) => value + 1) }}>Riprovo</Button>
    </p> : <p role="status">Duke përgatitur përmbledhjen në shqip…</p>)}
    {savedResult && <>
      {(answers.length > 0 || open.length > 0) && <div className="grid max-w-5xl gap-3 md:grid-flow-col md:auto-cols-fr">
        <SummaryPoints title={shqip ? "Pikat e hapura" : "Open points"} points={open} shqip={shqip} recordingHref={recordingHref} />
        <SummaryPoints title={shqip ? "Përgjigjet kryesore" : "Key answers"} points={answers} shqip={shqip} recordingHref={recordingHref} />
      </div>}
      <SummaryPoints points={discussion} shqip={shqip} recordingHref={recordingHref} />
      {!open.length && !answers.length && !discussion.length && <p>
        {shqip ? "S’ka gjetje të verifikueshme në transkriptin e disponueshëm." : "No verifiable findings in the available transcript."}
      </p>}
    </>}
    {children}
  </section>
}

export function TranscriptAnswer({ note, findings, context, recordingHref, onChanged, onConflict }: {
  note: MeetingNote
  findings: Finding[]
  context?: NoteSessionContext
  recordingHref: RecordingHref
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
  const points = summaryPoints(findings, item => item.answer || item.remaining || item.discussion || item.topic, new Set())
  return <div className="mt-2 space-y-2 border-t pt-2 text-sm">
    <SummaryPoints title="From transcript" points={points} shqip={false} recordingHref={recordingHref} />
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
}
