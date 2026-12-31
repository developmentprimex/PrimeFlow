"use client"

import * as React from "react"
import { cn } from "@/lib/utils"
import { useMarkerComments, useMyViewMarkerScope } from "@/components/marker-comments-context"
import { useTeamMarkerCommentStatus } from "@/components/team-marker-comment-progress"

const MARKER_UPDATED_EVENT = "primeflow:task-marker-updated"

export function TaskMarkerComment({ comment, taskId, className }: {
  comment?: string | null
  taskId?: string | null
  className?: string
}) {
  const comments = useMarkerComments()
  const showDiscussed = useMyViewMarkerScope()
  const [current, setCurrent] = React.useState(comment || "")
  const inboxItem = taskId ? comments?.byTask.get(taskId) : undefined

  React.useEffect(() => setCurrent(comment || ""), [comment])
  React.useEffect(() => { if (inboxItem && !inboxItem.discussed_at) setCurrent(inboxItem.comment) }, [inboxItem])
  React.useEffect(() => {
    if (!taskId) return
    const sync = (event: Event) => {
      const detail = (event as CustomEvent<{ taskId: string; markerComment?: string | null }>).detail
      if (detail?.taskId === taskId) setCurrent(detail.markerComment || "")
    }
    window.addEventListener(MARKER_UPDATED_EVENT, sync)
    return () => window.removeEventListener(MARKER_UPDATED_EVENT, sync)
  }, [taskId])

  const discussed = Boolean(inboxItem?.discussed_at)
  const text = (discussed && showDiscussed ? inboxItem?.comment || "" : current).trim()
  const teamStatus = useTeamMarkerCommentStatus(taskId, text)
  const isUnread = Boolean(inboxItem && !discussed && !inboxItem.read_at && inboxItem.comment.trim() === text && teamStatus !== "read")
  const readLabel = teamStatus === "read" ? "Lexuar nga të gjithë. " : teamStatus === "unread" ? "Në pritje të leximit. " : ""
  const color = teamStatus === "read"
    ? "border-emerald-200 bg-emerald-50 text-emerald-800"
    : teamStatus === "unknown" ? "border-slate-300 bg-slate-100 text-slate-800" : "border-blue-950 bg-[#0055FF] text-white"
  if (discussed && !showDiscussed && inboxItem?.comment.trim() === text) return null
  if (!text) return null
  return (
    <span data-marker-comment="" title={`${readLabel}${text}`} role={comments ? "button" : undefined} tabIndex={comments ? 0 : undefined}
      aria-label={`${readLabel}${isUnread ? "Koment i palexuar. " : ""}${text}`}
      onClick={(event) => { if (comments) { event.stopPropagation(); comments.openTask(taskId, text) } }}
      onKeyDown={(event) => { if (comments && (event.key === "Enter" || event.key === " ")) { event.preventDefault(); event.stopPropagation(); comments.openTask(taskId, text) } }}
      style={{ maxWidth: "min(100%, 150px)", printColorAdjust: "exact", WebkitPrintColorAdjust: "exact" }}
      className={cn("mb-0.5 block w-fit cursor-pointer overflow-hidden text-ellipsis whitespace-nowrap rounded border px-1.5 py-0.5 text-[11px] font-bold leading-snug focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700", color, isUnread && "ring-2 ring-blue-300 ring-offset-1", discussed && showDiscussed && "border-slate-300 bg-slate-100 text-slate-800 print:hidden", className)}>
      {discussed && showDiscussed && <strong className="mr-1">Diskutuar ·</strong>}
      {isUnread && <strong className={cn("mr-1 print:hidden", teamStatus === "unknown" ? "text-slate-800" : "text-yellow-200")}>E RE ·</strong>}<strong>COM:</strong> {text}
    </span>
  )
}
