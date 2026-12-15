"use client"

import * as React from "react"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate, type MeetingDetail } from "@/lib/meeting-notes"
import { meetingTranslator } from "@/lib/meeting-notes-language"
import { recordingJson } from "@/lib/recording-outbox"
import type { MeetingRecording } from "@/lib/recording-types"
import { Label } from "@/components/ui/label"

export function linkExpectation(recording: MeetingRecording) {
  return {
    expected_meeting_id: recording.meeting_id,
    expected_occurrence_date: recording.meeting_id
      ? recording.occurrence_date || isoDate(new Date(recording.recording_started_at)) : null,
  }
}

export function confirmRecordingLink(recording: MeetingRecording, target: MeetingDetail, day: string, english = false) {
  const recorded = isoDate(new Date(recording.recording_started_at))
  const previous = linkExpectation(recording).expected_occurrence_date
  const moving = recording.meeting_id && (recording.meeting_id !== target.meeting.id || previous !== day)
  if (!moving && recorded === day) return true
  const t = meetingTranslator(english)
  const lines = [`${recording.title} · ${dmy(recorded)}`]
  if (moving) lines.push(`${t("Lidhja aktuale")}: ${recording.meeting_title} · ${dmy(previous)}`)
  lines.push(`${t("Lidh me")}: ${target.meeting.title} · ${dmy(day)}`)
  return window.confirm(lines.join("\n"))
}

export function useRecordingSession(meetingId: string, requestedDay: string, preferredDay = "") {
  const { apiFetch } = useAuth()
  const [detail, setDetail] = React.useState<MeetingDetail | null>(null)
  const [failedId, setFailedId] = React.useState("")
  const [pageSelection, setPageSelection] = React.useState<{ key: string; page: string } | null>(null)
  React.useEffect(() => {
    if (!meetingId) return
    let active = true
    void apiFetch(`/meeting-notes/meetings/${meetingId}`, { cache: "no-store" }).then(recordingJson)
      .then((data: MeetingDetail) => { if (active) { setDetail(data); setFailedId("") } })
      .catch(() => { if (active) setFailedId(meetingId) })
    return () => { active = false }
  }, [apiFetch, meetingId])
  const current = detail?.meeting.id === meetingId ? detail : null
  const preferred = preferredDay || current?.today
  const day = requestedDay || current?.sessions.find(item => item.date === preferred && item.status !== "canceled")?.date || ""
  const future = Boolean(current && day > current.today)
  const key = `${meetingId}:${day}`
  const session = current?.sessions.find(item => item.date === day)
  const [clock, setClock] = React.useState(() => new Date())
  React.useEffect(() => {
    if (!current || day !== current.today) return
    const timer = window.setInterval(() => setClock(new Date()), 30_000)
    return () => window.clearInterval(timer)
  }, [current, day])
  const start = current?.meeting.starts_at ? new Date(current.meeting.starts_at) : null
  const scheduled = new Date(clock)
  if (start) scheduled.setHours(start.getHours(), start.getMinutes(), start.getSeconds(), 0)
  const tooEarly = Boolean(start && day === current?.today && session?.status !== "held"
    && (isoDate(start) === day || current?.meeting.recurrence_type)
    && scheduled.getTime() > clock.getTime() + 15 * 60_000)
  const defaultPage = session?.note_page_id === undefined ? current?.note_page_id : session.note_page_id
  const selectedPage = pageSelection?.key === key ? pageSelection.page : undefined
  const page = selectedPage ?? defaultPage ?? ""
  return {
    detail: current, day, page, setPage: (value: string) => setPageSelection({ key, page: value }),
    error: Boolean(meetingId && failedId === meetingId),
    future, tooEarly, canceled: session?.status === "canceled",
    ready: !meetingId || Boolean(current && day && !future && !tooEarly && session?.status !== "canceled"),
    registration: meetingId && day ? { occurrence_date: day,
      ...(current?.kind === "EXTERNAL" && selectedPage !== undefined ? { note_page_id: selectedPage || null } : {}) } : {},
  }
}

export function RecordingSessionFields({ session, idPrefix, disabled, setDay, allowOtherDate = false, english = false, showNotePage = true }: {
  session: ReturnType<typeof useRecordingSession>
  idPrefix: string
  disabled: boolean
  setDay: (day: string) => void
  allowOtherDate?: boolean
  english?: boolean
  showNotePage?: boolean
}) {
  const t = meetingTranslator(english)
  if (!session.detail) return <p role="status" className="text-sm text-muted-foreground">
    {t(session.error ? "Seancat nuk u ngarkuan. Rifresko faqen ose zgjidh një takim tjetër." : "Duke ngarkuar seancat…")}
  </p>
  return <>
    <div className="space-y-2">
      <Label htmlFor={`${idPrefix}-date`}>{t("Data e seancës")}</Label>
      {allowOtherDate
        ? <input type="date" required id={`${idPrefix}-date`} value={session.day} onChange={e => setDay(e.target.value)}
          max={session.detail.today} list={`${idPrefix}-dates`} disabled={disabled} className="h-9 w-full rounded-md border bg-background px-3 text-sm" />
        : <select id={`${idPrefix}-date`} value={session.day} onChange={e => setDay(e.target.value)}
          disabled={disabled} className="h-9 w-full rounded-md border bg-background px-3 text-sm">
          <option value="" disabled>{t("Zgjidh seancën")}</option>
          {session.detail.sessions.map(item => <option key={item.date} disabled={item.date > session.detail!.today || item.status === "canceled"} value={item.date}>{dmy(item.date)}</option>)}
        </select>}
      {allowOtherDate && <datalist id={`${idPrefix}-dates`}>{session.detail.sessions.filter(item => item.date <= session.detail!.today && item.status !== "canceled").map(item =>
        <option key={item.date} value={item.date}>{dmy(item.date)}</option>)}</datalist>}
      {session.tooEarly && <p role="alert" className="text-sm text-destructive">{t("Seanca mund të lidhet 15 minuta para fillimit.")}</p>}
      {session.future && <p role="alert" className="text-sm text-destructive">{t("Nuk mund të lidhësh regjistrimin me një seancë të ardhshme.")}</p>}
      {session.canceled && <p role="alert" className="text-sm text-destructive">{t("Seanca është anuluar.")}</p>}
    </div>
    {showNotePage && <div className="space-y-2">
      <Label htmlFor={`${idPrefix}-page`}>{t("Faqja e shënimeve")}</Label>
      <select id={`${idPrefix}-page`} value={session.page} onChange={e => session.setPage(e.target.value)}
        disabled={disabled} className="h-9 w-full rounded-md border bg-background px-3 text-sm">
        <option value="">{t("Pa faqe shënimesh")}</option>
        {session.detail.note_pages?.map(page => <option key={page.id} value={page.id}>{page.title}</option>)}
      </select>
    </div>}
  </>
}
