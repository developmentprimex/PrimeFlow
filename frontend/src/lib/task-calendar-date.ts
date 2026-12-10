const taskDateFormatter = new Intl.DateTimeFormat("en-CA", {
  timeZone: "Europe/Budapest",
  year: "numeric",
  month: "2-digit",
  day: "2-digit",
})

const taskHourFormatter = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Budapest",
  hour: "2-digit",
  hourCycle: "h23",
})

export type TaskDatePeriod = "AM" | "PM"

export function taskDatePeriod(value: string): TaskDatePeriod {
  return Number(taskHourFormatter.format(new Date(value))) < 12 ? "AM" : "PM"
}

export function taskPeriodDate(day: string, period: TaskDatePeriod, end = false): string {
  const hour = period === "AM" ? (end ? 11 : 8) : (end ? 17 : 13)
  const minute = end && period === "AM" ? 59 : 0
  const utc = new Date(`${day}T00:00:00Z`)
  utc.setUTCHours(hour, minute)
  // All supported hours are after the local daylight-saving transition.
  const offset = Number(taskHourFormatter.format(utc)) - hour
  utc.setUTCHours(hour - offset)
  return utc.toISOString()
}

export function taskDateKey(value?: string | null): string | null {
  if (!value) return null
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return value
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return null
  const parts = taskDateFormatter.formatToParts(date)
  const part = (type: string) => parts.find((item) => item.type === type)?.value
  return `${part("year")}-${part("month")}-${part("day")}`
}
