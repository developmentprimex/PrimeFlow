"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { NotesTable } from "@/components/meeting-notes/notes-table"
import { PointStatusFilter } from "@/components/meeting-notes/point-status-filter"
import { noteWasDiscussed, SharedNoteOrigin } from "@/components/meeting-notes/shared-page"
import { MeetingSessionDetail } from "@/components/meeting-notes/session-detail"
import { useSidebar } from "@/components/sidebar-context"
import { useUsersMap } from "@/components/meeting-notes/use-lookups"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { meetingClientLabel } from "@/lib/meeting-client-label"
import { dmy, matchesMeetingPointStatus, readError, type MeetingNote, type MeetingNotePageDetail, type MeetingPointStatusFilter } from "@/lib/meeting-notes"

const selectClass = "h-9 rounded-md border bg-background px-2 text-sm"

export default function SharedMeetingPage() {
  const { pageId } = useParams<{ pageId: string }>()
  return <MeetingProtocol key={pageId} pageId={pageId} />
}

function MeetingProtocol({ pageId }: { pageId: string }) {
  const { apiFetch } = useAuth()
  const { collapseForPage } = useSidebar()
  const users = useUsersMap()
  const [page, setPage] = React.useState<MeetingNotePageDetail | null>(null)
  const [meetingId, setMeetingId] = React.useState("")
  const [date, setDate] = React.useState("")
  const [error, setError] = React.useState("")
  const [pointStatus, setPointStatus] = React.useState<MeetingPointStatusFilter>("all")
  const [revision, setRevision] = React.useState(0)
  const [editing, setEditing] = React.useState(false)

  React.useEffect(() => {
    if (editing) return collapseForPage()
  }, [collapseForPage, editing])

  React.useEffect(() => {
    const controller = new AbortController()
    void apiFetch(`/meeting-notes/pages/${pageId}`, { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Faqja e shënimeve nuk u ngarkua."))
      const data = await response.json() as MeetingNotePageDetail
      if (!controller.signal.aborted) {
        setPage(data)
        setError("")
      }
    }).catch((error: Error) => { if (!controller.signal.aborted) setError(error.message) })
    return () => controller.abort()
  }, [apiFetch, pageId, revision])

  const loaded = page !== null
  React.useEffect(() => {
    const anchor = window.location.hash.slice(1)
    if (loaded && anchor.startsWith("note-")) document.getElementById(anchor)?.scrollIntoView({ block: "nearest" })
  }, [loaded])

  if (!page) return error ? <p role="alert" className="text-sm text-destructive">{error}</p>
    : <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>

  const acceptsMeeting = (id: string | null) => !meetingId || meetingId === id
  const sessions = page.linked_sessions ?? []
  const dates = new Set(sessions.filter(session => acceptsMeeting(session.meeting_id)).map(session => session.date))
  for (const note of page.notes) {
    if (acceptsMeeting(note.meeting_id)) dates.add(note.occurrence_date)
    for (const change of page.history[note.id] ?? []) {
      if (acceptsMeeting(change.meeting_id)) dates.add(change.occurrence_date)
    }
  }
  const matchingSessions = date ? sessions.filter(session => session.date === date && acceptsMeeting(session.meeting_id)) : []
  const sessionForActions = matchingSessions.length === 1 ? matchingSessions[0] : undefined
  const notes = page.notes.filter(note => {
    if (!matchesMeetingPointStatus(note, pointStatus)) return false
    if (acceptsMeeting(note.meeting_id) && (!date || note.occurrence_date === date)) return true
    return (page.history[note.id] ?? []).some(change =>
      acceptsMeeting(change.meeting_id) && (!date || change.occurrence_date === date))
  })
  const kind = page.meetings.every((meeting) => meeting.kind === "EXTERNAL") && page.meetings.length ? "EXTERNAL" : "INTERNAL"
  const english = kind === "EXTERNAL"
  const sessionActionsLabel = english ? "Session actions" : "Veprimet e seancës"

  const getSessionContext = (note: MeetingNote) => {
    const session = sessionForActions && noteWasDiscussed(page, note, sessionForActions.meeting_id, date)
      ? sessionForActions
      : sessions.find(item => item.meeting_id === note.meeting_id && item.date === note.occurrence_date)
    return session ? { page_id: pageId, meeting_id: session.meeting_id, occurrence_date: session.date } : undefined
  }

  const updateNote = (note: MeetingNote) => {
    setPage(current => current && { ...current, notes: current.notes.map(item => item.id === note.id ? note : item) })
    setRevision(current => current + 1)
  }

  return <div className="min-w-0 space-y-4">
    <Link href="/meetings" className="text-sm text-muted-foreground underline">{english ? "← Meeting protocol" : "← Protokolli i takimeve"}</Link>
    <div>
      {page.client_name && <p title={page.client_name} className="text-sm text-muted-foreground">{meetingClientLabel(page.client_name)}</p>}
      <h1 className="text-2xl font-semibold">{page.title}</h1>
    </div>
    <div className="flex flex-wrap items-end gap-2">
      {!!page.meetings.length && <>
        {page.meetings.length > 1 && <label className="grid gap-1 text-xs font-medium">{english ? "Meeting" : "Takimi"}
          <select aria-label={english ? "Meeting" : "Takimi"} className={selectClass} value={meetingId} onChange={(event) => {
            setMeetingId(event.target.value)
            setDate("")
          }}>
            <option value="">{english ? "All meetings" : "Të gjitha takimet"}</option>
            {page.meetings.map((meeting) => <option key={meeting.id} value={meeting.id}>{meeting.title}</option>)}
          </select>
        </label>}
        <label className="grid gap-1 text-xs font-medium">{english ? "Session" : "Seanca"}
          <select aria-label={english ? "Session" : "Seanca"} className={selectClass} value={date} onChange={(event) => setDate(event.target.value)}>
            <option value="">{english ? "All sessions" : "Të gjitha seancat"}</option>
            {[...dates].sort().reverse().map(day => <option key={day} value={day}>{dmy(day)}</option>)}
          </select>
        </label>
      </>}
      <PointStatusFilter english={english} value={pointStatus} onChange={setPointStatus} />
      {page.notes.length > 0 && <Button type="button" variant="outline" className="h-9" onClick={() => setEditing(current => !current)}>
        {editing ? (english ? "Exit editing" : "Dil nga redaktimi") : (english ? "Edit protocol" : "Redakto protokollin")}
      </Button>}
      {sessionForActions && <Dialog onOpenChange={open => { if (!open) setRevision(current => current + 1) }}>
        <DialogTrigger asChild><Button size="sm" variant="outline">{sessionActionsLabel}</Button></DialogTrigger>
        <DialogContent aria-describedby={undefined} className="max-h-[90dvh] overflow-y-auto sm:max-w-[96vw]">
          <DialogHeader>
            <DialogTitle>{sessionForActions.title} · {dmy(date)}</DialogTitle>
          </DialogHeader>
          <React.Suspense fallback={<p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>}>
            <MeetingSessionDetail id={sessionForActions.meeting_id} date={date} />
          </React.Suspense>
        </DialogContent>
      </Dialog>}
    </div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {notes.length ? <NotesTable notes={notes} kind={kind} users={users}
      onNoteUpdated={updateNote} inlineEditing={editing} getSessionContext={getSessionContext}
      renderNoteContext={(note) => <SharedNoteOrigin page={page} note={note} users={users} english={english} showSessionLinks={false} />} />
      : <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
        {page.meetings.length ? (english ? "No notes in this view." : "Nuk ka pika për këtë pamje.") : "Lidhe këtë faqe nga detajet e një takimi."}
      </p>}
  </div>
}
