"use client"

import { useState } from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useTaskExplanationQueue } from "@/components/task-postponement-dialog"
import { formatTaskPauseRange, shiftTaskPauseDay } from "@/lib/task-pause"

type PauseDetails = { title?: string; duration?: string }
type PauseExplanation = { pause_comment: string }

function PauseForm({ details, finish }: { details: PauseDetails; finish: (value: PauseExplanation | null) => void }) {
  const [comment, setComment] = useState("")
  const ready = Boolean(comment.trim())
  return <Dialog open onOpenChange={open => { if (!open) finish(null) }}>
    <DialogContent onInteractOutside={event => event.preventDefault()}>
      <DialogHeader>
        <DialogTitle>Vendos detyrën në pauzë</DialogTitle>
        <DialogDescription>Plotëso komentin për pauzën{details.duration ? ` (${details.duration})` : ""}.</DialogDescription>
      </DialogHeader>
      {details.title && <p className="max-h-24 overflow-y-auto break-words text-sm font-medium">{details.title}</p>}
      <form className="space-y-4" onSubmit={event => {
        event.preventDefault()
        if (ready) finish({ pause_comment: comment.trim() })
      }}>
        <div className="space-y-2">
          <Label htmlFor="pause-comment">Komenti</Label>
          <Textarea id="pause-comment" required maxLength={500} value={comment} onChange={event => setComment(event.target.value)} />
        </div>
        <div className="flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => finish(null)}>Anulo</Button>
          <Button type="submit" disabled={!ready}>Ruaj pauzën</Button>
        </div>
      </form>
    </DialogContent>
  </Dialog>
}

export function useTaskPauseExplanation(sessionId: string | null) {
  const { requestExplanation, active } = useTaskExplanationQueue<PauseDetails, PauseExplanation>(sessionId)
  return { requestPauseExplanation: requestExplanation, pauseDialog: active
    ? <PauseForm key={active.id} details={active.details} finish={active.finish} /> : null }
}

type PausePayload = Partial<PauseExplanation> & { pause_days?: number | null; pause_from?: string; status?: string }

export async function withPauseExplanation(
  path: string, init: RequestInit, send: (init: RequestInit) => Promise<Response>,
  explain: (details: PauseDetails, signal?: AbortSignal | null) => Promise<PauseExplanation | null>,
) {
  if (typeof init.body !== "string" || !/^(POST|PATCH)$/i.test(init.method || "") ||
      !/^\/(?:tasks(?:\/[^/?]+)?|(?:ga-notes|plan-notes)\/[^/?]+\/task-bundle)(?:\?|$)/.test(path) ||
      !/"pause_days"|"PAUSED"/.test(init.body)) return send(init)
  const body = JSON.parse(init.body) as PausePayload & { title?: string; assignee_states?: PausePayload[] }
  const pending = [body, ...(body.assignee_states || [])].filter(target =>
    (Boolean(target.pause_days) || target.status === "PAUSED") &&
    !target.pause_comment?.trim())
  if (!pending.length) return send(init)
  // Copies are edited together by the same form. Reuse the explanation for that save.
  const durations = new Set(pending.map(target => {
    const days = target.pause_days ?? 1
    return target.pause_from
      ? formatTaskPauseRange({ from: target.pause_from, until: shiftTaskPauseDay(target.pause_from, days - 1) })
      : `${days} ditë`
  }))
  const answer = await explain({ title: body.title, duration: durations.size === 1 ? [...durations][0] : undefined }, init.signal)
  if (!answer || init.signal?.aborted) return Response.json({ detail: "Pauza u anulua." }, { status: 409 })
  for (const target of pending) Object.assign(target, answer)
  return send({ ...init, body: JSON.stringify(body) })
}
