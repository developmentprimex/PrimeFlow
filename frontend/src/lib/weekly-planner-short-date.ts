import { taskDateKey } from "./task-calendar-date"

export const shortStartDatePlanningFrom = "2026-12-28"

export function startsByShortWeekEnd(startDate: string | null | undefined, week: string) {
  const start = taskDateKey(startDate)
  return week < shortStartDatePlanningFrom || !start || start < shiftDate(week, 5)
}

export function dateObject(day: string) {
  return new Date(`${day}T00:00:00Z`)
}

export function shiftDate(day: string, days: number) {
  const date = dateObject(day)
  date.setUTCDate(date.getUTCDate() + days)
  return date.toISOString().slice(0, 10)
}

export function monday(day: string) {
  return shiftDate(day, -((dateObject(day).getUTCDay() + 6) % 7))
}

export function defaultShortWeek(now = new Date()) {
  return shiftDate(monday(taskDateKey(now.toISOString())!), 7)
}
