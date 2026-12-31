"use client"

import * as React from "react"
import type { MarkerComment } from "@/components/marker-comments-context"
import { useAuth } from "@/lib/auth"
import { useTeamMarkerCommentsRefresh } from "@/lib/team-marker-comments-refresh"

type CommentProgress = Pick<MarkerComment, "task_id" | "comment" | "recipient_count" | "all_read" | "discussed_at">

const ProgressContext = React.createContext<ReadonlyMap<string, CommentProgress> | null>(null)

export function TeamMarkerCommentProgress({ children }: { children: React.ReactNode }) {
  const { apiFetch } = useAuth()
  const [progress, setProgress] = React.useState<ReadonlyMap<string, CommentProgress>>(() => new Map())

  const load = React.useCallback(async (signal: AbortSignal) => {
    try {
      const response = await apiFetch("/marker-comments?scope=all&include_done=true", { cache: "no-store", signal })
      if (!response?.ok) return
      const { items } = await response.json() as { items: CommentProgress[] }
      if (!signal.aborted) setProgress(new Map(items.map((item) => [item.task_id, item])))
    } catch {
      // Keep the last confirmed progress until the next successful refresh.
    }
  }, [apiFetch])
  useTeamMarkerCommentsRefresh(load, 10_000)

  return <ProgressContext.Provider value={progress}>{children}</ProgressContext.Provider>
}

export function useTeamMarkerCommentStatus(taskId: string | null | undefined, comment: string) {
  const progress = React.useContext(ProgressContext)
  if (!progress || !taskId) return undefined

  const item = progress.get(taskId)
  if (!item?.recipient_count || item.discussed_at || item.comment.trim() !== comment.trim()) return "unknown"
  return item.all_read ? "read" : "unread"
}
