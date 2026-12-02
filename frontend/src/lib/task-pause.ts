export type TaskPausePeriod = { from: string; until: string; reason?: string; comment?: string }

const pauseDayFormatter = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Tirane",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
})

export function currentTaskPauseDay(): string {
  return pauseDayFormatter.format(new Date())
}

export function taskPauseOnDay(task: { pause_periods?: TaskPausePeriod[] }, day: string): TaskPausePeriod | undefined {
  return task.pause_periods?.find((period) => period.from <= day && day <= period.until)
}

export function isTaskPausedOnDay(task: { pause_periods?: TaskPausePeriod[] }, day: string): boolean {
  return Boolean(taskPauseOnDay(task, day))
}

type DailyReportTaskOrder = {
  status?: string | null
  statusKey?: string | null
  pause_periods?: TaskPausePeriod[]
  is_paused?: boolean
}

export function dailyReportTaskOrderRank(task: DailyReportTaskOrder, day: string): number {
  const status = task.status?.trim().toUpperCase()
  if (task.statusKey === "DONE" || status === "DONE") return 2
  if (task.statusKey === "PAUSED" || status === "PAUSED" || task.is_paused || isTaskPausedOnDay(task, day)) return 1
  return 0
}

export function orderDailyReportTasks<T extends DailyReportTaskOrder>(rows: readonly T[], day: string): T[] {
  return [...rows].sort((a, b) => dailyReportTaskOrderRank(a, day) - dailyReportTaskOrderRank(b, day))
}

export function taskPauseLabelOnDay(task: { pause_periods?: TaskPausePeriod[] }, day: string): string | undefined {
  const period = taskPauseOnDay(task, day)
  if (!period) return undefined
  const details = [period.reason && `Arsyeja: ${period.reason}`, period.comment && `Komenti: ${period.comment}`]
    .filter(Boolean).join(" · ")
  return details ? `[Pauzë] ${details}` : "[Pauzë]"
}
