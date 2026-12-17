"use client"

import * as React from "react"
import { loadDailyReportWithCache } from "@/lib/daily-report-cache"
import { writePersistentPageCache } from "@/lib/persistent-page-cache"
import type { DailyReportResponse } from "@/lib/types"

type DailyReportLoaderOptions = {
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>
  scope: string
  enabled: boolean
  day: string
  departmentId?: string
  userId?: string
  apply: (report: DailyReportResponse | null) => void
}

export function useDailyReportLoader({
  apiFetch, scope, enabled, day, departmentId, userId, apply,
}: DailyReportLoaderOptions) {
  const [loadedScope, setLoadedScope] = React.useState<string | null>(null)
  const activeRequest = React.useRef<AbortController | null>(null)
  const cacheKey = `daily-report|${scope}`
  const url = enabled && departmentId && userId
    ? `/reports/daily?${new URLSearchParams({ day, department_id: departmentId, user_id: userId })}`
    : null
  const currentReport = React.useRef<{ cacheKey: string; url: string | null } | null>(null)
  React.useLayoutEffect(() => {
    currentReport.current = { cacheKey, url }
    return () => {
      currentReport.current = null
      activeRequest.current?.abort()
    }
  }, [cacheKey, url])

  const startRequest = React.useCallback(() => {
    activeRequest.current?.abort()
    const controller = new AbortController()
    activeRequest.current = controller
    return controller.signal
  }, [])

  React.useEffect(() => {
    if (!url) {
      apply(null)
      return
    }
    const signal = startRequest()
    void loadDailyReportWithCache(cacheKey, async () => {
      const response = await apiFetch(url, { signal })
      return response.ok ? await response.json() as DailyReportResponse : null
    }, report => {
      apply(report)
      setLoadedScope(cacheKey)
    }, () => !signal.aborted)
    return () => activeRequest.current?.abort()
  }, [apiFetch, apply, cacheKey, startRequest, url])

  const refresh = React.useCallback(async () => {
    const current = currentReport.current
    if (!url || current?.cacheKey !== cacheKey || current.url !== url) return
    const signal = startRequest()
    try {
      const response = await apiFetch(url, { cache: "no-store", signal })
      if (!response.ok) return
      const report = await response.json() as DailyReportResponse
      if (signal.aborted) return
      apply(report)
      void writePersistentPageCache(cacheKey, report)
    } catch {
      // Keep the last visible report if the refresh fails.
    } finally {
      if (!signal.aborted) setLoadedScope(cacheKey)
    }
  }, [apiFetch, apply, cacheKey, startRequest, url])

  return { loading: Boolean(url && loadedScope !== cacheKey), refresh }
}
