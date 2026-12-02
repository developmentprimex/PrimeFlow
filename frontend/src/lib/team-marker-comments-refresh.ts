"use client"

import { useCallback, useEffect, useRef } from "react"

export const MARKER_COMMENT_READ_EVENT = "primeflow:marker-comment-read"
type Refresh = (signal: AbortSignal) => Promise<void>

export function startTeamMarkerCommentsRefresh(refresh: Refresh, intervalMs: number) {
  const controller = new AbortController()
  let running = false
  let queued = false

  async function run(queueIfBusy: boolean) {
    if (controller.signal.aborted || document.visibilityState !== "visible") return
    if (running) {
      if (queueIfBusy) queued = true
      return
    }
    running = true
    try {
      await refresh(controller.signal)
    } finally {
      running = false
      if (queued) {
        queued = false
        refreshNow()
      }
    }
  }

  const check = () => { void run(false) }
  const refreshNow = () => { void run(true) }
  const changeEvents = ["primeflow:task-marker-updated", MARKER_COMMENT_READ_EVENT, "primex:notification"]
  for (const event of changeEvents) window.addEventListener(event, refreshNow)
  window.addEventListener("focus", check)
  document.addEventListener("visibilitychange", check)
  const timer = window.setInterval(check, intervalMs)
  check()

  return {
    refreshNow,
    stop() {
      controller.abort()
      window.clearInterval(timer)
      window.removeEventListener("focus", check)
      document.removeEventListener("visibilitychange", check)
      for (const event of changeEvents) window.removeEventListener(event, refreshNow)
    },
  }
}

export function useTeamMarkerCommentsRefresh(refresh: Refresh, intervalMs: number) {
  const subscription = useRef<ReturnType<typeof startTeamMarkerCommentsRefresh> | null>(null)
  useEffect(() => {
    const active = startTeamMarkerCommentsRefresh(refresh, intervalMs)
    subscription.current = active
    return () => {
      active.stop()
      subscription.current = null
    }
  }, [refresh, intervalMs])
  return useCallback(() => subscription.current?.refreshNow(), [])
}
