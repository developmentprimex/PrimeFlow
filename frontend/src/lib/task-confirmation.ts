import type { Task, UserLookup } from "@/lib/types"

export const WAITING_CONFIRMATION_STATUS = "WAITING_CONFIRMATION"

const INLINE_TASK_STATUS_OPTIONS = [
  { value: "TODO", label: "TO DO" },
  { value: "IN_PROGRESS", label: "IN PROGRESS" },
  { value: "WAITING_CLIENT", label: "WFE" },
  { value: WAITING_CONFIRMATION_STATUS, label: "WFC INT" },
  { value: "PAUSE", label: "Pauzë" },
  { value: "DONE", label: "DONE" },
] as const

export function getInlineTaskStatusOptions(task: Task, currentStatus: string) {
  const supportsWfc = !task.system_template_origin_id && !task.system_task_slot_id && (
    task.ga_note_origin_id || task.plan_note_origin_id ||
    task.is_bllok || task.is_1h_report || task.is_r1 || task.is_personal
  )
  return INLINE_TASK_STATUS_OPTIONS.filter(({ value }) => {
    if (value === "PAUSE") return currentStatus !== "DONE" && task.status !== "DONE" && !task.question_origin_id
    return value !== WAITING_CONFIRMATION_STATUS || supportsWfc || currentStatus === value
  })
}

type ConfirmerUser = Pick<UserLookup, "id" | "role" | "full_name" | "username">

export function isGaConfirmer(user: Pick<UserLookup, "full_name" | "username">): boolean {
  const fullName = (user.full_name || "").trim().toLowerCase()
  const username = (user.username || "").trim().toLowerCase()
  return fullName === "gane arifaj" || ["gane.arifaj", "gane_arifaj", "gane"].includes(username)
}

export function isWaitingConfirmation(status?: string | null): boolean {
  return (status || "").toUpperCase() === WAITING_CONFIRMATION_STATUS
}

export function getConfirmerCandidates<T extends ConfirmerUser>(users: T[]): T[] {
  return users.filter((u) => u.role === "ADMIN" || u.role === "MANAGER" || isGaConfirmer(u))
}

export function validateWaitingConfirmation(
  status?: string | null,
  confirmationAssigneeId?: string | null
): string | null {
  if (!isWaitingConfirmation(status)) return null
  if ((confirmationAssigneeId || "").trim()) return null
  return "Please select a manager, admin, or GA confirmer for WFC INT."
}

export function confirmerLabel(user?: { full_name?: string | null; username?: string | null } | null): string {
  if (!user) return "-"
  return user.full_name || user.username || "-"
}
