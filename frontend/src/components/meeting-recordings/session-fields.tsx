"use client"

import * as React from "react"
import { useAuth } from "@/lib/auth"
import { dmy, type MeetingDetail } from "@/lib/meeting-notes"
import { meetingTranslator } from "@/lib/meeting-notes-language"
import { recordingJson } from "@/lib/recording-outbox"
import { Label } from "@/components/ui/label"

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
  const day = requestedDay || current?.sessions.find(item => item.date === preferredDay)?.date
    || current?.sessions.filter(item => item.date <= current.today).at(-1)?.date
    || current?.sessions[0]?.date || ""
  const key = `${meetingId}:${day}`
  const session = current?.sessions.find(item => item.date === day)
  const defaultPage = session?.note_page_id === undefined ? current?.note_page_id : session.note_page_id
  const selectedPage = pageSelection?.key === key ? pageSelection.page : undefined
  const page = selectedPage ?? defaultPage ?? ""
  return {
    detail: current, day, page, setPage: (value: string) => setPageSelection({ key, page: value }),
    error: Boolean(meetingId && failedId === meetingId),
    ready: !meetingId || Boolean(current && day),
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
          list={`${idPrefix}-dates`} disabled={disabled} className="h-9 w-full rounded-md border bg-background px-3 text-sm" />
        : <select id={`${idPrefix}-date`} value={session.day} onChange={e => setDay(e.target.value)}
          disabled={disabled} className="h-9 w-full rounded-md border bg-background px-3 text-sm">
          <option value="" disabled>{t("Zgjidh seancën")}</option>
          {session.detail.sessions.map(item => <option key={item.date} value={item.date}>{dmy(item.date)}</option>)}
        </select>}
      {allowOtherDate && <datalist id={`${idPrefix}-dates`}>{session.detail.sessions.map(item =>
        <option key={item.date} value={item.date}>{dmy(item.date)}</option>)}</datalist>}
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
