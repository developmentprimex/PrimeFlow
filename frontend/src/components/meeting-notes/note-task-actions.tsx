"use client"

import * as React from "react"
import Link from "next/link"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { readError, type LookupUser, type MeetingNote } from "@/lib/meeting-notes"

type Point = { id: string; status: "pending" | "skipped" | "task"; task_id: string | null }
type Review = { points: Point[]; can_edit: boolean }
type Decision = { action: "point_skip" | "point_reset" } |
  { action: "point_task"; title: string; assigned_to: string | null; due_date: string | null }

export function useMeetingNoteTasks(meetingId: string, day: string | null, revision: string, onChanged: () => void) {
  const { apiFetch } = useAuth()
  const path = day ? `/meeting-notes/meetings/${meetingId}/bz-review?session=${day}` : ""
  const [state, setState] = React.useState<{ path: string; review: Review }>()
  const [pending, setPending] = React.useState(false)
  const review = state?.path === path ? state.review : undefined

  React.useEffect(() => {
    if (!path || pending) return
    const controller = new AbortController()
    const load = async () => {
      try {
        const response = await apiFetch(path, { cache: "no-store", signal: controller.signal })
        if (!response.ok) return
        const review = await response.json() as Review
        if (!controller.signal.aborted) setState({ path, review })
      } catch {
        // The regular meeting notes remain available when BZ ME cannot be loaded.
      }
    }
    void load()
    window.addEventListener("focus", load)
    return () => { controller.abort(); window.removeEventListener("focus", load) }
  }, [apiFetch, path, pending, revision])

  async function save(note: MeetingNote, decision: Decision) {
    setPending(true)
    try {
      const response = await apiFetch(path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...decision, point_id: note.id }),
      })
      if (!response.ok) throw new Error(await readError(response, "Pika nuk u ruajt."))
      setState({ path, review: await response.json() as Review })
      onChanged()
      return true
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Pika nuk u ruajt.")
      return false
    } finally {
      setPending(false)
    }
  }

  return { points: new Map(review?.points.map((point) => [point.id, point])), canEdit: review?.can_edit, pending, save }
}

export function NoteTaskActions({ note, users, review }: {
  note: MeetingNote; users: Map<string, LookupUser>; review: ReturnType<typeof useMeetingNoteTasks>
}) {
  const point = review.points.get(note.id)
  const [draft, setDraft] = React.useState<{ title: string; assignee: string; due: string }>()
  if (!point) return null
  if (point.task_id) return <Link className="text-xs font-medium underline" href={`/tasks/${point.task_id}`}>Hap detyrën</Link>
  if (point.status === "skipped") return <div className="flex items-center gap-1">
    <span className="text-xs">Pa detyrë</span>
    {review.canEdit && <Button type="button" variant="ghost" size="sm" className="h-6 px-2 text-xs"
      disabled={review.pending} onClick={() => void review.save(note, { action: "point_reset" })}>Rihap</Button>}
  </div>
  if (!review.canEdit) return null
  if (!draft) return <div className="flex flex-wrap items-center gap-1">
    <Button type="button" variant="outline" size="sm" className="h-6 px-2 text-xs" disabled={review.pending}
      onClick={() => setDraft({ title: note.content.trim().split("\n")[0].slice(0, 500),
        assignee: note.assignee_user_id || "", due: note.due_date || "" })}>Krijo detyrë</Button>
    <Button type="button" variant="outline" size="sm" className="h-6 px-2 text-xs" disabled={review.pending}
      onClick={() => void review.save(note, { action: "point_skip" })}>Pa detyrë</Button>
  </div>

  return <form className="flex flex-wrap items-end gap-2 rounded border bg-background p-2" onSubmit={async (event) => {
    event.preventDefault()
    if (review.pending || draft.title.trim().length < 2) return
    if (await review.save(note, { action: "point_task", title: draft.title.trim(),
      assigned_to: draft.assignee || null, due_date: draft.due || null })) setDraft(undefined)
  }}>
    <label className="grid min-w-40 flex-1 gap-0.5 text-xs">Titulli
      <Input className="h-8" value={draft.title} minLength={2} maxLength={500} required disabled={review.pending}
        onChange={(event) => setDraft({ ...draft, title: event.target.value })} />
    </label>
    <label className="grid gap-0.5 text-xs">Përgjegjësi
      <select className="h-8 rounded border bg-background px-2" value={draft.assignee} disabled={review.pending}
        onChange={(event) => setDraft({ ...draft, assignee: event.target.value })}>
        <option value="">Pa përgjegjës</option>
        {Array.from(users.values(), (user) =>
          <option key={user.id} value={user.id}>{user.full_name || user.username || user.email}</option>)}
      </select>
    </label>
    <label className="grid gap-0.5 text-xs">Afati
      <Input className="h-8" type="date" value={draft.due} disabled={review.pending}
        onChange={(event) => setDraft({ ...draft, due: event.target.value })} />
    </label>
    <Button type="submit" size="sm" disabled={review.pending || draft.title.trim().length < 2}>Ruaj detyrën</Button>
    <Button type="button" variant="ghost" size="sm" disabled={review.pending} onClick={() => setDraft(undefined)}>Anulo</Button>
  </form>
}
