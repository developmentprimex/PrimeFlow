export type TaskPausePeriod = { from: string; until: string; reason?: string; comment?: string }
export type TaskPauseRange = Pick<TaskPausePeriod, "from" | "until">
type TaskPauseState = { pause_periods?: TaskPausePeriod[]; pause_until?: string | null }
const DAY_MS = 86_400_000

const pauseDayFormatter = new Intl.DateTimeFormat("sv-SE", {
  timeZone: "Europe/Tirane",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
})

export function currentTaskPauseDay(): string {
  return pauseDayFormatter.format(new Date())
}

export function shiftTaskPauseDay(day: string, days: number): string {
  const shifted = new Date(Date.parse(day) + days * DAY_MS).toISOString()
  return shifted.startsWith("+") ? "9999-12-31" : shifted.slice(0, 10)
}

export function taskPausePayload(range: TaskPauseRange | null | undefined) {
  if (range === undefined) return {}
  if (range === null) return { pause_days: null }
  const today = currentTaskPauseDay()
  const from = range.from < today && today <= range.until ? today : range.from
  return {
    pause_from: from,
    pause_days: Math.round((Date.parse(range.until) - Date.parse(from)) / DAY_MS) + 1,
  }
}

export function editableTaskPause(task: TaskPauseState | null | undefined, day = currentTaskPauseDay()): TaskPauseRange | undefined {
  const periods = task?.pause_periods ?? []
  const index = periods.findIndex((period) => period.until >= day)
  if (index < 0) {
    return task?.pause_until && task.pause_until >= day ? { from: day, until: task.pause_until } : undefined
  }
  const { until } = periods[index]
  let { from } = periods[index]
  // Editing an active pause can split its past days into separate records.
  // Adjacent records still describe consecutive paused days in the editor.
  for (let previous = index - 1; previous >= 0; previous--) {
    if (shiftTaskPauseDay(periods[previous].until, 1) !== from) break
    from = periods[previous].from
  }
  return { from, until }
}

export function formatTaskPauseRange({ from, until }: TaskPauseRange): string {
  return `${from.split("-").reverse().join(".")} – ${until.split("-").reverse().join(".")}`
}

export function isPauseRangeOnDay(range: TaskPauseRange | null | undefined, day: string): range is TaskPauseRange {
  return Boolean(range && range.from <= day && day <= range.until)
}

export function taskPauseOnDay(task: { pause_periods?: TaskPausePeriod[] }, day: string): TaskPausePeriod | undefined {
  return task.pause_periods?.find((period) => isPauseRangeOnDay(period, day))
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
  const details = [formatTaskPauseRange(period), period.reason && `Arsyeja: ${period.reason}`, period.comment && `Komenti: ${period.comment}`]
    .filter(Boolean).join(" · ")
  return `[Pauzë] ${details}`
}
