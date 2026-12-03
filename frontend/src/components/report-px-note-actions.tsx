"use client"

import dynamic from "next/dynamic"
import * as React from "react"
import { toast } from "sonner"

import { PxNoteActionButton, type PxNoteAction } from "@/components/px-note-action-button"
import { useAuth } from "@/lib/auth"
import type { GaNote } from "@/lib/types"

const PxNotesWorkspace = dynamic(() => import("@/components/px-notes-workspace"), { ssr: false })

export type ReportPxNoteAction = PxNoteAction
type Result = "Closed" | "Task created"

export function useResolvedReportNotes() {
  const [ids, setIds] = React.useState<ReadonlySet<string>>(() => new Set())
  const resolve = React.useCallback((id: string) => {
    setIds(current => new Set([...current, id]))
  }, [])
  return { ids, resolve }
}

export function useReportPxNoteActions(onChanged?: () => void) {
  const { apiFetch } = useAuth()
  const active = React.useRef(new Set<string>())
  const [pending, setPending] = React.useState<string | null>(null)
  const [results, setResults] = React.useState<Record<string, Result>>({})
  const [taskNote, setTaskNote] = React.useState<GaNote | null>(null)

  const finish = (id: string, result: Result) => {
    setResults(current => ({ ...current, [id]: result }))
    onChanged?.()
  }

  const run = async (id: string, action: ReportPxNoteAction) => {
    if (active.current.size || taskNote || results[id]) return
    active.current.add(id)
    setPending(id)
    try {
      const notePath = `/ga-notes/${encodeURIComponent(id)}`
      const response = await apiFetch(action === "close" ? `${notePath}?only_if_unconverted=true` : notePath, action === "close" ? {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status: "CLOSED" }),
      } : { cache: "no-store" })
      if (action === "close" && response.status === 409) {
        finish(id, "Task created")
        return
      }
      if (!response.ok) throw new Error()
      const note: GaNote = await response.json()
      if (note.status === "CLOSED") finish(id, "Closed")
      else if (note.is_converted_to_task) finish(id, "Task created")
      else setTaskNote(note)
    } catch {
      toast.error(action === "close" ? "Shënimi nuk u mbyll." : "Shënimi nuk u hap.")
    } finally {
      active.current.delete(id)
      setPending(null)
    }
  }

  const dialog = taskNote && <PxNotesWorkspace key={taskNote.id} reportTaskNote={taskNote}
    onReportTaskClose={() => setTaskNote(null)}
    onReportTaskUnavailable={() => { setTaskNote(null); finish(taskNote.id, "Closed") }}
    onReportTaskCreated={() => { setTaskNote(null); finish(taskNote.id, "Task created") }} />

  return { run, dialog, pending, results }
}

export function ReportPxNoteActions({ noteId, createOnly = false, onChanged }: {
  noteId: string
  createOnly?: boolean
  onChanged?: () => void
}) {
  const { run, dialog, pending, results } = useReportPxNoteActions(onChanged)
  const result = results[noteId]
  return <div className="flex shrink-0 flex-wrap items-center gap-2 print:hidden">
    {result ? <span role="status" className="text-xs font-medium">{result}</span> : <>
      {!createOnly && <PxNoteActionButton action="close" disabled={Boolean(pending)} onClick={() => void run(noteId, "close")} />}
      <PxNoteActionButton action="create" disabled={Boolean(pending)} onClick={() => void run(noteId, "create")} />
    </>}
    {dialog}
  </div>
}
