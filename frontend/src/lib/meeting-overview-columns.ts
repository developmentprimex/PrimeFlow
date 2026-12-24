import type { MeetingOverviewRow } from "./meeting-notes"

export function isRecurringOverviewMeeting(row: MeetingOverviewRow): boolean {
  return ["weekly", "monthly", "yearly"].includes((row.meeting.recurrence_type || "").toLowerCase())
}

/** Match the local clock used throughout the calendar, preserving the occurrence date. */
export function occurrenceDateTime(row: MeetingOverviewRow) {
  if (!row.meeting.starts_at) return null
  const start = new Date(row.meeting.starts_at)
  if (!Number.isFinite(start.getTime())) return null
  const localDay = `${start.getFullYear()}-${String(start.getMonth() + 1).padStart(2, "0")}-${String(start.getDate()).padStart(2, "0")}`
  const day = isRecurringOverviewMeeting(row) ? row.next_session || row.last_session || localDay : localDay
  const time = start.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hour12: false })
  return { day, time }
}

export function meetingOverviewDateTime(row: MeetingOverviewRow, sessionDay?: string | null): string {
  const occurrence = occurrenceDateTime(row)
  if (!occurrence) return "—"
  const [year, month, date] = (sessionDay || occurrence.day).split("-")
  return `${date}.${month}.${year} · ${occurrence.time}`
}

const sectionOrder = { upcoming: 0, past: 1, undated: 2 }

export function sortMeetingOverviewRows(rows: MeetingOverviewRow[], today: string, order: "overview" | "chronological" = "overview") {
  return rows.map(row => {
    const occurrence = occurrenceDateTime(row)
    const section: keyof typeof sectionOrder = !occurrence ? "undated" : occurrence.day < today ? "past" : "upcoming"
    return { row, section, dateTime: occurrence ? `${occurrence.day}T${occurrence.time}` : "" }
  }).sort((a, b) => {
    const sectionDifference = order === "chronological"
      ? Number(a.section === "undated") - Number(b.section === "undated")
      : sectionOrder[a.section] - sectionOrder[b.section]
    if (sectionDifference) return sectionDifference
    const chronological = a.dateTime.localeCompare(b.dateTime)
    return (order === "overview" && a.section === "past" ? -chronological : chronological)
      || a.row.meeting.title.localeCompare(b.row.meeting.title, "sq")
  })
}
