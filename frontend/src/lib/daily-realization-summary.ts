import type { DailyRealizationLive, DailyRealizationMetrics } from "@/lib/types"
import { realizationPercent } from "@/lib/weekly-realization-percent"

export function combineDailyRealization(reports: DailyRealizationLive[]): DailyRealizationLive | null {
  if (!reports.length) return null
  if (reports.length === 1) return reports[0]
  const metrics = { ...reports[0].metrics }
  type DerivedKey = "raw_plan_realization" | "adjusted_plan_realization" | "deadline_compliance_percentage" | "daily_control_state" | "deadline_tasks" | "realization_items"
  type CountKey = Exclude<keyof DailyRealizationMetrics, DerivedKey>
  const derivedKeys: DerivedKey[] = ["raw_plan_realization", "adjusted_plan_realization", "deadline_compliance_percentage", "daily_control_state", "deadline_tasks", "realization_items"]
  for (const key of Object.keys(metrics) as (keyof DailyRealizationMetrics)[]) {
    if ((derivedKeys as string[]).includes(key)) continue
    metrics[key as CountKey] = reports.reduce((sum, report) => sum + (report.metrics[key as CountKey] ?? 0), 0)
  }
  metrics.deadline_tasks = reports.flatMap((report) => report.metrics.deadline_tasks ?? [])
  metrics.realization_items = reports.flatMap((report) => report.metrics.realization_items ?? [])
  const percent = (completed: number, total: number) => total ? Math.min(100, Math.round(completed * 1000 / total) / 10) : null
  metrics.raw_plan_realization = realizationPercent(metrics.realization_credit, metrics.realization_plan_weight, metrics.additional_count, metrics.realization_penalty_points, metrics.original_planned_count || metrics.additional_count)
  metrics.adjusted_plan_realization = realizationPercent(metrics.realization_credit, metrics.adjusted_realization_plan_weight, metrics.additional_count, metrics.adjusted_realization_penalty_points, metrics.adjusted_denominator || metrics.additional_count)
  metrics.deadline_compliance_percentage = percent(metrics.deadlines_completed_count, metrics.deadlines_today_count)
  metrics.daily_control_state = reports.some((report) => report.metrics.daily_control_state === "ACTION_REQUIRED") ? "ACTION_REQUIRED" : "CLEAN_DAY"
  return {
    ...reports[0], department_id: "ALL", baseline_id: null, baseline_captured_at: null,
    baseline_available: reports.every((report) => report.baseline_available),
    historical_estimate: reports.some((report) => report.historical_estimate),
    live: reports.some((report) => report.live),
    last_updated: reports.map((report) => report.last_updated).sort()[0],
    metrics, people: reports.flatMap((report) => report.people),
    special_leave: reports.flatMap((report) => report.special_leave ?? []),
  }
}
