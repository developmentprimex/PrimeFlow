"use client"

import PxNotesWorkspace from "@/components/px-notes-workspace"
import { EmailNoteDisclosure, NoteEmailPreview, splitManualEmailNote } from "@/components/note-email-preview"
import { useAuth } from "@/lib/auth"
import { renderMarkedNoteContent } from "@/lib/note-markup"
import { CLAUDE_SOURCE_LABEL } from "@/lib/task-source"
import type { GaNote } from "@/lib/types"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { useEffect, useState } from "react"
import { toast } from "sonner"

export default function GaKaNotesPage() {
  const noteId = useSearchParams().get("noteId")
  const router = useRouter()
  const { apiFetch, user } = useAuth()
  const [note, setNote] = useState<GaNote | null>(null)

  useEffect(() => {
    if (!noteId || !user?.id) return
    const controller = new AbortController()
    void apiFetch(`/ga-notes/${encodeURIComponent(noteId)}`, { signal: controller.signal })
      .then(async response => {
        if (!response.ok) throw new Error()
        const original: GaNote = await response.json()
        if (!controller.signal.aborted) setNote(original)
      })
      .catch(() => {
        if (controller.signal.aborted) return
        toast.error("Shënimi nuk u gjet te PX Notes.")
        router.replace("/ga-ka-notes")
      })
    return () => controller.abort()
  }, [apiFetch, noteId, router, user?.id])

  if (!noteId) return <PxNotesWorkspace />
  if (note?.id !== noteId) return <p role="status">Duke ngarkuar shënimin…</p>
  const manualEmail = splitManualEmailNote(note.content)
  if (note.status === "CLOSED") return <article className="space-y-3 rounded-lg border p-5">
    <Link className="text-sm font-medium underline" href="/ga-ka-notes">PX Notes</Link>
    <p className="text-sm font-medium">Closed</p>
    {note.from_claude && <p className="text-xs text-muted-foreground">{CLAUDE_SOURCE_LABEL}</p>}
    <div className="whitespace-pre-wrap break-words">
      {note.email_preview ? <NoteEmailPreview email={note.email_preview} /> : manualEmail
        ? <EmailNoteDisclosure title={manualEmail.title} kind={manualEmail.kind} sourceUrl={manualEmail.sourceUrl}>{renderMarkedNoteContent(manualEmail.body)}</EmailNoteDisclosure>
        : renderMarkedNoteContent(note.content)}
    </div>
  </article>
  return <PxNotesWorkspace key={note.id} editorNote={note} onEditorClose={() => router.replace("/ga-ka-notes")} />
}
