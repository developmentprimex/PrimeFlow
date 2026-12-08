"use client"

import { useEffect, useRef } from "react"

// Refresh server-owned symbols when returning from another view/browser.
// Poll only visible pages; never overlap requests or replace an open editor.
export function useVisibleRefresh(
  refresh: () => void | Promise<void>,
  enabled = true,
  intervalMs = 120000,
  refreshOnTaskChange = refresh,
) {
  const latest = useRef({ refresh, refreshOnTaskChange })
  useEffect(() => { latest.current = { refresh, refreshOnTaskChange } }, [refresh, refreshOnTaskChange])
  useEffect(() => {
    if (!enabled) return
    let running = false
    let disposed = false
    let pendingTaskChange = false
    // The page has just loaded its own data; switching tabs or windows should
    // not trigger another full reload more than once a minute.
    let lastRefresh = Date.now()
    const run = async () => {
      if (disposed || document.visibilityState !== "visible" || running || (!pendingTaskChange && Date.now() - lastRefresh < 60000)) return
      const taskChanged = pendingTaskChange
      pendingTaskChange = false
      running = true
      lastRefresh = Date.now()
      const callback = taskChanged ? latest.current.refreshOnTaskChange : latest.current.refresh
      try { await callback() } catch { /* Keep the last successful data on network errors. */ }
      finally {
        running = false
        if (pendingTaskChange) void run()
      }
    }
    window.addEventListener("focus", run)
    const taskChanged = () => { pendingTaskChange = true; void run() }
    window.addEventListener("primex:tasks-changed", taskChanged)
    document.addEventListener("visibilitychange", run)
    const timer = window.setInterval(run, intervalMs)
    let rolloverTimer: number
    const scheduleRollover = () => {
      const now = new Date()
      const rollover = new Date(now)
      rollover.setHours(16, 0, 0, 0)
      if (rollover.getTime() <= now.getTime()) rollover.setDate(rollover.getDate() + 1)
      rolloverTimer = window.setTimeout(async () => {
        await run()
        scheduleRollover()
      }, rollover.getTime() - now.getTime())
    }
    scheduleRollover()
    return () => {
      disposed = true
      window.removeEventListener("focus", run)
      window.removeEventListener("primex:tasks-changed", taskChanged)
      document.removeEventListener("visibilitychange", run)
      window.clearInterval(timer)
      window.clearTimeout(rolloverTimer)
    }
  }, [enabled, intervalMs])
}
