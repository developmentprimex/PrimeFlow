"use client"

import Link from "next/link"
import { dmy, userName, type LookupUser, type MeetingNote, type MeetingNotePageDetail } from "@/lib/meeting-notes"

const changeLabels: Record<string, [string, string]> = {
  content: ["Pika", "Item"], answer: ["Përgjigjja", "Answer"], kind: ["Lloji", "Type"],
  reference: ["Referenca", "Reference"], assignee_user_id: ["Përgjegjësi", "Owner"],
  due_date: ["Afati", "Deadline"], manual_status: ["Statusi", "Status"], is_closed: ["Mbyllja", "Closure"],
}

function meetingSessionLink(meetingId: string, date: string, noteId: string) {
  return `/meetings/${meetingId}?date=${date}#note-${noteId}`
}

export function noteWasDiscussed(page: MeetingNotePageDetail, note: MeetingNote, meetingId: string, date: string) {
  return (note.meeting_id === meetingId && note.occurrence_date === date)
    || (page.history[note.id] ?? []).some((event) => event.meeting_id === meetingId && event.occurrence_date === date)
}

export function SharedNoteOrigin({ page, note, users, english, showSessionLinks = true }: {
  page: MeetingNotePageDetail
  note: MeetingNote
  users: Map<string, LookupUser>
  english: boolean
  showSessionLinks?: boolean
}) {
  const title = page.meetings.find((meeting) => meeting.id === note.meeting_id)?.title
  const history = page.history[note.id] ?? []
  return <div className="space-y-1 text-xs text-slate-700">
    {showSessionLinks ? <Link className="font-medium underline" href={meetingSessionLink(note.meeting_id, note.occurrence_date, note.id)}>
      {title || dmy(note.occurrence_date)}
    </Link> : title && <span className="font-medium">{title}</span>}
    {!!history.length && <details>
      <summary className="cursor-pointer">{english ? "History" : "Historiku"} ({history.length})</summary>
      <ul className="mt-1 space-y-1 pl-3">
        {history.map((event) => {
          const source = `${event.meeting_title} · ${dmy(event.occurrence_date)}`
          const labels = event.changed_fields.map((field) => changeLabels[field]?.[english ? 1 : 0] ?? field)
          return <li key={event.id}>
            {showSessionLinks && event.meeting_id ? <Link className="underline" href={meetingSessionLink(event.meeting_id, event.occurrence_date, note.id)}>{source}</Link> : source}
            {event.author_id && ` · ${userName(users, event.author_id)}`} · {labels.join(", ")}
          </li>
        })}
      </ul>
    </details>}
  </div>
}
