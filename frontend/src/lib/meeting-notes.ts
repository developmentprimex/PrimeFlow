import type { Meeting } from "@/lib/types"

export type MeetingKind = "EXTERNAL" | "INTERNAL" | "TRAINING"
export type MeetingNoteTaskStatus = "TODO" | "IN_PROGRESS" | "WAITING_CLIENT" | "WAITING_CONFIRMATION" | "DONE"

export type MeetingNoteAttachment = { id: string; original_filename: string; content_type: string | null; size_bytes: number; created_at: string }

export type MeetingNotePage = { id: string; title: string; client_id: string | null; client_name: string | null }
export type NoteSessionContext = { page_id: string; meeting_id: string; occurrence_date: string }
export type MeetingNoteChange = {
  id: string
  meeting_id: string | null
  meeting_title: string
  occurrence_date: string
  changed_fields: string[]
  author_id: string | null
  created_at: string
}
export type MeetingNotePageDetail = MeetingNotePage & {
  meetings: { id: string; title: string; kind: MeetingKind }[]
  linked_sessions?: { meeting_id: string; title: string; date: string }[]
  notes: MeetingNote[]
  history: Record<string, MeetingNoteChange[]>
}

export type MeetingNote = {
  id: string
  meeting_id: string
  occurrence_date: string
  kind: "NOTE" | "QUESTION"
  reference: string | null
  content: string
  answer: string | null
  source: "MANUAL" | "RECORDING"
  recording_id: string | null
  recording_action_id: string | null
  recording_seconds: number | null
  recording_mime_type?: string | null
  recording_capture_source_type?: string | null
  assignee_user_id: string | null
  due_date: string | null
  ga_note_id: string | null
  is_closed: boolean
  created_by: string | null
  created_at: string
  updated_at: string
  attachments: MeetingNoteAttachment[]
  task_status: MeetingNoteTaskStatus | null
  manual_status: MeetingNoteTaskStatus
  task_ids: string[]
}

export type MeetingOverviewRow = {
  meeting: Meeting
  kind: MeetingKind
  note_page_id?: string | null
  note_page_manually_set?: boolean
  last_session: string | null
  next_session: string | null
  counts: { open_notes: number; TODO: number; IN_PROGRESS: number; WAITING: number; DONE: number }
  recording_day?: Pick<MeetingSession, "date" | "status">
  recordings?: {
    id: string; title: string; mime_type: string; status: string; capture_source_type?: string
    occurrence_date: string; recording_started_at: string
  }[]
}

export type MeetingSession = {
  date: string
  note_page_id?: string | null
  status: "planned" | "held" | "canceled" | string | null
  is_today: boolean
  recordings: { id: string; title: string; status: string; duration_seconds: number | null; mime_type: string; capture_source_type?: string }[]
}

export type MeetingDetail = {
  meeting: Meeting
  kind: MeetingKind
  project: { id: string; title: string | null } | null
  related_external_meeting: { id: string; title: string; calendar_categories?: string[] } | null
  can_edit_meeting: boolean
  can_control_tak_int: boolean
  can_review_bz?: boolean
  sessions: MeetingSession[]
  today: string
  note_pages?: MeetingNotePage[]
  note_page_id?: string | null
}

export type LookupUser = { id: string; full_name?: string | null; username?: string | null; email?: string | null }

export function meetingProtocolHref(meetingId: string, pageId?: string | null, date?: string | null) {
  if (pageId) {
    const params = new URLSearchParams({ meeting: meetingId })
    if (date) params.set("date", date)
    return `/meetings/pages/${pageId}?${params}`
  }
  return `/meetings/${meetingId}${date ? `?date=${date}` : ""}`
}

export type MeetingPageAssignment = {
  meeting_id: string
  expected_page_id: string | null
  assign_page_client?: boolean
}

export async function linkMeetingsToPage(
  apiFetch: (path: string, init?: RequestInit) => Promise<Response>,
  pageId: string,
  meetings: MeetingPageAssignment[],
  automatic = false,
) {
  const response = await apiFetch(`/meeting-notes/pages/${pageId}/meetings`, {
    method: "PATCH", headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ meetings, ...(automatic ? { automatic } : {}) }),
  })
  if (!response.ok) throw new Error(await readError(response, "Takimet nuk u lidhën."))
  const { meeting_ids } = await response.json() as { meeting_ids: string[] }
  return meeting_ids
}

export const KIND_LABEL: Record<MeetingKind, string> = { EXTERNAL: "EXT", INTERNAL: "INT", TRAINING: "TRAJNIM" }

/** Colours for manually maintained meeting-note statuses. */
export const STATUS_STYLE: Record<MeetingNoteTaskStatus, { label: string; cell: string }> = {
  TODO: { label: "TODO", cell: "bg-pink-200 text-slate-900" },
  IN_PROGRESS: { label: "IN PROGRESS", cell: "bg-yellow-200 text-slate-900" },
  WAITING_CLIENT: { label: "WFE", cell: "bg-[#E2C15B] text-[#4F3A00]" },
  WAITING_CONFIRMATION: { label: "WFC INT", cell: "bg-teal-100 text-teal-900" },
  DONE: { label: "DONE", cell: "bg-green-200 text-slate-900" },
}

export const MANUAL_NOTE_CELL = "bg-sky-200 text-slate-900"
export const RECORDING_NOTE_CELL = "bg-violet-100 text-slate-900"

/** Statuses maintained on the meeting note independently of linked tasks. */
export const PICKABLE_STATUSES: MeetingNoteTaskStatus[] = ["TODO", "IN_PROGRESS", "WAITING_CLIENT", "DONE"]

export function noteCellClass(note: MeetingNote): string {
  if (note.is_closed) return "bg-slate-300 text-slate-700"
  if (note.manual_status) return STATUS_STYLE[note.manual_status].cell
  return note.source === "RECORDING" ? RECORDING_NOTE_CELL : MANUAL_NOTE_CELL
}

export function isNoteDone(note: MeetingNote): boolean {
  return note.is_closed || note.manual_status === "DONE"
}

export type MeetingPointStatusFilter = "all" | "open" | "closed" | MeetingNoteTaskStatus

export function matchesMeetingPointStatus(note: MeetingNote, filter: MeetingPointStatusFilter): boolean {
  if (filter === "all") return true
  if (filter === "open") return !isNoteDone(note)
  if (filter === "closed") return isNoteDone(note)
  return note.manual_status === filter
}

export function userName(users: Map<string, LookupUser>, id: string | null | undefined): string {
  if (!id) return "—"
  const user = users.get(id)
  return user?.full_name || user?.username || user?.email || "—"
}

export function userInitials(users: Map<string, LookupUser>, id: string | null | undefined): string {
  const name = userName(users, id)
  if (name === "—") return "—"
  return name.split(/\s+/).filter(Boolean).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("")
}

export function dmy(value: string | null | undefined): string {
  if (!value) return "—"
  const [y, m, d] = value.slice(0, 10).split("-")
  return y && m && d ? `${d}.${m}.${y}` : value
}

/** Manual meeting-note deadline: DDMMYYYY or DD.MM.YYYY; undefined means invalid. */
export function parseMeetingNoteDueDate(value: string): string | null | undefined {
  const text = value.trim()
  if (!text) return null
  const match = /^(\d{2})(\d{2})(\d{4})$/.exec(text) || /^(\d{1,2})\.(\d{1,2})\.(\d{4})$/.exec(text)
  if (!match) return undefined
  const [, day, month, year] = match
  const d = Number(day), m = Number(month), y = Number(year)
  if (y < 1 || m < 1 || m > 12 || d < 1) return undefined
  const leap = y % 4 === 0 && (y % 100 !== 0 || y % 400 === 0)
  const days = [31, leap ? 29 : 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31]
  if (d > days[m - 1]) return undefined
  return `${year}-${month.padStart(2, "0")}-${day.padStart(2, "0")}`
}

export function shortDm(value: string): string {
  const [, m, d] = value.slice(0, 10).split("-")
  return `${d}.${m}`
}

export function clock(seconds: number | null | undefined): string {
  const n = Math.max(0, Math.floor(seconds || 0))
  return `${String(Math.floor(n / 3600)).padStart(2, "0")}:${String(Math.floor(n / 60) % 60).padStart(2, "0")}:${String(n % 60).padStart(2, "0")}`
}

export function isoDate(date: Date): string {
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`
}

export async function readError(response: Response, fallback: string): Promise<string> {
  try {
    const data = await response.json()
    if (typeof data?.detail === "string") return data.detail
  } catch {
    // keep fallback
  }
  return fallback
}

/** Column titles: EXT meetings show the client-facing English headers. */
export function noteColumns(kind: MeetingKind) {
  return kind === "EXTERNAL"
    ? { nr: "NO.", source: "SOURCE", note: "QUESTION / CASE", answer: "ANSWER", owner: "OWNER", due: "DEADLINE", status: "STATUS" }
    : { nr: "NR", source: "BURIMI", note: "SHËNIMI / PYETJA", answer: "PËRSHKRIMI / PËRGJIGJA", owner: "KUSH", due: "AFATI", status: "STATUSI" }
}
