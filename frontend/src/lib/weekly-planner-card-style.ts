export function isTaskNewForWeek(createdAt?: string | null, weekStart?: string | null) {
  return Boolean(createdAt && weekStart && Date.parse(createdAt) >= Date.parse(`${weekStart}T00:00:00`))
}

export function weeklyPlannerStatusClasses(status?: string | null) {
  switch ((status || "TODO").toUpperCase()) {
    case "PAUSED": return "border-[#64748B] bg-[#CBD5E1] text-[#1E293B]"
    case "IN_PROGRESS": return "border-[#000000] bg-[#FFFF00] text-[#000000]"
    case "WAITING_CONFIRMATION": return "border-[#0F766E] bg-[#CCFBF1] text-[#134E4A]"
    case "WAITING_CLIENT": return "border-[#B8860B] bg-[#E2C15B] text-[#4F3A00]"
    case "DONE": return "border-[#000000] bg-[#C4FDC4] text-[#000000]"
    case "TODO": return "border-[#000000] bg-[#FFC4ED] text-[#000000]"
    default: return "border-[#000000] bg-[#f1f5f9] text-[#000000]"
  }
}
