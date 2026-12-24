"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ClaudePointBadge } from "@/lib/note-markup"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { useUnreadClaudeNotes } from "@/lib/use-unread-claude-notes"

type Inbox = ReturnType<typeof useUnreadClaudeNotes>

export function ClaudeConfirmationBody({ inbox, note, print = false }: {
  inbox: Inbox
  note: Inbox["notes"][number]
  print?: boolean
}) {
  return (
    <div className="space-y-2 text-left text-xs [overflow-wrap:anywhere]">
      {note.details.length > 0 && <p className="whitespace-pre-wrap">{note.details.join("\n")}</p>}
      {note.points.map(point => <p key={point} className="border-l-2 border-orange-300 pl-2">{point}<ClaudePointBadge /></p>)}
      {note.steps.map(step => <p key={step}><strong>Hapi</strong> · {step}<ClaudePointBadge /></p>)}
      {!print && <Button type="button" size="sm" className="h-auto max-w-full whitespace-normal print:hidden"
        disabled={inbox.marking.includes(note.id)} onClick={() => void inbox.markRead(note.id)}>
        E lexova dhe e kuptova
      </Button>}
    </div>
  )
}

export function ClaudeInbox({ inbox, print = false }: { inbox: Inbox; print?: boolean }) {
  const { notes } = inbox
  if (!notes.length) return null
  return (
    <section className="mb-3 overflow-hidden rounded-lg border border-orange-300 bg-white text-slate-900">
      <h3 className="bg-orange-50 px-3 py-2 text-sm font-semibold text-orange-950">
        Nga Claude · Për konfirmim ({notes.length})
      </h3>
      <ul className="divide-y divide-orange-100">
        {notes.map(note => (
          <li key={note.id} tabIndex={-1} data-confirmation-id={note.id}
            className="space-y-2 p-3 text-xs [overflow-wrap:anywhere] focus:bg-orange-50 focus:outline-orange-500">
            <div className="flex flex-wrap items-center gap-2">
              {note.source && <ClaudeSourceBadge />}
              <Link className="font-semibold underline underline-offset-2" href={note.task_id
                ? `/tasks/${note.task_id}` : `/ga-ka-notes#ga-note-content-${note.id}`}>{note.title}</Link>
            </div>
            <ClaudeConfirmationBody inbox={inbox} note={note} print={print} />
          </li>
        ))}
      </ul>
    </section>
  )
}

export function DailyReportClaudeNotes({ print = false }: { print?: boolean }) {
  const inbox = useUnreadClaudeNotes()
  return <ClaudeInbox inbox={inbox} print={print} />
}
