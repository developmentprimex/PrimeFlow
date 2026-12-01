"use client"

import * as React from "react"
import Link from "next/link"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { readError, type MeetingDetail } from "@/lib/meeting-notes"

type Transcript = {
  status: "none" | "recording" | "processing" | "ready" | "failed"
  lines: { speaker: string; at?: string; time?: string; text: string }[]
  summary: string[]
  decisions: string[]
  actions: ({ text: string; owner: string | null; due: string | null } | string)[]
  open_points: string[]
  partial: boolean
  can_retry?: boolean
  recording_notice_at?: string | null
  error: string | null
}

type ExternalMeeting = { id: string; title: string; client_name: string | null; starts_at: string | null }

const labels = {
  none: "Nuk ka transkript",
  recording: "Duke regjistruar",
  processing: "Duke përgatitur transkriptin",
  ready: "Transkripti gati",
  failed: "Regjistrimi dështoi",
}

type ConflictMeeting = { meeting_id: string; title: string; day: string; start: string }
type RecordingConflict = { message: string; meetings: ConflictMeeting[]; active?: { meeting_id: string; date: string } }

export function TakIntRecording({ detail, day, onLinkChanged }: {
  detail: MeetingDetail
  day: string
  onLinkChanged: () => Promise<void>
}) {
  const { apiFetch } = useAuth()
  const { meeting, related_external_meeting: related } = detail
  const [transcript, setTranscript] = React.useState<Transcript | null>(null)
  const [error, setError] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [joining, setJoining] = React.useState(false)
  const [conflict, setConflict] = React.useState<RecordingConflict | null>(null)
  const [editing, setEditing] = React.useState(false)
  const [query, setQuery] = React.useState("")
  const [options, setOptions] = React.useState<ExternalMeeting[]>([])
  const [selected, setSelected] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const canEdit = detail.can_edit_meeting && !meeting.paired_external_meeting_id && !meeting.pre_external_meeting_id
  const [readable, setReadable] = React.useState(true)
  const ready = transcript?.status === "ready"
  const shouldPoll = day === detail.today || transcript?.status === "recording" || transcript?.status === "processing"

  React.useEffect(() => {
    if (ready || !readable) return
    const abort = new AbortController()
    const load = async () => {
      try {
        const response = await apiFetch(`/meeting-notes/meetings/${meeting.id}/tak-int-transcript?session=${day}`, {
          cache: "no-store", signal: abort.signal,
        })
        if (abort.signal.aborted) return
        if (response.status === 403 || response.status === 404) { setReadable(false); return }
        if (!response.ok) throw new Error(await readError(response, "Transkripti nuk u ngarkua."))
        const data: Transcript = await response.json()
        if (abort.signal.aborted) return
        setTranscript(data)
        setError("")
        if (data.status !== "none" || data.error) setJoining(false)
      } catch (error) {
        if (!abort.signal.aborted) setError(error instanceof Error ? error.message : "Transkripti nuk u ngarkua.")
      }
    }
    void load()
    const timer = shouldPoll ? window.setInterval(() => void load(), 5000) : undefined
    return () => { abort.abort(); if (timer !== undefined) window.clearInterval(timer) }
  }, [apiFetch, day, meeting.id, readable, ready, shouldPoll])

  React.useEffect(() => {
    if (!editing) return
    const abort = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const response = await apiFetch(`/meetings/${meeting.id}/related-external-options?query=${encodeURIComponent(query)}`, { signal: abort.signal })
        if (!response.ok) throw new Error(await readError(response, "Takimet externe nuk u ngarkuan."))
        const matches: ExternalMeeting[] = await response.json()
        if (!abort.signal.aborted) setOptions(matches)
      } catch (error) {
        if (!abort.signal.aborted) toast.error(error instanceof Error ? error.message : "Takimet externe nuk u ngarkuan.")
      }
    }, 250)
    return () => { abort.abort(); window.clearTimeout(timer) }
  }, [apiFetch, editing, meeting.id, query])

  const control = async (action: "start" | "stop", target?: { id: string; day: string }) => {
    setBusy(true)
    try {
      const response = await apiFetch(`/ga-assistant/mira/${action}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ meeting_id: target?.id || meeting.id, date: target?.day || day,
          ...(action === "start" && target ? { confirm_overlap: true } : {}) }),
      })
      if (!response.ok) throw new Error(await readError(response, "Veprimi nuk u krye."))
      const result = await response.json()
      if (result.status === "conflict") { setConflict(result); return }
      setConflict(null)
      setJoining(action === "start" && (!target || target.id === meeting.id))
      if (action === "stop") toast.success("Kërkesa për ndalim u dërgua.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Veprimi nuk u krye.")
    } finally { setBusy(false) }
  }

  const saveLink = async (id: string | null) => {
    setSaving(true)
    try {
      const response = await apiFetch(`/meetings/${meeting.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ related_external_meeting_id: id }),
      })
      if (!response.ok) throw new Error(await readError(response, "Lidhja nuk u ruajt."))
      await onLinkChanged()
      setEditing(false)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Lidhja nuk u ruajt.")
    } finally { setSaving(false) }
  }

  const state = transcript?.status
  const active = joining || state === "recording"
  const canStart = day === detail.today && (state === "none" || transcript?.can_retry)
    && !["held", "canceled"].includes(detail.sessions.find((session) => session.date === day)?.status ?? "")

  return <section className="space-y-3 rounded-lg border p-3">
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <span className="font-medium">Takimi ekstern</span>
      {related ? <Link className="underline" href={`/meetings/${related.id}`}>{related.title}</Link> : <span className="text-muted-foreground">Pa lidhje</span>}
      {canEdit && <Button type="button" size="sm" variant="outline" onClick={() => {
        setSelected(""); setQuery(""); setOptions([]); setEditing(!editing)
      }}>{editing ? "Anulo" : related ? "Ndrysho lidhjen" : "Lidh TAK EXT"}</Button>}
    </div>
    {editing && <div className="flex flex-wrap items-center gap-2">
      <Input aria-label="Kërko takim ekstern" placeholder="Kërko sipas titullit ose klientit" className="w-64" value={query} onChange={(event) => { setQuery(event.target.value); setSelected("") }} />
      <select aria-label="Zgjidh takimin ekstern" className="h-9 max-w-full rounded-md border bg-background px-2 text-sm" value={selected} onChange={(event) => setSelected(event.target.value)}>
        <option value="">Zgjidh takimin</option>
        {options.map((option) => <option key={option.id} value={option.id}>{[option.title, option.client_name, option.starts_at && new Date(option.starts_at).toLocaleDateString("sq-AL")].filter(Boolean).join(" · ")}</option>)}
      </select>
      <Button type="button" size="sm" disabled={!selected || saving} onClick={() => void saveLink(selected)}>Ruaj lidhjen</Button>
      {related && <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => void saveLink(null)}>Hiq lidhjen</Button>}
    </div>}
    {readable && <div className="flex flex-wrap items-center gap-2">
      <h2 className="text-sm font-semibold">Transkripti TAK INT</h2>
      <span className="text-sm text-muted-foreground" role="status">{joining ? "Duke u lidhur" : state ? labels[state] : error ? "" : "Duke ngarkuar"}</span>
      {detail.can_control_tak_int && (active || canStart) && <Button type="button" size="sm" variant={active ? "outline" : "default"} disabled={busy} onClick={() => void control(active ? "stop" : "start")}>{active ? "Ndalo Mira" : "Fillo Mira"}</Button>}
    </div>}
    {conflict && <div className="space-y-2 text-sm" role="status">
      <p>{conflict.message}</p>
      <div className="flex flex-wrap gap-2">
        {conflict.active ? <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => {
          const active = conflict.active
          if (active) void control("stop", { id: active.meeting_id, day: active.date })
        }}>Ndalo takimin aktiv</Button> : conflict.meetings.map((item) =>
          <Button key={item.meeting_id} type="button" size="sm" variant="outline" disabled={busy}
            onClick={() => void control("start", { id: item.meeting_id, day: item.day })}>
            {item.title} · {new Date(item.start).toLocaleTimeString("sq-AL", { hour: "2-digit", minute: "2-digit", timeZone: "Europe/Belgrade" })}
          </Button>)}
      </div>
    </div>}
    {(error || transcript?.error || transcript?.partial) && <p className="text-sm text-muted-foreground">{error || transcript?.error || "Transkripti mund të jetë i pjesshëm."}</p>}
    {ready && transcript && <>
      {([["Përmbledhja", transcript.summary], ["Vendimet", transcript.decisions],
        ["Veprimet", transcript.actions.map((action) => typeof action === "string" ? action : [action.text, action.owner, action.due].filter(Boolean).join(" · "))],
        ["Pikat e hapura", transcript.open_points]] as const).map(([label, lines]) => lines.length > 0 && <div key={label} className="space-y-1">
        <h3 className="text-sm font-medium">{label}</h3>
        <ul className="list-disc pl-5 text-sm">{lines.map((line, index) => <li key={index}>{line}</li>)}</ul>
      </div>)}
    </>}
    {transcript?.recording_notice_at && <p className="text-xs text-muted-foreground">
      Njoftimi në Discord · <time dateTime={transcript.recording_notice_at}>
        {new Date(transcript.recording_notice_at).toLocaleString("sq-AL", { timeZone: "Europe/Belgrade" })}
      </time>
    </p>}
    {!!transcript?.lines.length && <details>
        <summary className="cursor-pointer text-sm font-medium">Shfaq transkriptin</summary>
        <ol className="divide-y text-sm">{transcript.lines.map((line, index) => <li key={index} className="space-y-1 py-2">
          <div className="flex items-baseline gap-2"><time dateTime={line.at || line.time} className="text-xs text-muted-foreground">{new Date(line.at || line.time || "").toLocaleTimeString("sq-AL", { timeZone: "Europe/Belgrade" })}</time><strong>{line.speaker}</strong></div>
          <p>{line.text}</p>
        </li>)}</ol>
      </details>}
  </section>
}
