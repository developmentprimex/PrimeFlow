export type DailyTaskKind = "PRJK" | "FT" | "SYS"

export function dailyTaskSubtypeOptions(kind: DailyTaskKind) {
  if (kind === "SYS") return []
  return [
    kind === "PRJK" ? "-" : "N",
    "BLL", "1H", "R1",
    kind === "PRJK" ? "P" : "P:",
  ].map((value) => ({ value, label: value }))
}

export function dailyTaskSubtypePatch(value: string) {
  return {
    is_bllok: value === "BLL",
    is_1h_report: value === "1H",
    is_r1: value === "R1",
    is_personal: value === "P" || value === "P:",
  }
}

export function dailyTaskPeriodOptions() {
  return [
    { value: "", label: "AM/PM" },
    { value: "AM", label: "AM" },
    { value: "PM", label: "PM" },
  ] as const
}

export function dailyTaskPeriodPatch(value: string) {
  return { finish_period: value || null }
}
