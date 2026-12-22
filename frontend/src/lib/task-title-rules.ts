const EMAIL_TASK_TITLE_RE = /\bEM\b/i
const EIGHT_AM_TITLE_RE = /\b0?8:00\b/

function taskTitleHeading(title?: string | null) {
  return title?.split(/\r\n?|\n/).find((line) => line.trim())?.trim() ?? ""
}

export function hasEmailTaskHeading(title?: string | null) {
  return EMAIL_TASK_TITLE_RE.test(taskTitleHeading(title))
}

export function titleHasEightAmIndicator(title?: string | null, isSystemTask = false) {
  const heading = taskTitleHeading(title)
  return EIGHT_AM_TITLE_RE.test(heading) || (!isSystemTask && EMAIL_TASK_TITLE_RE.test(heading))
}

export function taskRowHasEightAmIndicator(row: { title: string; typeLabel: string }) {
  return titleHasEightAmIndicator(row.title, row.typeLabel === "SYS" || row.typeLabel === "SYSTEM")
}

export function normalizeEmailTaskTitle(title: string, isSystemTask = false) {
  const normalized = title.trim()
  const heading = taskTitleHeading(normalized)
  if (isSystemTask || !EMAIL_TASK_TITLE_RE.test(heading) || EIGHT_AM_TITLE_RE.test(heading)) return normalized
  return `08:00 ${normalized}`
}
