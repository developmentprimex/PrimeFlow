import { useEffect, useState } from "react"

type ProductMetrics = {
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

export function useWeeklyPlannerProductLabels(apiFetch: ApiFetch, week: string, enabled: boolean, revision = 0) {
  const [result, setResult] = useState<{ week: string; labels: Map<string, string> } | null>(null)
  useEffect(() => {
    if (!enabled) return
    let active = true
    const query = new URLSearchParams({ week_start: week, preview_short: "true" })
    const load = async () => {
      const labels = new Map<string, string>()
      try {
        const response = await apiFetch(`/planners/weekly-table?${query}`)
        if (!response.ok) return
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
      } finally {
        if (active) setResult({ week, labels })
      }
    }
    void load().catch(() => undefined)
    return () => { active = false }
  }, [apiFetch, enabled, revision, week])
  return enabled && result?.week === week ? result.labels : emptyLabels
}

export function taskProductLabel(labels: ReadonlyMap<string, string>, taskId: string | undefined, day?: string, userId?: string | null) {
  if (!taskId || !day) return undefined
  const key = `${taskId}:${day}`
  return (userId ? labels.get(`${key}:${userId}`) : undefined) ?? labels.get(key)
}
