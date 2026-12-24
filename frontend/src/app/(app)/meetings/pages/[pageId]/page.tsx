"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { NotesTable } from "@/components/meeting-notes/notes-table"
import { PointStatusFilter } from "@/components/meeting-notes/point-status-filter"
import { meetingSessionLink, noteWasDiscussed, SharedNoteOrigin } from "@/components/meeting-notes/shared-page"
import { useUsersMap } from "@/components/meeting-notes/use-lookups"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { dmy, matchesMeetingPointStatus, readError, type MeetingDetail, type MeetingNotePageDetail, type MeetingPointStatusFilter } from "@/lib/meeting-notes"

const selectClass = "h-9 rounded-md border bg-background px-2 text-sm"

export default function SharedMeetingPage() {
  const { pageId } = useParams<{ pageId: string }>()
  const { apiFetch } = useAuth()
  const users = useUsersMap()
  const [page, setPage] = React.useState<MeetingNotePageDetail | null>(null)
  const [meetingId, setMeetingId] = React.useState("")
  const [sessions, setSessions] = React.useState<MeetingDetail["sessions"]>([])
  const [date, setDate] = React.useState("")
  const [error, setError] = React.useState("")
  const [sessionError, setSessionError] = React.useState("")
  const [pointStatus, setPointStatus] = React.useState<MeetingPointStatusFilter | null>(null)

  React.useEffect(() => {
    const controller = new AbortController()
    void apiFetch(`/meeting-notes/pages/${pageId}`, { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Faqja e shënimeve nuk u ngarkua."))
      setPage(await response.json() as MeetingNotePageDetail)
    }).catch((error: Error) => { if (!controller.signal.aborted) setError(error.message) })
    return () => controller.abort()
  }, [apiFetch, pageId])

  React.useEffect(() => {
    if (!meetingId) return
    const controller = new AbortController()
    void apiFetch(`/meeting-notes/meetings/${meetingId}`, { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Seancat nuk u ngarkuan."))
      const detail = await response.json() as MeetingDetail
      if (!controller.signal.aborted) setSessions(detail.sessions)
    }).catch((error: Error) => { if (!controller.signal.aborted) setSessionError(error.message) })
    return () => controller.abort()
  }, [apiFetch, meetingId])

  if (error) return <p role="alert" className="text-sm text-destructive">{error}</p>
  if (!page || page.id !== pageId) return <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>

  const activePointStatus = pointStatus ?? (date ? "all" : "open")
  const notes = page.notes.filter((note) => (!date || noteWasDiscussed(page, note, meetingId, date))
    && matchesMeetingPointStatus(note, activePointStatus))
  const kind = page.meetings.every((meeting) => meeting.kind === "EXTERNAL") && page.meetings.length ? "EXTERNAL" : "INTERNAL"
  const english = kind === "EXTERNAL"
  return <div className="min-w-0 space-y-4">
    <Link href="/meetings" className="text-sm text-muted-foreground underline">{english ? "← Meeting protocol" : "← Protokolli i takimeve"}</Link>
    <div>
      {page.client_name && <p className="text-sm text-muted-foreground">{page.client_name}</p>}
      <h1 className="text-2xl font-semibold">{page.title}</h1>
    </div>
    <div className="flex flex-wrap items-end gap-2">
      {!!page.meetings.length && <>
        <label className="grid gap-1 text-xs font-medium">{english ? "Meeting" : "Takimi"}
          <select className={selectClass} value={meetingId} onChange={(event) => {
            setMeetingId(event.target.value)
            setSessions([])
            setDate("")
            setSessionError("")
          }}>
            <option value="">{english ? "Select a meeting" : "Zgjidh takimin"}</option>
            {page.meetings.map((meeting) => <option key={meeting.id} value={meeting.id}>{meeting.title}</option>)}
          </select>
        </label>
        {meetingId && <label className="grid gap-1 text-xs font-medium">{english ? "Session" : "Seanca"}
          <select className={selectClass} value={date} onChange={(event) => setDate(event.target.value)}>
            <option value="">{english ? "All sessions" : "Të gjitha seancat"}</option>
            {sessions.map((session) => <option key={session.date} value={session.date}>
              {dmy(session.date)}{session.status === "canceled" ? (english ? " · Canceled" : " · Anuluar") : ""}
            </option>)}
          </select>
        </label>}
        {date && <Button size="sm" asChild><Link href={meetingSessionLink(meetingId, date)}>{english ? "Open session to add or edit notes" : "Hap seancën për të shtuar ose redaktuar pika"}</Link></Button>}
      </>}
      <PointStatusFilter english={english} value={activePointStatus} onChange={setPointStatus} />
    </div>
    {sessionError && <p role="alert" className="text-sm text-destructive">{sessionError}</p>}
    {notes.length ? <NotesTable notes={notes} kind={kind} users={users}
      renderNoteContext={(note) => <SharedNoteOrigin page={page} note={note} users={users} english={english} />} />
      : <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
        {page.meetings.length ? (english ? "No notes in this view." : "Nuk ka pika për këtë pamje.") : "Lidhe këtë faqe nga detajet e një takimi."}
      </p>}
  </div>
}
