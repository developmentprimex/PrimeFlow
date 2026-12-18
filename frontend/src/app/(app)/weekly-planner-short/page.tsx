"use client"

import { EmailNoteTitle, emailNoteTitleKind, isEmailNoteText } from "@/components/note-email-preview"

import Link from "next/link"
import { useSearchParams } from "next/navigation"
import { ChevronRight, RefreshCw } from "lucide-react"
import { Suspense, useEffect, useId, useRef, useState, useSyncExternalStore } from "react"
import type { ReactNode } from "react"
import { toast } from "sonner"
import { specialLeaveLabels, type SpecialLeaveType } from "@/lib/special-leave"
import { InternalMeetingCreateDialog } from "@/components/internal-meeting-create-dialog"
import { PxJavCommentSelect } from "@/components/px-jav-comment-select"
import { PxJavPlanningEditor } from "@/components/px-jav-planning-editor"
import { PxJavWeekCheckboxes } from "@/components/px-jav-week-checkboxes"
import { TaskOneHMarkerEditor } from "@/components/task-one-h-marker-editor"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { useConfirm } from "@/components/providers/confirm-dialog-provider"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { ShortTaskPicker, WeeklyPlannerShortPlan, type ShortExternalMeeting, type ShortWeekConfirmation } from "@/components/weekly-planner-short-plan"
import { useAuth } from "@/lib/auth"
import { getPersonalTaskGroup } from "@/lib/common-personal-task"
import { internalMeetingDateOn } from "@/lib/internal-meeting-list"
import { getPlainMarkedText } from "@/lib/note-markup"
import { personInitials } from "@/lib/person-initials"
import { isPxJavCommentDeferred, pxJavReviewWeek } from "@/lib/px-jav-planning"
import { taskDateKey } from "@/lib/task-calendar-date"
import { dateObject, defaultShortWeek, monday, shiftDate, shortStartDatePlanningFrom, startsByShortWeekEnd } from "@/lib/weekly-planner-short-date"
import type { Meeting, MeetingOccurrenceStatus, PlanNote, Task, User, UserLookup } from "@/lib/types"
import { fetchUsersLookupCached } from "@/lib/users-cache"

type Point = { point: number; decision: "check" | "o" | "x" | null; owner: string | null; due_date: string | null; task_id: string | null; task_title: string | null }
type Comment = { id: string; point: number; author_name: string; body: string; created_at: string }
type Week = { questions: string[]; points: Point[]; comments: Comment[]; department_confirmations: Record<string, ShortWeekConfirmation> }
type RecordedDiscussion = {
  meeting_id: string
  started_at: string
  partial: boolean
  status: "processing" | "available" | "unavailable"
  items: { point: number; summary: string; segment_id: string }[]
}
type Finding = { id: string; label: string; href?: string; body?: string; note?: PlanNote; planning?: string; personalGroup?: "KA" | "GT" }
type NotePatch = Partial<PlanNote> & { review_week?: string | null; comment_review_date?: string }
type NoteActions = {
  pendingId: string | null
  users: UserLookup[]
  week: string
  planningWeek: string
  today: string
  run: (id: string, patch: NotePatch) => Promise<boolean>
  saved: (id: string, patch: Partial<PlanNote>) => void
}
type MeetingFinding = ShortExternalMeeting & {
  detail: string
  source: Meeting
}
type MeetingFindings = MeetingFinding[] | "error"
type FindingResult = Finding[] | { items: Finding[]; source: "PrimeFlow" } | "error"
type Findings = Partial<Record<number, FindingResult>>
type ApiFetch = ReturnType<typeof useAuth>["apiFetch"]
type CalendarEvent = {
  id: string
  subject: string | null
  categories: string[]
  starts_at: string | null
  ends_at: string | null
  is_all_day: boolean
  is_cancelled?: boolean
}
type CalendarHoliday = { id: string; category: string; title: string; entry_date: string | null; created_at: string; calendar_synced?: boolean }
type CalendarLeave = { entry_id: string; user_id: string; start_date: string; end_date: string; leave_type?: SpecialLeaveType | null }
type Project = { id: string; status: string; is_active: boolean }
type PlannedProject = { project_id: string; project_title: string; tasks: { status: string }[] }
type PlannerUserDay = { am_projects: PlannedProject[]; pm_projects: PlannedProject[] }
type PlannerTable = { departments: { days: { users: PlannerUserDay[] }[] }[] }
type CommonViewTasks = {
  items: {
    priority: { id: string; project: string; date: string; openAssignees?: string[] | null }[]
    personal: {
      task_id: string
      title: string
      date: string
      description?: string | null
      due_date?: string | null
      start_date?: string | null
      status?: string
      is_personal_task?: boolean
      confirmation_owner?: string | null
    }[]
  }
  guardrails: { truncated: { priority?: boolean; personal?: boolean } }
}

const dateFormat = new Intl.DateTimeFormat("sq-AL", { dateStyle: "medium", timeZone: "UTC" })
const weekNavButtonClass = "h-auto flex-col gap-0.5 px-2 py-1.5"
const weekNavDateClass = "text-xs font-normal tabular-nums text-muted-foreground"

function formatShortDate(date: string) {
  const [, month, day] = date.split("-")
  return `${day}.${month}`
}

function formatShortWeek(week: string) {
  return `${formatShortDate(week)}–${formatShortDate(shiftDate(week, 4))}`
}

const timestampFormat = new Intl.DateTimeFormat("sq-AL", { dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Budapest" })
const commentTimestampFormat = new Intl.DateTimeFormat("sq-AL", {
  day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Europe/Budapest",
})
const meetingStartFormat = new Intl.DateTimeFormat("en-GB", {
  hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZone: "Europe/Budapest",
})
const fieldClass = "w-full min-w-0 rounded-md border border-input bg-background px-2 py-1.5 text-sm focus-visible:outline focus-visible:outline-2 focus-visible:outline-ring"
const cellClass = "min-w-0 [overflow-wrap:anywhere] @min-[60rem]:table-cell @min-[60rem]:px-4 @min-[60rem]:py-3"
const mobileLabelClass = "mb-1.5 block text-xs font-semibold text-muted-foreground @min-[60rem]:hidden"
const automaticPoints = [1, 2, 8, 12, 18]

function subscribeToHashChange(onChange: () => void) {
  window.addEventListener("hashchange", onChange)
  return () => window.removeEventListener("hashchange", onChange)
}

function hasPlanHash() {
  return window.location.hash === "#confirmed-week-plan"
}

function noPlanHash() {
  return false
}
const calendarTopic = /(?:^|[^\p{L}\p{N}])(?:pv|fest(?:ë|a|at)?|pushim(?:e|et)?|(?:public )?holidays?|annual leave)(?=$|[^\p{L}\p{N}])/iu

async function request<T>(apiFetch: ApiFetch, path: string, init?: RequestInit): Promise<T> {
  const res = await apiFetch(path, init)
  if (!res.ok) {
    const error = await res.json().catch(() => null)
    throw new Error(typeof error?.detail === "string" ? error.detail : `HTTP ${res.status}`)
  }
  return res.json()
}

function calendarTimestamp(value: string | null): string | null {
  if (!value) return null
  return /(?:Z|[+-]\d{2}:\d{2})$/i.test(value) ? value : `${value}Z`
}

function shortCalendarDate(day: string) {
  return `${day.slice(8, 10)}.${day.slice(5, 7)}`
}

function calendarFinding(id: string, title: string, startDate: string, lastDate: string, week: string, end: string) {
  if (lastDate < week || startDate > end) return []
  const first = startDate < week ? week : startDate
  const last = lastDate > end ? end : lastDate
  const range = first === last ? shortCalendarDate(first) : `${shortCalendarDate(first)}–${shortCalendarDate(last)}`
  return [{ id, label: `${range} · ${title}`, day: first }]
}

function primeFlowHolidayFindings(entries: CalendarHoliday[], week: string, end: string) {
  return entries.flatMap((entry) => {
    const day = entry.entry_date ?? taskDateKey(entry.created_at)
    if (!day || !["PX Holiday", "External Holiday"].includes(entry.category)) return []
    const label = entry.category === "PX Holiday" ? "Festë PX" : "Festë Externe"
    return calendarFinding(entry.id, `${label} · ${entry.title}`, day, day, week, end)
  })
}

async function leaveFindings(apiFetch: ApiFetch, week: string): Promise<Finding[]> {
  const end = shiftDate(week, 13)
  // Allow for the UTC offset at both ends, then clip in the planning timezone.
  const params = new URLSearchParams({
    start: `${shiftDate(week, -1)}T00:00:00Z`,
    end: `${shiftDate(end, 2)}T00:00:00Z`,
  })
  const [events, entries] = await Promise.all([
    request<CalendarEvent[]>(apiFetch, `/microsoft/events?${params}`),
    request<CalendarHoliday[]>(apiFetch, `/common-entries?from=${week}&to=${end}`).catch(() => []),
  ])
  const findings = events.flatMap((event) => {
    if (event.is_cancelled) return []
    const subject = event.subject?.trim()
    const categories = event.categories.map((item) => item.trim().toLowerCase())
    const holiday = categories.includes("px holiday") ? "Festë PX"
      : categories.includes("de holiday") ? "Festë Externe" : null
    const category = event.categories.find((item) => calendarTopic.test(item))
    if (!holiday && !category && !calendarTopic.test(subject || "")) return []

    const starts = calendarTimestamp(event.starts_at)
    const finishes = calendarTimestamp(event.ends_at)
    const startDate = taskDateKey(starts)
    const endDate = taskDateKey(finishes)
    if (!startDate) return []
    let lastDate = startDate
    if (finishes && endDate && endDate > startDate) {
      lastDate = event.is_all_day ? shiftDate(endDate, -1) : taskDateKey(new Date(Date.parse(finishes) - 1).toISOString()) ?? startDate
    }
    const label = subject || category
    const title = holiday && label ? `${holiday} · ${label}` : holiday || label || "PV/FEST"
    return calendarFinding(event.id, title, startDate, lastDate, week, end)
  })
  return [...findings, ...primeFlowHolidayFindings(entries.filter((entry) => !entry.calendar_synced), week, end)]
    .sort((left, right) => left.day.localeCompare(right.day) || left.label.localeCompare(right.label))
}

async function primeFlowLeaveFindings(apiFetch: ApiFetch, week: string): Promise<Finding[]> {
  const end = shiftDate(week, 13)
  const [entries, leave, people] = await Promise.all([
    request<CalendarHoliday[]>(apiFetch, `/common-entries?from=${week}&to=${end}`),
    request<CalendarLeave[]>(apiFetch, `/common-entries/blocks?start=${week}&end=${end}`),
    fetchUsersLookupCached(apiFetch).catch(() => null),
  ])
  const names = new Map(((people ?? []) as Pick<User, "id" | "full_name">[]).map((person) => [person.id, person.full_name]))
  const pxHolidayIds = new Set(entries.filter((entry) => entry.category === "PX Holiday").map((entry) => entry.id))
  return [
    ...primeFlowHolidayFindings(entries, week, end),
    ...leave.filter((item) => !pxHolidayIds.has(item.entry_id))
      .flatMap((item) => calendarFinding(
        item.entry_id, `${item.leave_type ? specialLeaveLabels[item.leave_type] : "PV"} · ${names.get(item.user_id) || "Punonjës"}`,
        item.start_date, item.end_date, week, end,
      )),
  ].sort((left, right) => left.day.localeCompare(right.day) || left.label.localeCompare(right.label))
}

function findingPlainText(value?: string | null): string {
  return getPlainMarkedText(value)
    .replace(/<br\s*\/?>|<\/(?:div|p|li|h[1-6])\s*>/gi, "\n")
    .replace(/<[^>]*>/g, "")
    .replace(/(?:&nbsp;|\u00a0)/gi, " ")
    .replace(/\r\n?/g, "\n")
    .trim()
}

function findingText(value: string, fallback: string) {
  const plainText = findingPlainText(value)
  const firstBreak = plainText.indexOf("\n")
  return {
    label: (firstBreak === -1 ? plainText : plainText.slice(0, firstBreak)).trim() || fallback,
    body: firstBreak === -1 ? "" : plainText.slice(firstBreak + 1).trim(),
  }
}

async function noteFindings(apiFetch: ApiFetch, week: string, today: string): Promise<Finding[]> {
  const end = shiftDate(week, 20)
  const planningWeek = shiftDate(monday(today), 7)
  const notes = await request<PlanNote[]>(apiFetch, "/plan-notes?include_attachments=false")
  const candidates = notes.filter((note) => {
    if (note.status !== "OPEN" || note.is_converted_to_task) return false
    const reviewWeek = pxJavReviewWeek(note, planningWeek)
    if (reviewWeek === week || reviewWeek === shiftDate(week, 7)) return true
    if (reviewWeek && reviewWeek > week) return false
    return (!note.planned_for_date || note.planned_for_date <= end) &&
      !isPxJavCommentDeferred(note.comment, today, taskDateKey(note.updated_at) ?? today)
  })
  if (!candidates.length) return []

  const linkedTasks = await request<Pick<Task, "plan_note_origin_id">[]>(apiFetch, "/tasks/by-ga-notes/summary", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      ga_note_origin_ids: [],
      plan_note_origin_ids: candidates.map((note) => note.id),
      include_done: true,
      include_all_done: false,
    }),
  })
  const linkedNoteIds = new Set(linkedTasks.map((task) => task.plan_note_origin_id))
  return candidates.filter((note) => !linkedNoteIds.has(note.id)).map((note) => ({
    id: note.id,
    ...findingText(note.content, "Shënim PX JAV"),
    note,
    href: `/next-week-plan#ga-note-content-${note.id}`,
    planning: [
      note.planned_for_date && `Planned for ${dateFormat.format(dateObject(note.planned_for_date))}`,
    ].filter(Boolean).join(" · "),
  }))
}

function plannedProjects(table: PlannerTable) {
  return table.departments.flatMap((department) => department.days.flatMap((day) =>
    day.users.flatMap((user) => [...user.am_projects, ...user.pm_projects]),
  ))
}

async function commonViewFindings(apiFetch: ApiFetch, week: string): Promise<Findings> {
  const data = await request<CommonViewTasks>(apiFetch, `/common-view?week_start=${week}&include=tasks&include_all_departments=true&max_items_per_bucket=5000`)
  const friday = shiftDate(week, 4)
  const projects = new Map<string, Finding>()
  for (const entry of data.items.priority) {
    if (entry.date < week || entry.date > friday || entry.openAssignees === null) continue
    // Common View identifies each PRJK occurrence as priority:<project_id>:<date>.
    const [, id] = entry.id.split(":")
    if (id) projects.set(id, { id, label: entry.project, href: `/projects/${id}` })
  }
  const personal = new Map<string, Finding>()
  for (const entry of data.items.personal) {
    if (entry.date < week || entry.date > friday || ["WAITING_CLIENT", "WFE", "WAITINGCLIENT", "WAITING_FOR_CLIENT"].includes(entry.status ?? "")) continue
    if (!startsByShortWeekEnd(entry.start_date, week)) continue
    const group = entry.is_personal_task === false && entry.status === "WAITING_CONFIRMATION"
      ? entry.confirmation_owner
      : getPersonalTaskGroup(entry)
    if ((group !== "KA" && group !== "GENT") || personal.has(entry.task_id)) continue

    const { label, body } = findingText(entry.title, "Detyrë pa titull")
    const due = taskDateKey(entry.due_date)
    personal.set(entry.task_id, {
      id: entry.task_id,
      label,
      href: `/tasks/${entry.task_id}`,
      personalGroup: group === "KA" ? "KA" : "GT",
      body: [body, findingPlainText(entry.description)].filter(Boolean).join("\n\n"),
      planning: due ? `DL ${due}` : undefined,
    })
  }
  return {
    2: data.guardrails.truncated.priority ? "error" : [...projects.values()].sort((left, right) => left.label.localeCompare(right.label)),
    18: data.guardrails.truncated.personal ? "error" : [...personal.values()].sort(
      (left, right) => Number(left.personalGroup === "GT") - Number(right.personalGroup === "GT"),
    ),
  }
}

async function projectContinuationFindings(apiFetch: ApiFetch, week: string, role: User["role"], departmentId?: string | null): Promise<FindingResult> {
  const department = role === "STAFF" ? departmentId : undefined
  if (role === "STAFF" && !department) return "error"
  const [current, next, projects] = await Promise.all([
    request<PlannerTable>(apiFetch, `/planners/weekly-table?week_start=${week}`),
    request<PlannerTable>(apiFetch, `/planners/weekly-table?week_start=${shiftDate(week, 7)}`),
    request<Project[]>(apiFetch, department ? `/projects?department_id=${encodeURIComponent(department)}` : "/projects"),
  ])
  const currentProjects = plannedProjects(current)
  const nextIds = new Set(plannedProjects(next).map((project) => project.project_id))
  const activeProjectIds = new Set(projects.filter((project) => project.is_active && project.status !== "DONE").map((project) => project.id))
  const noContinuation = new Map<string, PlannedProject>()
  for (const project of currentProjects) {
    if (activeProjectIds.has(project.project_id) && !nextIds.has(project.project_id) && project.tasks.some((task) => task.status !== "DONE")) {
      noContinuation.set(project.project_id, project)
    }
  }
  return [...noContinuation.values()].map((project) => ({ id: project.project_id, label: project.project_title, href: `/projects/${project.project_id}` }))
}

async function externalMeetingFindings(apiFetch: ApiFetch, week: string, source: Promise<Meeting[]>): Promise<MeetingFinding[]> {
  const days = Array.from({ length: 7 }, (_, index) => shiftDate(week, index))
  const meetings = await source
  const results = await Promise.all(days.map(async (day) => {
    const dailyMeetings = meetings.filter((meeting) => meeting.recurrence_type && meeting.recurrence_type !== "none"
        ? Boolean(internalMeetingDateOn(meeting, day))
        : taskDateKey(meeting.starts_at || meeting.created_at) === day)
    if (!dailyMeetings.length) return []

    const statuses = await request<MeetingOccurrenceStatus[]>(apiFetch, `/meetings/occurrence-statuses?occurrence_date=${day}`)
    const occurrences = new Map(statuses.map((row) => [row.meeting_id, row]))
    return dailyMeetings.map((meeting) => {
      const start = Date.parse(calendarTimestamp(meeting.starts_at ?? null) ?? "")
      return {
        id: meeting.id,
        date: day,
        title: meeting.title.trim().replace(/^\.+$/, "") || "Takim pa titull",
        startTime: Number.isFinite(start) ? meetingStartFormat.format(start) : null,
        participantIds: meeting.participant_ids ?? [],
        source: meeting,
        detail: meeting.platform?.toLowerCase().includes("teams") && !meeting.meeting_url ? "Pa lidhje Teams" : "",
        occurrence: occurrences.get(meeting.id),
      }
    }).sort((a, b) => (a.startTime ?? "").localeCompare(b.startTime ?? "") || a.title.localeCompare(b.title, "sq"))
  }))
  return results.flat()
}

function ExpandableFinding({ item, noteActions }: { item: Finding; noteActions?: NoteActions }) {
  const [open, setOpen] = useState(false)
  const detailId = useId()
  const note = item.note
  const hasDetails = Boolean(note || item.body || item.planning)
  const expandedNote = note && open
  const titleClass = "min-w-0 [overflow-wrap:anywhere]"
  return (
    <li className={note
      ? `px-2 ${expandedNote ? "rounded-lg bg-primary/5 py-2.5 ring-1 ring-inset ring-primary/25" : "py-1.5"}`
      : "py-1.5"}>
      <div className="flex min-w-0 flex-wrap items-start gap-x-2 gap-y-1">
        <div className="flex min-w-0 flex-[1_1_12rem] items-start gap-1.5">
          {hasDetails ? (
            <button
              type="button"
              className="flex size-5 shrink-0 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground"
              aria-label={`${open ? "Mbyll" : "Shfaq"} detajet për ${item.label}`}
              aria-expanded={open}
              aria-controls={detailId}
              onClick={() => setOpen(!open)}
            >
              <ChevronRight aria-hidden="true" className={open ? "size-4 rotate-90" : "size-4"} />
            </button>
          ) : <span aria-hidden="true" className="size-5 shrink-0" />}
          {item.personalGroup && (
            <span className="shrink-0 rounded bg-muted px-1.5 text-xs font-semibold leading-5">{item.personalGroup}</span>
          )}
          {note ? (
            <button type="button" aria-expanded={open} aria-controls={detailId}
              onClick={() => setOpen(!open)}
              className={`${titleClass} text-left underline decoration-muted-foreground/50 underline-offset-2 hover:decoration-current ${expandedNote ? "font-semibold" : ""}`}>
              {isEmailNoteText(item.label) ? <EmailNoteTitle title={item.label} kind={emailNoteTitleKind(item.label)} /> : item.label}
            </button>
          ) : item.href ? (
            <Link href={item.href} className={`${titleClass} underline decoration-muted-foreground/50 underline-offset-2 hover:decoration-current`}>
              {item.label}
            </Link>
          ) : <span className={titleClass}>{item.label}</span>}
        </div>
        {note && noteActions && (
          <div className="ml-auto flex shrink-0 items-center gap-1" aria-busy={noteActions.pendingId === item.id}>
            <Button
              type="button"
              size="sm"
              variant={note.is_discussed ? "secondary" : "outline"}
              className="h-6 px-2 text-xs"
              title={note.is_discussed ? "Hiq shenjën Diskutuar" : "Shëno si diskutuar"}
              aria-pressed={Boolean(note.is_discussed)}
              disabled={noteActions.pendingId !== null}
              onClick={() => void noteActions.run(item.id, { is_discussed: !note.is_discussed })}
            >
              DISK{note.is_discussed && <span aria-hidden="true">✓</span>}
            </Button>
            <Button type="button" size="sm" variant="outline" className="h-6 px-2 text-xs" title="Mbyll shënimin"
              disabled={noteActions.pendingId !== null} onClick={() => void noteActions.run(item.id, { status: "CLOSED" })}>
              Close
            </Button>
          </div>
        )}
      </div>
      {hasDetails && (
        <div id={detailId} hidden={!open} className={note
          ? "ml-6.5 mt-1.5 space-y-1.5"
          : "ml-6.5 mt-1.5 space-y-1.5 rounded-md border bg-background px-2.5 py-2"}>
          {open && (
            <>
              {item.body && <p className="whitespace-pre-wrap [overflow-wrap:anywhere]">{item.body}</p>}
              {item.planning && <p className="text-xs text-muted-foreground">{item.planning}</p>}
              {note && noteActions && <PxJavFindingEditor note={note} actions={noteActions} />}
              {note && item.href && <Link href={item.href} className="text-xs underline underline-offset-2">Hap në PX JAV</Link>}
            </>
          )}
        </div>
      )}
    </li>
  )
}

function PxJavFindingEditor({ note, actions }: { note: PlanNote; actions: NoteActions }) {
  const busy = actions.pendingId !== null
  const [commentAttempt, setCommentAttempt] = useState(0)
  const referenceDay = taskDateKey(note.updated_at) ?? actions.today
  const comment = note.comment || ""
  return <div className="space-y-2">
    <div className="flex flex-wrap items-center gap-3">
      <TaskOneHMarkerEditor noteId={note.id} noteSource="plan-notes" marker={note.one_h_marker}
        markerByGa={note.one_h_marker_by_ga} markerComment={note.one_h_marker_comment}
        onSaved={(fields) => actions.saved(note.id, fields)} />
      <PxJavWeekCheckboxes note={note} week={actions.week} planningWeek={actions.planningWeek} disabled={busy}
        onChange={(week) => void actions.run(note.id, { review_week: week })} />
    </div>
    <PxJavPlanningEditor note={note} users={actions.users} disabled={busy}
      onSaved={(saved) => actions.saved(saved.id, { planning_brief: saved.planning_brief })} />
    <PxJavCommentSelect comment={comment} referenceDay={referenceDay} disabled={busy}
      onSave={(value, reviewDate) => actions.run(note.id, { comment: value, comment_review_date: reviewDate ?? undefined })} />
    <Textarea aria-label="Koment PX JAV" placeholder="Koment PX JAV" rows={2} className="min-h-12 text-xs"
      key={`${commentAttempt}:${comment}`} defaultValue={comment} disabled={busy} onBlur={(event) => {
        const value = event.currentTarget.value.trim()
        if (comment !== value) {
          void actions.run(note.id, { comment: value }).then((saved) => {
            if (saved) setCommentAttempt((attempt) => attempt + 1)
          })
        }
      }} />
    <div className="flex flex-wrap gap-2">
      <Link href={`/next-week-plan?shortFor=${note.id}&week=${actions.week}#ga-note-content-${note.id}`}
        className="text-xs underline underline-offset-2">Shto në Short</Link>
      <Link href={`/next-week-plan?taskFor=${note.id}#ga-note-content-${note.id}`}
        className="text-xs underline underline-offset-2">Krijo detyrë</Link>
    </div>
  </div>
}

function FindingList({ items, previewCount }: { items: Finding[]; previewCount: number }) {
  const preview = items.slice(0, previewCount)
  const remaining = items.slice(previewCount)
  const renderItem = (item: Finding) => (
    <li key={item.id} className="pl-0.5 marker:text-muted-foreground">
      {item.href ? <Link className="underline decoration-muted-foreground/50 underline-offset-2 hover:decoration-current" href={item.href}>{item.label}</Link> : item.label}
    </li>
  )

  return (
    <div className="space-y-2">
      <ul className="list-disc space-y-1 pl-4">{preview.map(renderItem)}</ul>
      {remaining.length > 0 && (
        <details className="group">
          <summary className="inline-flex cursor-pointer list-none items-center gap-1 rounded-md bg-muted px-2 py-1 text-xs font-medium text-foreground hover:bg-accent [&::-webkit-details-marker]:hidden">
            <ChevronRight aria-hidden="true" className="size-3.5 transition-transform group-open:rotate-90" />
            Edhe {remaining.length} gjetje
          </summary>
          <ul className="mt-2 list-disc space-y-1 pl-4">{remaining.map(renderItem)}</ul>
        </details>
      )}
    </div>
  )
}

function ProjectTasks({ project, apiFetch, week }: { project: Finding; apiFetch: ApiFetch; week: string }) {
  const [tasks, setTasks] = useState<Task[] | "error" | null>(null)
  const [retry, setRetry] = useState(0)
  useEffect(() => {
    const controller = new AbortController()
    void request<Task[]>(apiFetch, `/tasks?project_id=${encodeURIComponent(project.id)}&include_done=false`, {
      signal: controller.signal,
    }).then((result) => {
      if (!controller.signal.aborted) setTasks(result)
    }).catch(() => { if (!controller.signal.aborted) setTasks("error") })
    return () => controller.abort()
  }, [apiFetch, project.id, retry])

  const weekTasks = Array.isArray(tasks) ? tasks.filter((task) => startsByShortWeekEnd(task.start_date, week)) : []

  return (
    <>
      {tasks === null && <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar detyrat…</p>}
      {tasks === "error" && <div className="flex items-center gap-2">
        <p role="alert" className="text-sm text-destructive">Detyrat nuk u ngarkuan.</p>
        <Button variant="outline" size="sm" onClick={() => { setTasks(null); setRetry((value) => value + 1) }}>Provo përsëri</Button>
      </div>}
      {Array.isArray(tasks) && (weekTasks.length ? (
        <ul className="divide-y rounded-lg border">
          {weekTasks.map((task) => {
            const { label } = findingText(task.title, "Detyrë pa titull")
            const assignees = (task.assignees ?? []).map((person) => person.full_name || person.username || person.email).filter(Boolean)
            const due = taskDateKey(task.due_date)
            return (
              <li key={task.id} className="space-y-1 px-3 py-2.5">
                <Link href={`/tasks/${task.id}`} className="text-sm font-medium underline underline-offset-2 [overflow-wrap:anywhere]">{label}</Link>
                {(assignees.length > 0 || due) && <p className="flex flex-wrap gap-x-3 text-xs text-muted-foreground">
                  {assignees.length > 0 && <span>{assignees.join(", ")}</span>}
                  {due && <span>Afati <time dateTime={due}>{dateFormat.format(dateObject(due))}</time></span>}
                </p>}
              </li>
            )
          })}
        </ul>
      ) : <p className="text-sm text-muted-foreground">Ky projekt s’ka detyra të hapura.</p>)}
    </>
  )
}

function ProjectFindings({ items, apiFetch, week }: { items: Finding[]; apiFetch: ApiFetch; week: string }) {
  const [project, setProject] = useState<Finding | null>(null)
  const trigger = useRef<HTMLButtonElement | null>(null)
  return (
    <>
      <ul className="list-disc space-y-1 pl-4">
        {items.map((item) => (
          <li key={item.id} className="pl-0.5 marker:text-muted-foreground">
            <button type="button" className="text-left underline decoration-muted-foreground/50 underline-offset-2 hover:decoration-current"
              onClick={(event) => { trigger.current = event.currentTarget; setProject(item) }}>
              {item.label}
            </button>
          </li>
        ))}
      </ul>
      {project && <Dialog open onOpenChange={(open) => { if (!open) setProject(null) }}>
        <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-2xl"
          onCloseAutoFocus={(event) => { event.preventDefault(); trigger.current?.focus() }}>
          <DialogHeader>
            <DialogTitle className="[overflow-wrap:anywhere]">{project.label}</DialogTitle>
            <DialogDescription>Detyrat e hapura të projektit</DialogDescription>
          </DialogHeader>
          <ProjectTasks key={project.id} project={project} apiFetch={apiFetch} week={week} />
          {project.href && <div><Button asChild size="sm" variant="outline"><Link href={project.href}>Hap projektin</Link></Button></div>}
        </DialogContent>
      </Dialog>}
    </>
  )
}

function PointDecision({ point, canDecide, path, week, apiFetch, onSaved }: {
  point: Point
  path: string
  apiFetch: ApiFetch
  canDecide: boolean
  week: string
  onSaved: (point: Point) => void
}) {
  const [draft, setDraft] = useState(point)
  const [saved, setSaved] = useState(point)
  const [saving, setSaving] = useState(false)
  const [decisionError, setDecisionError] = useState<string | null>(null)
  const [pickingTask, setPickingTask] = useState(false)
  const dirty = draft.decision !== saved.decision || draft.owner !== saved.owner ||
    draft.due_date !== saved.due_date || draft.task_id !== saved.task_id

  async function saveDecision(event: React.FormEvent) {
    event.preventDefault()
    setSaving(true)
    setDecisionError(null)
    try {
      const result = await request<Point>(apiFetch, path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ decision: draft.decision, owner: draft.owner, due_date: draft.due_date, task_id: draft.task_id }),
      })
      setSaved(result)
      setDraft(result)
      onSaved(result)
    } catch (error) {
      setDecisionError(error instanceof Error ? error.message : "Ruajtja e vendimit dështoi. Provo përsëri.")
    } finally {
      setSaving(false)
    }
  }

  const linkedTask = canDecide ? draft : saved
  const legacyWeek = week < shortStartDatePlanningFrom
  const linkedTitle = legacyWeek || linkedTask.task_id !== point.task_id ? linkedTask.task_title : point.task_title
  const taskLink = linkedTask.task_id && (legacyWeek || linkedTitle) && <Link className="underline underline-offset-2 [overflow-wrap:anywhere]"
    href={`/tasks/${linkedTask.task_id}`}>{getPlainMarkedText(linkedTitle || "Hap detyrën")}</Link>

  return canDecide ? (
    <form onSubmit={saveDecision}>
      <fieldset disabled={saving} className="grid min-w-0 grid-cols-[3.5rem_minmax(0,1fr)] gap-1.5">
        <select aria-label={`Vendimi për pikën ${point.point}`} className={fieldClass} value={draft.decision ?? ""} onChange={(event) => setDraft({ ...draft, decision: (event.target.value || null) as Point["decision"] })}>
          <option value="">—</option><option value="check">✓</option><option value="o">O</option><option value="x">X</option>
        </select>
        <input aria-label={`Përgjegjësi për pikën ${point.point}`} className={fieldClass} placeholder="WHO" maxLength={120} value={draft.owner ?? ""} onChange={(event) => setDraft({ ...draft, owner: event.target.value || null })} />
        <input aria-label={`Afati për pikën ${point.point}`} className={`${fieldClass} col-span-2`} type="date" value={draft.due_date ?? ""} onChange={(event) => setDraft({ ...draft, due_date: event.target.value || null })} />
        <div className="col-span-2 flex flex-wrap items-center gap-2">
          {taskLink}
          <Button type="button" variant="outline" size="sm" onClick={() => setPickingTask(true)}>
            {draft.task_id ? "Ndrysho detyrën" : "Lidh detyrë"}
          </Button>
          {draft.task_id && <Button type="button" variant="ghost" size="sm"
            onClick={() => setDraft({ ...draft, task_id: null, task_title: null })}>Hiq lidhjen</Button>}
        </div>
        {(dirty || saving) && <Button className="col-span-2 justify-self-start" size="sm" variant="outline" type="submit">Ruaj vendimin</Button>}
      </fieldset>
      {decisionError && <p role="alert" className="mt-1 text-destructive">{decisionError}</p>}
      {pickingTask && <ShortTaskPicker week={week} linking onClose={() => setPickingTask(false)} onChoose={(task) => {
        setDraft({ ...draft, task_id: task.task_id, task_title: task.title })
        setPickingTask(false)
      }} />}
    </form>
  ) : (
    <div className="space-y-1"><p>{saved.decision === "check" ? "✓" : saved.decision?.toUpperCase() ?? "—"}</p>{saved.owner && <p>{saved.owner}</p>}{saved.due_date && <p>{dateFormat.format(dateObject(saved.due_date))}</p>}{taskLink}</div>
  )
}

function PointComments({ point, comments, path, apiFetch }: {
  point: Point
  path: string
  apiFetch: ApiFetch
  comments: Comment[]
}) {
  const [added, setAdded] = useState<Comment[]>([])
  const [body, setBody] = useState("")
  const [posting, setPosting] = useState(false)
  const [commentError, setCommentError] = useState(false)
  const attempt = useRef<{ id: string; body: string } | null>(null)

  async function postComment(event: React.FormEvent) {
    event.preventDefault()
    const content = body.trim()
    if (posting || !content) return
    if (attempt.current?.body !== content) attempt.current = { id: crypto.randomUUID(), body: content }
    setPosting(true)
    setCommentError(false)
    try {
      const comment = await request<Comment>(apiFetch, `${path}/comments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(attempt.current),
      })
      setAdded((items) => [...items, comment])
      setBody("")
      attempt.current = null
    } catch {
      setCommentError(true)
    } finally {
      setPosting(false)
    }
  }

  return (
    <>
      {[...comments, ...added].map((comment) => (
        <article key={comment.id} className="mb-2 rounded-md border bg-muted/30 px-2.5 py-2">
          <header className="flex flex-wrap items-baseline gap-x-2 gap-y-0.5 text-xs">
            <abbr title={comment.author_name} className="font-semibold no-underline">{personInitials(comment.author_name)}</abbr>
            <time className="whitespace-nowrap text-muted-foreground" dateTime={comment.created_at}
              title={timestampFormat.format(new Date(comment.created_at))}>
              {commentTimestampFormat.format(new Date(comment.created_at))}
            </time>
          </header>
          <p className="mt-1.5 whitespace-pre-wrap leading-5 [overflow-wrap:anywhere]">{comment.body}</p>
        </article>
      ))}
      <form className="space-y-1.5" onSubmit={postComment}>
        <textarea aria-label={`Komenti për pikën ${point.point}`} className={`${fieldClass} block field-sizing-content min-h-9 max-h-40 resize-y`} placeholder="Shkruaj koment" rows={1} maxLength={4000} value={body} disabled={posting} onChange={(event) => setBody(event.target.value)} />
        {(body.trim() || posting || commentError) && <Button size="sm" type="submit" variant="outline" disabled={posting || !body.trim()}>{posting ? "Duke ruajtur…" : "Shto koment"}</Button>}
        {commentError && <p role="alert" className="text-destructive">Ruajtja e komentit dështoi. Provo përsëri.</p>}
      </form>
    </>
  )
}

function MeetingPreview({ meeting, apiFetch, onClose, restoreFocus }: {
  meeting: MeetingFinding; apiFetch: ApiFetch; onClose: () => void; restoreFocus: () => void
}) {
  const [people, setPeople] = useState<Map<string, string> | null>(null)
  const [department, setDepartment] = useState("")
  const { source, occurrence, startTime, date } = meeting
  useEffect(() => {
    const controller = new AbortController()
    if (meeting.participantIds.length || source.created_by) {
      void fetchUsersLookupCached(apiFetch).catch(() => null).then((rows) => {
        if (controller.signal.aborted) return
        setPeople(new Map(((rows ?? []) as User[]).map((user) => [user.id, user.full_name || user.username || user.email])))
      })
    }
    if (source.department_id) {
      void request<{ id: string; name: string }[]>(apiFetch, "/departments", { signal: controller.signal })
        .then((rows) => { if (!controller.signal.aborted) setDepartment(rows.find((row) => row.id === source.department_id)?.name ?? "") })
        .catch(() => {})
    }
    return () => controller.abort()
  }, [apiFetch, meeting.participantIds, source.created_by, source.department_id])
  const end = Date.parse(calendarTimestamp(source.ends_at ?? null) ?? "")
  const recurrenceLabels: Record<string, string> = { weekly: "Çdo javë", monthly: "Çdo muaj", yearly: "Çdo vit", daily: "Çdo ditë" }
  const meetingUrl = /^https?:\/\//i.test(source.meeting_url ?? "") ? source.meeting_url : null
  const participants = meeting.participantIds.map((id) => people?.get(id)).filter(Boolean)
  const fields: [string, ReactNode][] = [
    ["Ora", startTime ? `${startTime}${Number.isFinite(end) ? ` – ${meetingStartFormat.format(end)}` : ""}` : "Pa orë të caktuar"],
    ["Statusi", occurrence?.status === "canceled" ? "Anuluar" : occurrence?.status === "held" ? "Mbajtur" : "Planifikuar"],
    ["Platforma", source.platform],
    ["Klienti", source.client_name],
    ["Departamenti", department],
    ["Pjesëmarrësit", source.all_participants ? "Të gjithë" : !meeting.participantIds.length ? "Pa pjesëmarrës të caktuar"
      : people === null ? "Duke ngarkuar…" : participants.join(", ") || `${meeting.participantIds.length} të caktuar`],
    ["Krijuar nga", source.created_by && people?.get(source.created_by)],
    ["Përsëritja", recurrenceLabels[source.recurrence_type ?? ""] ?? (source.recurrence_type === "none" || !source.recurrence_type ? "Një herë" : source.recurrence_type)],
    ["Kujtesa", source.reminder_minutes_before === null ? "Pa kujtesë" : source.reminder_minutes_before === 0
      ? "Në fillim" : source.reminder_minutes_before !== undefined ? `${source.reminder_minutes_before} min para fillimit` : null],
    ["Burimi", source.calendar_imported ? "Outlook" : "PrimeFlow"],
    ["Shënimi i seancës", occurrence?.note],
  ]
  return (
    <Dialog open onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-lg"
        onCloseAutoFocus={(event) => { event.preventDefault(); restoreFocus() }}>
        <DialogHeader>
          <DialogTitle className="[overflow-wrap:anywhere]">{meeting.title}</DialogTitle>
          <DialogDescription>Takim extern · {dateFormat.format(dateObject(date))}</DialogDescription>
        </DialogHeader>
        <dl className="grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-2 text-sm">
          {fields.filter(([, value]) => value).map(([label, value]) => (
            <div key={label} className="contents">
              <dt className="font-medium text-muted-foreground">{label}</dt>
              <dd className="whitespace-pre-wrap [overflow-wrap:anywhere]">{value}</dd>
            </div>
          ))}
        </dl>
        <div className="flex flex-wrap gap-2">
          <Button asChild size="sm"><Link href={`/meetings/${meeting.id}?date=${date}`}>Hap seancën dhe shënimet</Link></Button>
          {meetingUrl && <Button asChild size="sm" variant="outline"><a href={meetingUrl} target="_blank" rel="noopener noreferrer">Hap lidhjen e takimit</a></Button>}
          {source.project_id && <Button asChild size="sm" variant="outline"><Link href={`/meetings/client/${source.project_id}`}>Historia e projektit</Link></Button>}
        </div>
      </DialogContent>
    </Dialog>
  )
}

function MeetingList({ items, pending, onCancel, apiFetch }: {
  items?: MeetingFindings
  pending: MeetingFinding | null
  onCancel: (meeting: MeetingFinding) => void
  apiFetch: ApiFetch
}) {
  const [preview, setPreview] = useState<MeetingFinding | null>(null)
  const previewTrigger = useRef<HTMLButtonElement | null>(null)
  if (items === "error") return <p role="status" className="text-destructive">Takimet nuk u ngarkuan.</p>
  if (!items) return <p role="status" className="text-muted-foreground">Duke ngarkuar takimet…</p>
  if (!items.length) return <p className="text-muted-foreground">S’ka takime externe për javën e ardhshme.</p>

  return (
    <>
    <ul className="divide-y rounded-lg border bg-background">
      {items.map((meeting) => {
        const { id, date, title, startTime, detail, occurrence } = meeting
        const canceled = occurrence?.status === "canceled"
        const saving = pending?.id === id && pending.date === date
        const formattedDate = shortCalendarDate(date)
        return (
          <li key={`${id}:${date}`} className="flex flex-wrap items-center justify-between gap-x-2 gap-y-1 px-2.5 py-2">
            <div className="min-w-0 flex-1 basis-28">
              <p className="text-xs text-muted-foreground">
                <time dateTime={date}>{formattedDate}</time>
                {" · "}{startTime ? <time dateTime={startTime} className="font-medium text-foreground">{startTime}</time> : "Pa orë të caktuar"}
                {detail && <span> · {detail}</span>}
                {occurrence?.status === "held" && <span> · Mbajtur</span>}
              </p>
              <button type="button" onClick={(event) => { previewTrigger.current = event.currentTarget; setPreview(meeting) }}
                className={`text-left font-medium underline underline-offset-2 ${canceled ? "text-muted-foreground line-through" : ""}`}>
                {title}
              </button>
            </div>
            {canceled ? (
              <span className="ml-auto rounded-md bg-muted px-2 py-1 text-xs font-medium text-muted-foreground">Anuluar</span>
            ) : (
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="ml-auto h-7 text-xs text-destructive"
                aria-label={`Anulo takimin ${title} · ${formattedDate}${startTime ? ` · ${startTime}` : ""}`}
                disabled={pending !== null}
                onClick={() => onCancel(meeting)}
              >
                {saving ? "Duke anuluar…" : "Anulo"}
              </Button>
            )}
          </li>
        )
      })}
    </ul>
    {preview && <MeetingPreview meeting={preview} apiFetch={apiFetch}
      onClose={() => setPreview(null)} restoreFocus={() => previewTrigger.current?.focus()} />}
    </>
  )
}

function PointRow({ entries, result, canDecide, path, week, apiFetch, meetingList, noteActions, discussions, onPointSaved }: {
  entries: { point: Point; question: string; comments: Comment[] }[]
  result?: FindingResult
  canDecide: boolean
  week: string
  onPointSaved: (point: Point) => void
  path: string
  apiFetch: ApiFetch
  meetingList?: ReactNode
  noteActions?: NoteActions
  discussions: RecordedDiscussion[]
}) {
  const [{ point }] = entries
  const combined = entries.length > 1
  const fallback = typeof result === "object" && !Array.isArray(result) ? result : undefined
  const findings = fallback?.items ?? (Array.isArray(result) || result === "error" ? result : undefined)
  return (
    <tr role="row" className="grid gap-4 rounded-lg border bg-card p-4 @min-[36rem]:grid-cols-2 @min-[60rem]:table-row @min-[60rem]:rounded-none @min-[60rem]:border-0 @min-[60rem]:border-t @min-[60rem]:align-top @min-[60rem]:even:bg-muted/25">
      <th role="rowheader" scope="row" className={`${cellClass} space-y-3 border-b pb-3 text-left font-semibold @min-[36rem]:col-span-2 @min-[60rem]:border-b-0`}>
        {entries.map(({ point, question }) => (
          <div key={point.point} className="flex items-start gap-2.5">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-md border bg-muted text-xs font-semibold tabular-nums text-muted-foreground">{point.point}</span>
            <span className="leading-5">{question}</span>
          </div>
        ))}
      </th>
      <td role="cell" className={`${cellClass} @min-[36rem]:col-span-2`}>
        <span aria-hidden="true" className={mobileLabelClass}>Gjetjet</span>
        {meetingList ?? (
          <>
            {fallback && <p className="mb-1.5 text-xs text-muted-foreground" title="Kalendari Microsoft nuk u ngarkua">Burimi · {fallback.source}</p>}
            {findings === "error" ? <span role="status" className="text-destructive">{point.point === 1 ? "Kalendari nuk u ngarkua." : "Për kontroll · Burimi nuk u ngarkua."}</span> :
              findings?.length ? point.point === 2 ? <ProjectFindings items={findings} apiFetch={apiFetch} week={week} /> : [8, 9, 18].includes(point.point) ? (
                <ul className="divide-y">{findings.map((item) => <ExpandableFinding key={item.id} item={item} noteActions={noteActions} />)}</ul>
              ) : <FindingList items={findings} previewCount={point.point === 1 ? 1 : 3} /> :
              <span className="text-muted-foreground">{
                findings ? point.point === 1 ? "S’ka festa/PV." : "S’ka gjetje në burimin e kontrolluar." :
                  automaticPoints.includes(point.point) ? "Duke kontrolluar…" : "Kontroll manual"
              }</span>}
          </>
        )}
      </td>
      <td role="cell" className={cellClass}>
        <span aria-hidden="true" className={mobileLabelClass}>Nga transkripti</span>
        <div className="space-y-3">
          {entries.map(({ point }) => {
            const notes = discussions.flatMap((meeting) => meeting.items.filter((item) => item.point === point.point)
              .map((item) => ({ ...item, meeting })))
            return <div key={point.point}>
              {combined && <p className="mb-1 text-xs font-medium text-muted-foreground">Pika {point.point}</p>}
              {notes.length ? <ul className="space-y-2">
                {notes.map(({ meeting, summary, segment_id }, index) => <li key={`${segment_id}-${index}`}>
                  <p>{summary}</p>
                  <Link className="text-xs text-muted-foreground underline underline-offset-2"
                    href={`/mira?tab=takimet&meeting=${meeting.meeting_id}&source=discord&view=transcript#segment-${segment_id}`}>
                    {timestampFormat.format(new Date(meeting.started_at))}{meeting.partial ? " · I pjesshëm" : " · Burimi"}
                  </Link>
                </li>)}
              </ul> : <span className="text-muted-foreground">—</span>}
            </div>
          })}
        </div>
      </td>
      <td role="cell" className={cellClass}>
        <span aria-hidden="true" className={mobileLabelClass}>Komenti</span>
        <div className="space-y-3">
          {entries.map(({ point, comments }) => (
            <div key={point.point}>
              {combined && <p className="mb-1 text-xs font-medium text-muted-foreground">Pika {point.point}</p>}
              <PointComments point={point} comments={comments} path={`${path}/points/${point.point}`} apiFetch={apiFetch} />
            </div>
          ))}
        </div>
      </td>
      <td role="cell" className={cellClass}>
        <span aria-hidden="true" className={mobileLabelClass}>Vendimi · WHO · WHEN</span>
        <div className="space-y-3">
          {entries.map(({ point }) => (
            <div key={point.point}>
              {combined && <p className="mb-1 text-xs font-medium text-muted-foreground">Pika {point.point}</p>}
              <PointDecision point={point} canDecide={canDecide} path={`${path}/points/${point.point}`} week={week}
                apiFetch={apiFetch} onSaved={onPointSaved} />
            </div>
          ))}
        </div>
      </td>
    </tr>
  )
}

function WeekContent({ week, apiFetch, user }: { week: string; apiFetch: ApiFetch; user: User }) {
  const confirm = useConfirm()
  const [today, setToday] = useState(() => taskDateKey(new Date().toISOString())!)
  const planningWeek = shiftDate(monday(today), 7)
  const [data, setData] = useState<Week | null>(null)
  const [error, setError] = useState(false)
  const [discussions, setDiscussions] = useState<RecordedDiscussion[]>([])
  const [discussionsError, setDiscussionsError] = useState(false)
  const [revision, setRevision] = useState(0)
  const [selectionRevision, setSelectionRevision] = useState(0)
  const [findingsRevision, setFindingsRevision] = useState(0)
  const [findingBatch, setFindingBatch] = useState<{ revision: number; results: Findings }>({ revision: 0, results: {} })
  const [meetingBatch, setMeetingBatch] = useState<{ revision: number; results: MeetingFindings }>()
  const [shortMeetingBatch, setShortMeetingBatch] = useState<{ revision: number; results: MeetingFindings }>()
  const [pendingMeeting, setPendingMeeting] = useState<MeetingFinding | null>(null)
  const [pendingNoteId, setPendingNoteId] = useState<string | null>(null)
  const [noteUsers, setNoteUsers] = useState<UserLookup[]>([])
  useEffect(() => {
    let active = true
    void fetchUsersLookupCached(apiFetch).then((users) => { if (active && users) setNoteUsers(users as UserLookup[]) }).catch(() => undefined)
    return () => { active = false }
  }, [apiFetch])
  const [createdInternalMeetings, setCreatedInternalMeetings] = useState<Meeting[]>([])
  const path = `/weekly-planner-short/${week}`
  const { role, department_id: departmentId } = user
  const canDecide = role === "ADMIN" || role === "MANAGER"
  const findings = findingBatch.revision === findingsRevision ? findingBatch.results : {}
  const meetings = meetingBatch?.revision === findingsRevision ? meetingBatch.results : undefined
  const preparing = meetings === undefined || automaticPoints.some((point) => findings[point] === undefined)

  function pointSaved(point: Point) {
    if (point.task_id !== (data?.points.find((entry) => entry.point === point.point)?.task_id ?? null)) {
      setSelectionRevision((value) => value + 1)
    }
    setData((current) => current && { ...current, points: [...current.points.filter((entry) => entry.point !== point.point), point] })
  }

  function applyNoteUpdate(id: string, patch: Partial<PlanNote>) {
    setFindingBatch((previous) => {
      const notes = previous.results[8]
      if (!Array.isArray(notes)) return previous
      const items = patch.status === "CLOSED"
        ? notes.filter((item) => item.id !== id)
        : notes.map((item) => item.id === id && item.note ? { ...item, note: { ...item.note, ...patch } } : item)
      return { ...previous, results: { ...previous.results, 8: items } }
    })
    setSelectionRevision((value) => value + 1)
  }

  async function updateNote(id: string, patch: NotePatch) {
    if (pendingNoteId) return false
    const errorToastId = `weekly-planner-note:${id}`
    setPendingNoteId(id)
    try {
      toast.dismiss(errorToastId)
      const updated = await request<PlanNote>(apiFetch, `/plan-notes/${encodeURIComponent(id)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      })
      applyNoteUpdate(id, updated)
      return true
    } catch {
      toast.error("Shënimi nuk u ruajt. Provo përsëri.", { id: errorToastId })
      return false
    } finally {
      setPendingNoteId(null)
    }
  }

  useEffect(() => {
    const refreshDay = () => setToday(taskDateKey(new Date().toISOString())!)
    const interval = window.setInterval(refreshDay, 60_000)
    document.addEventListener("visibilitychange", refreshDay)
    return () => {
      window.clearInterval(interval)
      document.removeEventListener("visibilitychange", refreshDay)
    }
  }, [])

  async function cancelMeeting(meeting: MeetingFinding) {
    if (pendingMeeting) return
    const errorToastId = `cancel-meeting:${meeting.id}:${meeting.date}`
    setPendingMeeting(meeting)
    try {
      const confirmed = await confirm({
        title: "Ta anulosh takimin?",
        description: `${meeting.title} · ${dateFormat.format(dateObject(meeting.date))}${meeting.startTime ? ` · ${meeting.startTime}` : ""}\n\nTakimet interne të lidhura dhe detyrat e gjeneruara për këto takime fshihen, nëse ekzistojnë.`,
        confirmLabel: "Anulo takimin",
        cancelLabel: "Kthehu",
        variant: "destructive",
      })
      if (!confirmed) return

      toast.dismiss(errorToastId)
      const occurrence = await request<MeetingOccurrenceStatus>(apiFetch, `/meetings/${meeting.id}/occurrence-status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ occurrence_date: meeting.date, status: "canceled", note: meeting.occurrence?.note ?? null }),
      })
      setMeetingBatch((previous) => previous && Array.isArray(previous.results) ? {
        ...previous,
        results: previous.results.map((item) => item.id === meeting.id && item.date === meeting.date ? { ...item, occurrence } : item),
      } : previous)
    } catch {
      toast.error("Takimi nuk u anulua. Provo përsëri.", { id: errorToastId })
    } finally {
      setPendingMeeting(null)
    }
  }

  useEffect(() => {
    const controller = new AbortController()
    request<Week>(apiFetch, path, { signal: controller.signal })
      .then((result) => { if (!controller.signal.aborted) setData(result) })
      .catch(() => { if (!controller.signal.aborted) setError(true) })
    return () => controller.abort()
  }, [apiFetch, path, revision])

  useEffect(() => {
    const controller = new AbortController()
    let refreshing = false
    async function refresh() {
      if (refreshing) return
      refreshing = true
      try {
        const result = await request<RecordedDiscussion[]>(apiFetch, `${path}/discussions`, { signal: controller.signal })
        if (!controller.signal.aborted) {
          setDiscussions(result)
          setDiscussionsError(false)
        }
      } catch {
        if (!controller.signal.aborted) setDiscussionsError(true)
      } finally {
        refreshing = false
      }
    }
    void refresh()
    const interval = window.setInterval(refresh, 30_000)
    return () => { controller.abort(); window.clearInterval(interval) }
  }, [apiFetch, path])

  useEffect(() => {
    const controller = new AbortController()
    const fetchForWeek: ApiFetch = (url, init) => apiFetch(url, { ...init, signal: controller.signal })
    const publish = (results: Findings) => {
      if (controller.signal.aborted) return
      setFindingBatch((previous) => ({
        revision: findingsRevision,
        results: { ...(previous.revision === findingsRevision ? previous.results : {}), ...results },
      }))
    }

    void leaveFindings(fetchForWeek, week).then((items) => publish({ 1: items }), async () => {
      if (controller.signal.aborted) return
      try {
        publish({ 1: { items: await primeFlowLeaveFindings(fetchForWeek, week), source: "PrimeFlow" } })
      } catch {
        publish({ 1: "error" })
      }
    })
    void commonViewFindings(fetchForWeek, week).then(publish, () => publish({ 2: "error", 18: "error" }))
    const publishMeetings = (results: MeetingFindings) => {
      if (!controller.signal.aborted) setMeetingBatch({ revision: findingsRevision, results })
    }
    const externalSource = request<Meeting[]>(fetchForWeek, "/meetings?include_all_departments=true&meeting_type=external")
    void externalMeetingFindings(fetchForWeek, shiftDate(week, 7), externalSource).then(publishMeetings, () => publishMeetings("error"))
    const publishShortMeetings = (results: MeetingFindings) => {
      if (!controller.signal.aborted) setShortMeetingBatch({ revision: findingsRevision, results })
    }
    void externalMeetingFindings(fetchForWeek, week, externalSource).then(publishShortMeetings, () => publishShortMeetings("error"))
    void noteFindings(fetchForWeek, week, today).then((items) => publish({ 8: items }), () => publish({ 8: "error" }))
    void projectContinuationFindings(fetchForWeek, week, role, departmentId)
      .then((items) => publish({ 12: items }), () => publish({ 12: "error" }))
    return () => controller.abort()
  }, [apiFetch, week, today, role, departmentId, findingsRevision])

  return (
    <>
      {!data && (error ? (
        <div role="alert" className="flex items-center gap-3"><p>Java nuk u ngarkua.</p><Button variant="outline" onClick={() => { setError(false); setRevision((value) => value + 1) }}>Provo përsëri</Button></div>
      ) : <p role="status" className="text-muted-foreground">Duke ngarkuar javën…</p>)}
      <TabsContent value="agenda" forceMount className="min-w-0 space-y-3 data-[state=inactive]:hidden">
        {data && (
          <div className="flex justify-end">
            <Button size="sm" variant="outline" onClick={() => setFindingsRevision((value) => value + 1)} disabled={preparing || pendingMeeting !== null || pendingNoteId !== null}>
              <RefreshCw aria-hidden="true" className={preparing ? "motion-safe:animate-spin" : undefined} />
              {preparing ? "Duke kontrolluar…" : "Rifresko gjetjet"}
            </Button>
          </div>
        )}
        {discussionsError && <p role="status" className="text-sm text-destructive">Shënimet nga transkripti nuk u ngarkuan.</p>}
        {discussions.some((meeting) => meeting.status === "processing") && (
          <p role="status" className="text-sm text-muted-foreground">Mira po regjistron ose po përpunon transkriptin.</p>
        )}
        {discussions.filter((meeting) => meeting.status === "unavailable").map((meeting) => (
          <p key={meeting.meeting_id} className="text-sm text-muted-foreground">
            Nuk u krijuan shënime nga takimi i {timestampFormat.format(new Date(meeting.started_at))}.
          </p>
        ))}
        {data && (
          <div className="@min-[60rem]:rounded-lg @min-[60rem]:border">
            <table role="table" aria-label="Pikat e Weekly Planner Short" className="block w-full text-sm @min-[60rem]:table @min-[60rem]:table-fixed">
              <thead role="rowgroup" className="sr-only bg-muted text-left @min-[60rem]:not-sr-only @min-[60rem]:sticky @min-[60rem]:top-0 @min-[60rem]:z-20">
                <tr role="row">
                  <th role="columnheader" scope="col" className="w-[21%] rounded-tl-lg border-b px-4 py-2.5">Pyetja</th>
                  <th role="columnheader" scope="col" className="w-[29%] px-4 py-2.5">Gjetjet</th>
                  <th role="columnheader" scope="col" className={`px-4 py-2.5 ${discussions.some((meeting) => meeting.items.length > 0) ? "w-[18%]" : "w-[13%]"}`}>Nga transkripti</th>
                  <th role="columnheader" scope="col" className="w-[19%] px-4 py-2.5">Komenti</th>
                  <th role="columnheader" scope="col" className="rounded-tr-lg border-b px-4 py-2.5">Vendimi · WHO · WHEN</th>
                </tr>
              </thead>
              <tbody role="rowgroup" className="grid gap-3 @min-[60rem]:table-row-group">
                {data.questions.map((_, index) => {
                  const number = index + 1
                  if (number === 7) return null
                  const entries = (number === 6 ? [6, 7] : [number]).map((point) => ({
                    point: data.points.find((item) => item.point === point) ??
                      { point, decision: null, owner: null, due_date: null, task_id: null, task_title: null },
                    question: data.questions[point - 1],
                    comments: data.comments.filter((item) => item.point === point),
                  }))
                  return (
                    <PointRow
                      key={number}
                      entries={entries}
                      result={findings[number]}
                      canDecide={canDecide}
                      path={path}
                      week={week}
                      apiFetch={apiFetch}
                      onPointSaved={pointSaved}
                      discussions={discussions}
                      meetingList={number === 6 ? <MeetingList items={meetings} pending={pendingMeeting} onCancel={cancelMeeting} apiFetch={apiFetch} /> :
                        number === 16 ? (
                          <div className="space-y-2">
                            <InternalMeetingCreateDialog onCreated={(meeting) => {
                              setCreatedInternalMeetings((current) => [...current, meeting])
                              toast.success("Takimi intern u krijua.")
                            }} />
                            {createdInternalMeetings.length > 0 && <ul className="space-y-1">
                              {createdInternalMeetings.map((meeting) => <li key={meeting.id}>
                                <Link className="underline underline-offset-2" href={`/meetings/${meeting.id}`}>{meeting.title}</Link>
                              </li>)}
                            </ul>}
                          </div>
                        ) : undefined}
                      noteActions={number === 8 ? { pendingId: pendingNoteId, users: noteUsers, week, planningWeek, today, run: updateNote, saved: applyNoteUpdate } : undefined}
                    />
                  )
                })}
              </tbody>
            </table>
          </div>
        )}
      </TabsContent>
      <TabsContent value="plan" forceMount className="min-w-0 data-[state=inactive]:hidden">
        <WeeklyPlannerShortPlan week={week} today={today}
          confirmations={data?.department_confirmations} canManage={canDecide} selectionRevision={selectionRevision}
          pxJavNotes={findings[8] === "error" ? "error" : Array.isArray(findings[8]) ? findings[8].map(({ id, label, note }) => ({
            id, label, thisWeek: Boolean(note && pxJavReviewWeek(note, planningWeek) === week),
          })) : undefined}
          onPxJavPlaced={async (id) => {
            const saved = await request<PlanNote>(apiFetch, `/plan-notes/${id}`)
            applyNoteUpdate(id, { planning_brief: saved.planning_brief })
          }}
          onConfirmation={(id, confirmation) => setData((current) => current && {
            ...current, department_confirmations: { ...current.department_confirmations, [id]: confirmation },
          })}
          externalMeetings={shortMeetingBatch?.revision === findingsRevision ? shortMeetingBatch.results : undefined} />
      </TabsContent>
    </>
  )
}

function WeeklyPlannerShort() {
  const { apiFetch, user } = useAuth()
  const searchParams = useSearchParams()
  const value = searchParams.get("week")
  const requestedWeek = value && /^\d{4}-\d{2}-\d{2}$/.test(value) && Number.isFinite(dateObject(value).getTime())
    ? monday(value) : null
  const [calendarMonth, setCalendarMonth] = useState<string | null>(null)
  const legacyPlanLink = useSyncExternalStore(subscribeToHashChange, hasPlanHash, noPlanHash)
  const requestedTab = searchParams.get("tab")
  const tab = requestedTab ?? (legacyPlanLink ? "plan" : "agenda")
  const week = requestedWeek ?? defaultShortWeek()
  const previousWeek = shiftDate(week, -7)
  const nextWeek = shiftDate(week, 7)
  const thursday = shiftDate(week, -4)
  const month = calendarMonth ?? thursday.slice(0, 7)
  const monthStart = `${month}-01`
  const firstThursday = shiftDate(monthStart, (4 - dateObject(monthStart).getUTCDay() + 7) % 7)
  const thursdays = Array.from({ length: 5 }, (_, index) => shiftDate(firstThursday, index * 7))
    .filter((day) => day.startsWith(month))

  function setWeek(nextWeek: string) {
    const url = new URL(window.location.href)
    url.searchParams.set("week", nextWeek)
    window.history.replaceState(null, "", url)
  }

  function setTab(nextTab: string) {
    const url = new URL(window.location.href)
    url.searchParams.set("tab", nextTab)
    if (url.hash === "#confirmed-week-plan") url.hash = ""
    window.history.replaceState(null, "", url)
  }

  if (!user) return null

  return (
    <section className="@container min-w-0 space-y-4">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-xl font-semibold">Weekly Planner Short</h1>
        <div className="grid max-w-full grid-cols-3 gap-2">
          <Button variant="outline" size="sm" className={weekNavButtonClass} onClick={() => setWeek(previousWeek)}>
            <span>Java e kaluar</span>
            <span className={weekNavDateClass}>{formatShortWeek(previousWeek)}</span>
          </Button>
          <Button type="button" variant="outline" size="sm"
            className={`${weekNavButtonClass} whitespace-normal border-sky-300 bg-sky-50 text-sky-950 hover:bg-sky-100 hover:text-sky-950 dark:border-sky-800 dark:bg-sky-950 dark:text-sky-100 dark:hover:bg-sky-900 dark:hover:text-sky-100`}
            aria-haspopup="dialog" onClick={() => setCalendarMonth(thursday.slice(0, 7))}>
            <span className="text-xs font-normal">Takimi · Enjte, {formatShortDate(thursday)}</span>
            <span className="font-semibold tabular-nums">Plani · {formatShortWeek(week)}</span>
          </Button>
          <Button variant="outline" size="sm" className={weekNavButtonClass} onClick={() => setWeek(nextWeek)}>
            <span>Java tjetër</span>
            <span className={weekNavDateClass}>{formatShortWeek(nextWeek)}</span>
          </Button>
        </div>
      </header>
      <Dialog open={calendarMonth !== null} onOpenChange={(open) => { if (!open) setCalendarMonth(null) }}>
        <DialogContent className="sm:max-w-sm">
          <DialogHeader>
            <DialogTitle>Zgjidh të enjten e planifikimit</DialogTitle>
            <DialogDescription>Çdo e enjte hap planin e javës pasuese.</DialogDescription>
          </DialogHeader>
          <div className="flex items-center justify-between gap-2">
            <Button type="button" variant="outline" size="sm" aria-label="Muaji i kaluar"
              onClick={() => setCalendarMonth(shiftDate(monthStart, -1).slice(0, 7))}>‹</Button>
            <input aria-label="Muaji i planifikimit" type="month" value={month}
              className="min-w-0 rounded-md border border-input bg-background px-2 py-1 text-sm"
              onChange={(event) => { if (/^\d{4}-\d{2}$/.test(event.target.value)) setCalendarMonth(event.target.value) }} />
            <Button type="button" variant="outline" size="sm" aria-label="Muaji tjetër"
              onClick={() => setCalendarMonth(shiftDate(monthStart, 32).slice(0, 7))}>›</Button>
          </div>
          <div className="space-y-1">
            {thursdays.map((day) => (
              <Button key={day} type="button" variant={day === thursday ? "secondary" : "ghost"}
                className="h-auto w-full justify-between gap-2 px-2 py-2" aria-pressed={day === thursday}
                onClick={() => { setWeek(shiftDate(day, 4)); setCalendarMonth(null) }}>
                <span>Enjte, {day.split("-").reverse().join(".")}</span>
                <span className="text-xs text-muted-foreground">{dateFormat.format(dateObject(shiftDate(day, 4)))} – {dateFormat.format(dateObject(shiftDate(day, 8)))}</span>
              </Button>
            ))}
          </div>
        </DialogContent>
      </Dialog>
      <Tabs value={tab === "plan" ? "plan" : "agenda"} onValueChange={setTab} className="min-w-0 gap-3">
        <TabsList aria-label="Pamjet e Weekly Planner Short">
          <TabsTrigger value="agenda">Pyetjet dhe vendimet</TabsTrigger>
          <TabsTrigger value="plan">Plani i javës</TabsTrigger>
        </TabsList>
        <WeekContent key={week} week={week} apiFetch={apiFetch} user={user} />
      </Tabs>
    </section>
  )
}

export default function WeeklyPlannerShortPage() {
  return <Suspense fallback={<p role="status">Duke ngarkuar javën…</p>}><WeeklyPlannerShort /></Suspense>
}
