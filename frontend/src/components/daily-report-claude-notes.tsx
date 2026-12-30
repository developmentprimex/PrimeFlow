"use client"

import Link from "next/link"
import { useMemo } from "react"
import { BookOpen, Check } from "lucide-react"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Button } from "@/components/ui/button"
import { ClaudePointBadge } from "@/lib/note-markup"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { useUnreadClaudeNotes } from "@/lib/use-unread-claude-notes"

type Inbox = ReturnType<typeof useUnreadClaudeNotes>

export function useDailyReadColumn(enabled: boolean) {
  const inbox = useUnreadClaudeNotes(enabled, true)
  const byId = useMemo(() => {
    const index = new Map<string, Inbox["notes"][number]>()
    for (const note of inbox.notes) {
      index.set(note.id, note)
      if (note.task_id) index.set(note.task_id, note)
    }
    return index
  }, [inbox.notes])
  function entryFor(taskId?: string | null, noteId?: string | null) {
    return byId.get(taskId ?? "") ?? byId.get(noteId ?? "")
  }
  function pendingFor(taskId?: string | null, noteId?: string | null) {
    const entry = entryFor(taskId, noteId)
    return entry?.confirmed_at ? undefined : entry
  }
  return { enabled, byId, inbox, pendingFor, entryFor }
}

function pendingLabel(note: Inbox["notes"][number]) {
  const count = note.points.length + note.steps.length
  if (!count) return "E re"
  return count === 1 ? "1 e re" : `${count} të reja`
}

export function DailyReadCell({ column, taskId, noteId }: {
  column: ReturnType<typeof useDailyReadColumn>
  taskId?: string | null
  noteId?: string | null
}) {
  const note = column.byId.get(taskId ?? "") ?? column.byId.get(noteId ?? "")
  const cell = "border border-slate-200 px-1 py-2 text-center align-middle print:hidden"
  if (!note) return <td className={cell} />
  if (note.confirmed_at) {
    const label = "Lexuar dhe kuptuar · " + new Date(note.confirmed_at).toLocaleString("sq-AL")
    return <td className={cell} title={label}>
      <Check role="img" aria-label={label} className="mx-auto size-5 text-emerald-700" strokeWidth={3} />
    </td>
  }
  return (
    <td className={cell + " bg-orange-50"} onMouseDown={e => e.stopPropagation()} onClick={e => e.stopPropagation()}>
      <ClaudeReadControl inbox={column.inbox} note={note} />
    </td>
  )
}

export function ClaudeReadControl({ inbox, note }: { inbox: Inbox; note: Inbox["notes"][number] }) {
  return (
    <div className="space-y-1">
      <div className="text-center text-[10px] font-bold normal-case leading-tight text-orange-900">{pendingLabel(note)}</div>
      <div className="flex items-center justify-center gap-1">
        <Checkbox checked={false} className="border-orange-500 bg-white"
          aria-label={`E lexova dhe e kuptova · ${note.title}`} title="E lexova dhe e kuptova"
          disabled={inbox.marking.includes(note.id)}
          onCheckedChange={checked => { if (checked === true) void inbox.markRead(note.id) }} />
        <Dialog>
          <DialogTrigger asChild>
            <button type="button" className="rounded p-1 text-orange-800 hover:bg-orange-100"
              title="Lexo pikat nga Claude" aria-label={`Lexo pikat nga Claude · ${note.title}`}>
              <BookOpen className="size-4" />
            </button>
          </DialogTrigger>
          <DialogContent aria-describedby={undefined} className="max-h-[80vh] overflow-y-auto whitespace-normal">
            <DialogHeader><DialogTitle>{note.title}</DialogTitle></DialogHeader>
            <ClaudeConfirmationBody inbox={inbox} note={note} />
          </DialogContent>
        </Dialog>
      </div>
    </div>
  )
}

export function ClaudeConfirmationBody({ inbox, note, print = false }: {
  inbox: Inbox
  note: Inbox["notes"][number]
  print?: boolean
}) {
  return (
    <div className="space-y-2 text-left text-xs [overflow-wrap:anywhere]">
      {note.details.length > 0 && <p className="whitespace-pre-wrap">{note.details.join("\n")}</p>}
      {note.points.map(point => <p key={point} className="claude-pending py-1">{point}<ClaudePointBadge /></p>)}
      {note.steps.map(step => <p key={step} className="claude-pending py-1"><strong>Hapi</strong> · {step}<ClaudePointBadge /></p>)}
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
              {note.source && <ClaudeSourceBadge label={print ? "Nga Claude" : "Nga Claude · E re"} />}
              {!print && (note.points.length > 0 || note.steps.length > 0) && <strong className="text-orange-900">{pendingLabel(note)}</strong>}
              <Link className={`font-semibold underline underline-offset-2 ${note.source ? "claude-pending" : ""}`} href={note.task_id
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
