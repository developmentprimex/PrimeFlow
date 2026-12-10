// 1H SHTYPI Today freezes at 16:00, and at 15:50 on Friday
// (backend/app/services/today_print_report_freeze.py).
function isFriday(dateIso: string | null | undefined) {
  if (!dateIso) return false
  const [year, month, day] = dateIso.slice(0, 10).split("-").map(Number)
  return new Date(Date.UTC(year, month - 1, day)).getUTCDay() === 5
}

export function shtypiFreezeTime(dateIso: string | null | undefined) {
  return isFriday(dateIso) ? "15:50" : "16:00"
}

export function shtypiLastLiveMinute(dateIso: string | null | undefined) {
  return isFriday(dateIso) ? "15:49" : "15:59"
}
