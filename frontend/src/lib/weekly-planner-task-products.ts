import { useEffect, useState } from "react"
import { shiftDate } from "./weekly-planner-short-date"
import type { Task } from "./types"

export type ProductMetrics = {
  daily_products?: number | null
  total_products?: number | null
  completed_products?: number | null
  weekly_planned_products?: number | null
  day_total_products?: number | null
  day_done_products?: number | null
}

type Project = {
  project_title?: string | null
  project_type?: string | null
}

type PlannerProject = Project & { tasks: (ProductMetrics & { task_id: string })[] }
type PlannerTable = {
  departments: {
    department_name: string
    days: {
      date: string
      users: { user_id: string; am_projects: PlannerProject[]; pm_projects: PlannerProject[] }[]
    }[]
  }[]
}

export function formatTaskProducts(task: ProductMetrics, project?: Project | null, departmentName?: string) {
  const department = (departmentName ?? "").trim().toLowerCase().replace(/\s+/g, "")
  const title = (project?.project_title ?? "").trim().toUpperCase()
  const type = (project?.project_type ?? "").trim().toUpperCase()
  const isMstOrTt = type === "MST" || title.includes("MST") || /^TT(?:[ -]|$)/.test(title)
  if (isMstOrTt && ["productcontent", "produktcontent", "projectcontentmanager"].includes(department)) {
    const { weekly_planned_products: weekly, day_total_products: total, day_done_products: done } = task
    if (weekly == null && total == null && done == null) return null
    const label = `${weekly ?? "-"}/${total ?? "-"}/${done ?? "-"} pcs`
    if (total == null || done == null || total <= 0 || done <= 0 || total === done) return label
    const delta = done - total
    return `${label} (${delta > 0 ? "+" : ""}${delta})`
  }

  const total = task.total_products ?? task.daily_products
  if (total == null) return null
  return task.completed_products == null ? `${total} pcs` : `${total}/${task.completed_products} pcs`
}

const emptyLabels = new Map<string, string>()
type ApiFetch = (path: string, options?: RequestInit) => Promise<Response>

// Older Short APIs omit quantities. Read the same week-scoped task list as Common View.
async function loadTaskCounts(apiFetch: ApiFetch, week: string, labels: Map<string, string>) {
  const query = new URLSearchParams({
    include_done: "true", include_all_departments: "true", window_from: week, window_to: shiftDate(week, 6),
  })
  const response = await apiFetch(`/tasks?${query}`)
  if (!response.ok) return
  const tasks = await response.json() as Task[]
  const totals = new Map<string, number>()
  for (const task of tasks) {
    const match = task.internal_notes?.match(/total_products\s*[:=]\s*(\d+)/i)
    const total = task.daily_products ?? (match ? Number(match[1]) : null)
    if (total != null && total > 0) totals.set(task.id, total)
  }
  for (const task of tasks) {
    const notes = task.internal_notes ?? ""
    const origin = notes.match(/origin_task_id\s*[:=]\s*([a-f0-9-]+)/i)?.[1]
    const total = totals.get(task.id) ?? (origin && task.phase === "CONTROL" ? totals.get(origin) : undefined)
    if (total == null) continue
    const done = notes.match(/completed_products\s*[:=]\s*(\d+)/i)
    const label = formatTaskProducts({ total_products: total, completed_products: done ? Number(done[1]) : null })
    if (label) labels.set(task.id, label)
  }
}

export function useWeeklyPlannerProductLabels(apiFetch: ApiFetch, week: string, enabled: boolean, revision = 0, legacyShort = false) {
  const [result, setResult] = useState<{ week: string; revision: number; legacyShort: boolean; labels: Map<string, string> } | null>(null)
  useEffect(() => {
    if (!enabled) return
    let active = true
    const query = new URLSearchParams({ week_start: week, include_short: "true" })
    const load = async () => {
      const labels = new Map<string, string>()
      const fallback = legacyShort ? loadTaskCounts(apiFetch, week, labels).catch(() => undefined) : null
      try {
        let response = await apiFetch(`/planners/weekly-table?${query}`)
        if (!response.ok && active) {
          // Native project rows still carry quantities if Short confirmations are unavailable.
          console.warn("Weekly Planner product lookup failed with Short", response.status)
          query.delete("include_short")
          response = await apiFetch(`/planners/weekly-table?${query}`)
        }
        if (!response.ok) throw new Error(`Weekly table HTTP ${response.status}`)
        const payload = await response.json() as PlannerTable
        for (const department of payload.departments) {
          for (const day of department.days) {
            for (const user of day.users) {
              for (const project of [...user.am_projects, ...user.pm_projects]) {
                for (const task of project.tasks) {
                  const label = formatTaskProducts(task, project, department.department_name)
                  if (!label) continue
                  labels.set(`${task.task_id}:${day.date}:${user.user_id}`, label)
                  if (!labels.has(`${task.task_id}:${day.date}`)) labels.set(`${task.task_id}:${day.date}`, label)
                }
              }
            }
          }
        }
      } catch (error) {
        if (active) console.warn("Could not load Weekly Planner product quantities", error)
      } finally {
        await fallback
        if (active) setResult({ week, revision, legacyShort, labels })
      }
    }
    void load()
    return () => { active = false }
  }, [apiFetch, enabled, revision, week, legacyShort])
  const isCurrent = result?.week === week && result.revision === revision && result.legacyShort === legacyShort
  return { labels: enabled && isCurrent ? result.labels : emptyLabels, ready: !enabled || isCurrent }
}

export function taskProductLabel(labels: ReadonlyMap<string, string>, taskId: string | undefined, day?: string, userId?: string | null) {
  if (!taskId || !day) return undefined
  const key = `${taskId}:${day}`
  return labels.get(userId ? `${key}:${userId}` : key) ?? labels.get(taskId)
}
