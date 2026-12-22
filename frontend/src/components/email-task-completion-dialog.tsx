"use client"

import { useState } from "react"
import { useTaskExplanationQueue } from "@/components/task-postponement-dialog"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"

type CompletionDetails = { message: string; draft?: string }

function CompletionForm({ details, finish }: {
  details: CompletionDetails
  finish: (comment: string | null) => void
}) {
  const [comment, setComment] = useState(details.draft ?? "")

  return (
    <Dialog open onOpenChange={open => { if (!open) finish(null) }}>
      <DialogContent onInteractOutside={event => event.preventDefault()}>
        <DialogHeader>
          <DialogTitle>Mbyll detyrën e email-it</DialogTitle>
          <DialogDescription>{details.message}</DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={event => {
          event.preventDefault()
          if (comment.trim()) finish(comment.trim())
        }}>
          <div className="space-y-2">
            <Label htmlFor="email-completion-comment">Komenti i mbylljes</Label>
            <Textarea
              id="email-completion-comment"
              value={comment}
              maxLength={2000}
              required
              onChange={event => setComment(event.target.value)}
            />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={() => finish(null)}>Anulo</Button>
            <Button type="submit" disabled={!comment.trim()}>Mbyll detyrën</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

export function useEmailTaskCompletion(sessionId: string | null) {
  const { requestExplanation, active } = useTaskExplanationQueue<CompletionDetails, string>(sessionId)
  return {
    requestEmailCompletion: requestExplanation,
    emailCompletionDialog: active
      ? <CompletionForm key={active.id} details={active.details} finish={active.finish} />
      : null,
  }
}

export async function withEmailTaskCompletion(
  path: string,
  init: RequestInit,
  send: (request: RequestInit) => Promise<Response>,
  explain: (details: CompletionDetails, signal?: AbortSignal | null) => Promise<string | null>,
) {
  let response = await send(init)
  if (!/^\/(?:tasks(?:\/[^/?]+)?|(?:ga-notes|plan-notes)\/[^/?]+\/(?:task-bundle|mark-waiting-done)|ga-assistant\/items\/done)(?:\?|$)/.test(path)) {
    return response
  }
  if (response.status !== 409) return response

  const commentField = path.startsWith("/ga-assistant/") ? "comment" : "email_completion_comment"
  let body: Record<string, string> | undefined
  while (response.status === 409 && !init.signal?.aborted) {
    const error = await response.clone().json().catch(() => null)
    if (error?.detail?.code !== "EMAIL_TASK_COMPLETION_COMMENT_REQUIRED") break
    body ??= typeof init.body === "string" ? JSON.parse(init.body) : {}
    if (!body) break
    const comment = await explain({ message: error.detail.message, draft: body[commentField] }, init.signal)
    if (!comment || init.signal?.aborted) {
      return Response.json({ detail: "Mbyllja e detyrës u anulua." }, { status: 409 })
    }
    body[commentField] = comment
    const headers = new Headers(init.headers)
    headers.set("Content-Type", "application/json")
    response = await send({ ...init, headers, body: JSON.stringify(body) })
  }
  return response
}
