import { taskDateKey } from "./task-calendar-date"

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
