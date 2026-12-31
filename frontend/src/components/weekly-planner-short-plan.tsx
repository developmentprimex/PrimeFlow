"use client"

import { EmailNoteTitle, emailNoteTitleKind, isEmailNoteText } from "@/components/note-email-preview"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"

import { formatTaskProducts, taskProductLabel, useWeeklyPlannerProductLabels, type ProductMetrics } from "@/lib/weekly-planner-task-products"

import Link from "next/link"
import Image from "next/image"
import { CalendarDays, Download, GripVertical, ImageIcon, Plus, Printer, X } from "lucide-react"
import { useEffect, useMemo, useRef, useState } from "react"
import { toast } from "sonner"
import { TaskEditDialog } from "@/components/task-edit-dialog"
import { TaskOneHMarkerEditor } from "@/components/task-one-h-marker-editor"
import { PxJavUserPicker } from "@/components/px-jav-user-picker"

import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { compareDepartments, formatDepartmentName } from "@/lib/department-name"
import { getPlainMarkedText } from "@/lib/note-markup"
import type { Department, MeetingOccurrenceStatus, PxJavPlanningBrief, Task, UserLookup } from "@/lib/types"
import { splitTaskMarkers, taskMarkerLabel } from "@/lib/task-markers"
import { fetchUsersLookupCached } from "@/lib/users-cache"
import { isTaskNewForWeek, weeklyPlannerStatusClasses } from "@/lib/weekly-planner-card-style"
import { createShortPlanPng, printShortPlan, type ShortPlanOutput, type ShortPlanOutputItem } from "@/lib/weekly-planner-short-output"
import { cn } from "@/lib/utils"

type ApiFetch = ReturnType<typeof useAuth>["apiFetch"]
type ShortTask = {
  from_claude?: boolean
  claude_read?: boolean | null
  kind: "px_jav" | "px_note" | "task"
  reference_id: string
  task_id: string
  title: string
  project_id: string | null
  project_title: string | null
  department_id?: string | null
  assignments: (ProductMetrics & {
    from_claude?: boolean
    products_by_day?: Record<string, [number, number]> | null
    planner_products?: Record<string, ProductMetrics & { department_name: string; project_type?: string | null }>
    user_id: string | null; name: string | null; task_id: string; due_date: string | null; status: string
    completed_day?: string | null
    created_at?: string | null; is_system?: boolean
    urgent?: boolean; automatic?: boolean; eight_am?: boolean; is_deadline_important?: boolean
    start_slot?: SlotRange | null; deadline_slot?: SlotRange | null; dated_slot?: SlotRange | null
    date_only?: boolean
    carry_over?: boolean
    one_h_marker?: Task["one_h_marker"]; one_h_marker_by_ga?: boolean; one_h_marker_comment?: string | null
  })[]
  is_bllok: boolean
  is_r1: boolean
  is_1h_report: boolean
  is_deadline_important: boolean
  placement?: { overrides: Record<string, SlotRange> } | null
  is_note?: boolean
  converted_task_id?: string | null
  note_task_type?: PxJavPlanningBrief["lloji_det"]
}
type Assignment = ShortTask["assignments"][number]
export type ShortExternalMeeting = {
  id: string
  date: string
  title: string
  startTime: string | null
  participantIds: string[]
  occurrence?: MeetingOccurrenceStatus
}
type PlacedTask = { task: ShortTask; assignments: Assignment[]; taskId: string; status: string; range?: SlotRange; repeated?: boolean }
const periods = ["am", "pm"] as const
type Period = typeof periods[number]
type Slot = { day: string; period: Period }
type LeaveBlock = { user_id: string; start_date: string; end_date: string; full_day: boolean; start_time?: string | null; end_time?: string | null; note?: string | null }
type CellNote = { id: string; ownerId: string; ownerName: string; startDay: string; startPeriods: Period[]; due: Slot; content: string }
type SlotRange = Slot & { through?: Slot | null; excluded?: Slot[] }
type MoveTarget = { task: ShortTask; assignment: Assignment; column: string; slot?: Slot; range?: SlotRange; fill?: boolean; append?: boolean }
type SidebarTask = { taskId: string; ownerId: string; column: string; kind?: "px_jav" }
type SidebarNote = { id: string; label: string; thisWeek: boolean }
type CurrentTask = { id: string; title: string }
type DragTarget = MoveTarget | SidebarTask
type CellGroup = { id: string; title: string; entries: PlacedTask[] }
type DayRow = { day: string; periods: Record<Period, Map<string, CellGroup[]>> }
export type ShortWeekConfirmation = { confirmed_at: string | null; confirmed_by_name: string | null }

const assignmentKey = (entry: Assignment) => `${entry.task_id}:${entry.user_id ?? ""}`
const slotKey = (slot: Slot) => `${slot.day}:${slot.period}`
const slotIsIncluded = (range: SlotRange, slot: Slot) => {
  const key = slotKey(slot)
  return key >= slotKey(range) && key <= slotKey(range.through ?? range) &&
    !range.excluded?.some((excluded) => slotKey(excluded) === key)
}
const hasWeekSlot = (days: string[], range: SlotRange | undefined) =>
  Boolean(range && days.some((day) => periods.some((period) => slotIsIncluded(range, { day, period }))))
const weekSlots = (days: string[]): Slot[] => days.flatMap((day) => periods.map((period) => ({ day, period })))

function leavePeriods(block: LeaveBlock): readonly Period[] {
  if (block.full_day || !block.start_time || !block.end_time) return periods
  const [startHour, startMinute] = block.start_time.split(":").map(Number)
  const [endHour, endMinute] = block.end_time.split(":").map(Number)
  const start = startHour * 60 + startMinute
  const end = endHour * 60 + endMinute
  if (!Number.isFinite(start) || !Number.isFinite(end) || end <= start) return periods
  const noon = 12 * 60
  return periods.filter((period) => period === "am" ? start < noon : end > noon)
}

// Nobody gets work on a PV/FEST half-day. The confirmation uses the same rule
// (backend avoid_leave): leave half-days are dropped, and an interval that was
// only leave moves to the nearest free half-day of that person.
function avoidLeave(
  range: SlotRange, slots: Slot[], onLeave: (slot: Slot) => boolean,
  { fallback, keepFallbackPeriods }: { fallback: boolean; keepFallbackPeriods: boolean },
): SlotRange | null {
  const covered = slots.filter((slot) => slotIsIncluded(range, slot))
  const kept = covered.filter((slot) => !onLeave(slot))
  if (!covered.length || kept.length === covered.length) return range
  if (!kept.length) {
    if (!fallback) return null
    const originalPeriods = new Set(covered.map((slot) => slot.period))
    const free = slots.filter((slot) => !onLeave(slot) && (!keepFallbackPeriods || originalPeriods.has(slot.period)))
    const chosen = free.find((slot) => slotKey(slot) >= slotKey(covered[0])) ?? free.at(-1)
    if (!chosen) return null
    const afternoon = keepFallbackPeriods && chosen.period === "am"
      ? free.find((slot) => slot.day === chosen.day && slot.period === "pm")
      : undefined
    return { ...chosen, through: afternoon ?? null }
  }
  const first = kept[0]
  const last = kept[kept.length - 1]
  const keptKeys = new Set(kept.map(slotKey))
  return {
    ...first,
    through: slotKey(first) === slotKey(last) ? null : last,
    excluded: slots.filter((slot) => slotKey(slot) > slotKey(first) && slotKey(slot) < slotKey(last) && !keptKeys.has(slotKey(slot))),
  }
}

function dragSlot(target: DragTarget, slot: Slot): Slot {
  return "taskId" in target || !target.slot ? slot : { ...slot, period: target.slot.period }
}

function rangeBetween(start: Slot, end: Slot, slots: Slot[], period?: Period): SlotRange {
  if (slotKey(start) === slotKey(end)) return start
  const excluded = period ? slots.filter((slot) => slot.period !== period &&
    slotKey(start) < slotKey(slot) && slotKey(slot) < slotKey(end)) : []
  return { ...start, through: end, excluded }
}

function dragDestination(target: DragTarget, slot: Slot, slots: Slot[]): SlotRange | null {
  if ("taskId" in target || target.append || !target.range) return slot
  const source = target.range
  if (target.fill) {
    const fullDays = (source.period === "am" && source.through?.period === "pm" && !source.excluded?.length)
      || (target.assignment.dated_slot && !target.task.placement?.overrides[assignmentKey(target.assignment)]
        && slots.some((cell) => cell.period !== source.period && slotIsIncluded(source, cell)))
    if (fullDays) {
      const [firstDay, lastDay] = slot.day < source.day ? [slot.day, source.day] : [source.day, slot.day]
      return rangeBetween({ day: firstDay, period: "am" }, { day: lastDay, period: "pm" }, slots)
    }
    const anchor = { day: source.day, period: slot.period }
    return slot.day < anchor.day ? rangeBetween(slot, anchor, slots, slot.period)
      : rangeBetween(anchor, slot, slots, slot.period)
  }
  if (!source.through) return slot
  const occupied = slots.filter((cell) => slotIsIncluded(source, cell))
  const period = occupied.every((cell) => cell.period === source.period) ? slot.period : undefined
  const available = period ? slots.filter((cell) => cell.period === period) : slots
  const through = available[available.findIndex((cell) => slotKey(cell) === slotKey(slot)) + occupied.length - 1]
  return through ? rangeBetween(slot, through, slots, period) : null
}

function contiguousRanges(slots: Slot[], range: SlotRange): SlotRange[] {
  const occupied = slots.filter((slot) => slotIsIncluded(range, slot))
  const firstPeriod = occupied[0]?.period
  const period = occupied.every((slot) => slot.period === firstPeriod) ? firstPeriod : undefined
  const ranges: SlotRange[] = []
  let start: Slot | undefined
  let last: Slot | undefined
  for (const slot of period ? slots.filter((cell) => cell.period === period) : slots) {
    if (!slotIsIncluded(range, slot)) {
      if (start && last) ranges.push(rangeBetween(start, last, slots, period))
      start = last = undefined
    } else {
      start ??= slot
      last = slot
    }
  }
  if (start && last) ranges.push(rangeBetween(start, last, slots, period))
  return ranges
}
const noteSection = "px-jav-notes"
const allDepartments = "all-departments"

const userName = (user: UserLookup) => user.full_name || user.username || user.email
function weekDays(week: string) {
  return Array.from({ length: 5 }, (_, index) => {
    const date = new Date(`${week}T12:00:00Z`)
    date.setUTCDate(date.getUTCDate() + index)
    return date.toISOString().slice(0, 10)
  })
}

function arrangeWeek(week: string, cards: ShortTask[], roster: UserLookup[], departments: Department[], leaveCells: ReadonlyMap<string, unknown>) {
  const days = weekDays(week)
  const slots = weekSlots(days)
  const departmentById = new Map(departments.map((department) => [department.id, department]))
  const columnsByDepartment = new Map<string, Map<string, string>>()
  const departmentByUser = new Map<string, string>()
  function addColumn(department: string, id: string, name: string) {
    const columns = columnsByDepartment.get(department) ?? new Map<string, string>()
    columns.set(id, name)
    columnsByDepartment.set(department, columns)
  }
  for (const user of [...roster].sort((a, b) =>
    (a.weekly_planner_sort_order ?? Number.MAX_SAFE_INTEGER) - (b.weekly_planner_sort_order ?? Number.MAX_SAFE_INTEGER) ||
    userName(a).localeCompare(userName(b), "sq"))) {
    if (user.is_active === false || user.weekly_planner_hidden || !user.department_id) continue
    const department = user.department_id
    departmentByUser.set(user.id, department)
    addColumn(department, user.id, userName(user))
  }
  const unplaced: PlacedTask[] = []
  const manual = new Map<string, { column: string; range: SlotRange; entry: PlacedTask }[]>()
  for (const task of cards) {
    for (const assignment of task.assignments) {
      const completedDay = assignment.completed_day
      if (completedDay && completedDay < week) continue
      const saved = task.placement?.overrides[assignmentKey(assignment)]
      const planned: SlotRange = saved ?? assignment.dated_slot ?? assignment.start_slot
        ?? assignment.deadline_slot ?? { day: week, period: "am" }
      const owner = assignment.user_id
      const range = owner ? avoidLeave(planned, slots, (slot) => leaveCells.has(meetingCell(slot.day, slot.period, owner)), {
        fallback: Boolean(saved || !assignment.dated_slot),
        keepFallbackPeriods: !saved && Boolean(assignment.carry_over),
      }) : planned
      if (!range && assignment.dated_slot && !saved) continue
      const ranges = range ? contiguousRanges(slots, range) : []
      if (range && !ranges.length && range.excluded?.length) continue
      const column = assignment.user_id ?? ""
      const department = assignment.user_id ? departmentByUser.get(assignment.user_id) : task.department_id || (task.is_note ? noteSection : null)
      const entry = { task, assignments: [assignment], taskId: assignment.task_id, status: assignment.status }
      if (!department) {
        if (!assignment.date_only) unplaced.push(entry)
        continue
      }
      if (!column) addColumn(department, column, "Pa përgjegjës")
      if (!ranges.length) {
        unplaced.push(entry)
        continue
      }
      const entries = manual.get(department) ?? []
      for (const block of ranges) entries.push({ column, range: block, entry: { ...entry, range: block } })
      manual.set(department, entries)
    }
  }
  const sections = [...columnsByDepartment].map(([department, users]) => {
    const firstDayByAssignment = new Map<string, string>()
    const rows: DayRow[] = days.map((date) => {
      const row: DayRow = { day: date, periods: { am: new Map(), pm: new Map() } }
      for (const item of manual.get(department) ?? []) {
        const assignment = item.entry.assignments[0]
        if (assignment.completed_day && date > assignment.completed_day) continue
        for (const period of periods) {
          if (!slotIsIncluded(item.range, { day: date, period })) continue
          const key = assignmentKey(assignment)
          const firstDay = firstDayByAssignment.get(key) ?? date
          firstDayByAssignment.set(key, firstDay)
          const entry = { ...item.entry, repeated: !item.entry.task.is_note && date > firstDay }
          const cells = row.periods[period]
          const groups = cells.get(item.column) ?? []
          const groupId = item.entry.task.project_id ?? "standalone"
          const group = groups.find((entry) => entry.id === groupId)
          if (group) group.entries.push(entry)
          else groups.push({ id: groupId, title: item.entry.task.project_title ?? "", entries: [entry] })
          cells.set(item.column, groups)
        }
      }
      return row
    })
    return {
      id: department,
      name: department === noteSection ? "Shënime PX JAV" : formatDepartmentName(departmentById.get(department)?.name) || "Departamenti",
      columns: [...users], rows,
    }
  }).sort((a, b) => compareDepartments(departmentById.get(a.id), departmentById.get(b.id)))
  return { sections, unplaced }
}

const statusLabels: Record<string, string> = {
  TODO: "Për t’u bërë", IN_PROGRESS: "Në punë", DONE: "Kryer",
  WAITING_CLIENT: "Në pritje të klientit", WAITING_CONFIRMATION: "Në pritje të konfirmimit", PAUSED: "Pauzë",
}
const dateFormat = new Intl.DateTimeFormat("sq-AL", { day: "numeric", month: "short", timeZone: "Europe/Budapest" })
const slotLabel = ({ day, period }: Slot) => `${dateFormat.format(new Date(`${day}T12:00:00Z`))} ${period.toUpperCase()}`
const weekdayFormat = new Intl.DateTimeFormat("sq-AL", { weekday: "long", timeZone: "UTC" })
const confirmationFormat = new Intl.DateTimeFormat("sq-AL", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Budapest",
})
const root = (week: string) => `/weekly-planner-short/${week}`
const selectionKey = (task: ShortTask) => `${task.kind}/${task.reference_id}`
const meetingPeriod = (meeting: ShortExternalMeeting) => meeting.startTime && meeting.startTime >= "12:00" ? "pm" : "am"
const meetingCell = (day: string, period: Period, userId: string) => `${day}:${period}:${userId}`

function externalMeetingLabel(meeting: ShortExternalMeeting) {
  return `${meeting.startTime ?? "Pa orë"} · TAK EXT${meeting.occurrence?.status === "held" ? " · Mbajtur" : ""}`
}

const externalMeetingGroups = (shared: ShortExternalMeeting[], outside: ShortExternalMeeting[]) => [
  { title: "Takime externe për të gjithë", meetings: shared },
  { title: "Takime me përgjegjës jashtë tabelës", meetings: outside },
]

function ExternalMeetingCard({ meeting }: { meeting: ShortExternalMeeting }) {
  return (
    <Link href={`/meetings/${meeting.id}`} title={meeting.title}
      className="flex min-w-0 items-start gap-1.5 rounded border border-blue-300 bg-blue-50 px-1.5 py-1 text-xs text-blue-950 hover:border-blue-500 hover:bg-blue-100 dark:border-blue-700 dark:bg-blue-950/60 dark:text-blue-100 dark:hover:bg-blue-900/60">
      <CalendarDays className="mt-0.5 size-3.5 shrink-0" aria-hidden="true" />
      <span className="min-w-0">
        <span className="block font-medium tabular-nums">
          {externalMeetingLabel(meeting)}
        </span>
        <span className="block whitespace-normal [overflow-wrap:anywhere]">{meeting.title}</span>
      </span>
    </Link>
  )
}

function ExternalMeetingSidebar({ shared, outside }: {
  shared: ShortExternalMeeting[]
  outside: ShortExternalMeeting[]
}) {
  return (
    <section aria-label="Takimet externe" className="space-y-3">
      {externalMeetingGroups(shared, outside).filter((group) => group.meetings.length).map((group) => {
        const days = new Map<string, ShortExternalMeeting[]>()
        for (const meeting of group.meetings) {
          const entries = days.get(meeting.date) ?? []
          entries.push(meeting)
          days.set(meeting.date, entries)
        }
        return (
          <section key={group.title} className="space-y-3 rounded-lg border bg-muted/30 p-3">
            <h3 className="text-sm font-semibold">{group.title}</h3>
            {[...days].map(([date, meetings]) => {
              const day = new Date(`${date}T12:00:00Z`)
              return (
                <div key={date} className="space-y-1">
                  <h4 className="text-xs font-medium capitalize text-muted-foreground">
                    {weekdayFormat.format(day)} · {dateFormat.format(day)}
                  </h4>
                  {meetings.map((meeting) => <ExternalMeetingCard key={meeting.id} meeting={meeting} />)}
                </div>
              )
            })}
          </section>
        )
      })}
    </section>
  )
}

const taskPageSize = 100

function CurrentTaskList({ owner, apiFetch, week, today, days, planned, busy, readOnly, onDrag, onPlace }: {
  owner: UserLookup; apiFetch: ApiFetch; week: string; today: string; days: string[]; planned: Set<string>; busy: boolean; readOnly: boolean
  onDrag: (target: DragTarget | null) => void
  onPlace: (target: SidebarTask, slot: Slot) => void
}) {
  const [result, setResult] = useState<CurrentTask[] | "error" | null>(null)
  const [retry, setRetry] = useState(0)

  useEffect(() => {
    let controller: AbortController | undefined
    async function loadTasks(signal: AbortSignal) {
      const tasks = new Map<string, CurrentTask>()
      for (let offset = 0; !signal.aborted; offset += taskPageSize) {
        const response = await apiFetch(
          `${root(week)}/current-tasks/${owner.id}?limit=${taskPageSize}&offset=${offset}`, { signal },
        )
        if (!response.ok) throw new Error()
        const items = await response.json() as CurrentTask[]
        for (const task of items) tasks.set(task.id, task)
        if (items.length < taskPageSize) break
      }
      if (!signal.aborted) setResult([...tasks.values()])
    }
    function refresh() {
      controller?.abort()
      controller = new AbortController()
      const { signal } = controller
      void loadTasks(signal).catch(() => { if (!signal.aborted) setResult("error") })
    }
    refresh()
    window.addEventListener("focus", refresh)
    return () => { controller?.abort(); window.removeEventListener("focus", refresh) }
  }, [apiFetch, owner.id, retry, week, today])

  return (
    <>
      <ul className="space-y-1">
        {Array.isArray(result) && result.map((task) => {
          const target = { taskId: task.id, ownerId: owner.id, column: `${owner.department_id}:${owner.id}` }
          const title = getPlainMarkedText(task.title.replace(/<br\s*\/?>|<\/(?:p|div)>/gi, "\n"))
            .split(/\r?\n/).find((line) => line.trim())?.trim() || "Detyrë pa titull"
          return (
            <li key={task.id} draggable={!busy && !readOnly}
              className={cn("flex items-center gap-1 rounded border bg-background p-1.5 text-xs", !readOnly && "cursor-grab active:cursor-grabbing")}
              onDragStart={(event) => {
                if (busy || readOnly) { event.preventDefault(); return }
                event.dataTransfer.effectAllowed = "copy"
                event.dataTransfer.setData("text/plain", task.id)
                onDrag(target)
              }}
              onDragEnd={() => onDrag(null)}>
              {!readOnly && <GripVertical className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />}
              <div className="min-w-0 flex-1">
                <Link href={`/tasks/${task.id}`} draggable={false}
                  className="block whitespace-normal font-medium [overflow-wrap:anywhere] hover:underline">{title}</Link>
                {planned.has(task.id) && <span className="text-muted-foreground">Në plan</span>}
              </div>
              {!readOnly && <DropdownMenu>
                <DropdownMenuTrigger asChild>
                  <button type="button" disabled={busy} className="shrink-0 rounded p-1 hover:bg-muted"
                    aria-label={`Vendose në plan: ${title}`} title="Zgjidh ditën dhe periudhën">
                    <CalendarDays className="size-4" aria-hidden="true" />
                  </button>
                </DropdownMenuTrigger>
                <DropdownMenuContent align="end">
                  {days.flatMap((day) => periods.map((period) => (
                    <DropdownMenuItem key={slotKey({ day, period })} onSelect={() => onPlace(target, { day, period })}>
                      {weekdayFormat.format(new Date(`${day}T12:00:00Z`))} · {period.toUpperCase()}
                    </DropdownMenuItem>
                  )))}
                </DropdownMenuContent>
              </DropdownMenu>}
            </li>
          )
        })}
      </ul>
      {result === null && <p role="status" className="text-xs text-muted-foreground">Duke ngarkuar detyrat…</p>}
      {result === "error" && <Button type="button" variant="outline" size="sm"
        onClick={() => { setResult(null); setRetry((value) => value + 1) }}>Provo përsëri</Button>}
      {Array.isArray(result) && result.length === 0 && <p className="text-xs text-muted-foreground">S’ka detyra aktive.</p>}
    </>
  )
}

async function addToShort(apiFetch: ApiFetch, week: string, id: string) {
  const response = await apiFetch(`${root(week)}/plan/tasks/${id}`, { method: "PUT" })
  if (!response.ok) {
    const error = await response.json().catch(() => null)
    throw new Error(typeof error?.detail === "string" ? error.detail : "Detyra nuk u shtua në planin Short.")
  }
}

export function AddToWeeklyShortButton({ apiFetch, taskId, week }: {
  apiFetch: ApiFetch
  taskId: string
  week: string
}) {
  const [saving, setSaving] = useState(false)
  const label = "Shto te plani Short"
  return (
    <Button type="button" variant="outline"
      disabled={saving}
      onClick={async (event) => {
        event.stopPropagation()
        setSaving(true)
        try {
          await addToShort(apiFetch, week, taskId)
          toast.success("Detyra është në planin Short.", {
            action: { label: "Hap planin", onClick: () => window.location.assign(`/weekly-planner-short?week=${week}#confirmed-week-plan`) },
          })
        } catch (error) {
          toast.error(error instanceof Error ? error.message : "Detyra nuk u shtua në planin Short.")
        } finally {
          setSaving(false)
        }
      }}>
      <Plus aria-hidden="true" />{label}
    </Button>
  )
}

function shortTaskHeading(task: ShortTask) {
  const title = getPlainMarkedText(task.title.replace(/<br\s*\/?>|<\/(?:p|div)>/gi, "\n"))
  return title.split(/\r?\n/).find((line) => line.trim())?.trim() || "Detyrë pa titull"
}

function shortTaskFlags({ task, assignments, taskId }: PlacedTask) {
  const markerAssignment = assignments.find((entry) => entry.task_id === taskId)
  const deadlineImportant = assignments.some((entry) => entry.is_deadline_important ?? task.is_deadline_important)
  const flags = [
    [assignments.some((entry) => entry.eight_am), "08:00", "border-red-300 bg-red-50 text-red-800"],
    [deadlineImportant, "DEADLINE", "border-red-200 bg-red-50 text-red-800"],
    [assignments.some((entry) => entry.urgent) && !splitTaskMarkers(markerAssignment?.one_h_marker).includes("CLIENT_URGENT"), "!!!", "border-red-300 bg-red-50 text-red-800"],
    [task.is_bllok, "BLL", "border-red-200 bg-red-50 text-red-800"],
    [task.is_r1, "R1", "border-indigo-200 bg-indigo-50 text-indigo-800"],
    [task.is_1h_report, "1H", "border-amber-200 bg-amber-50 text-amber-800"],
  ] as const
  return { markerAssignment, deadlineImportant, flags }
}

const outputStatusFills: Record<string, string> = {
  TODO: "FFC4ED", IN_PROGRESS: "FFFF00", DONE: "C4FDC4",
  WAITING_CLIENT: "E2C15B", WAITING_CONFIRMATION: "CCFBF1", PAUSED: "CBD5E1",
}

function shortTaskOutput(entry: PlacedTask, products?: string, print?: { week: string; number: number }): ShortPlanOutputItem {
  const { task, status } = entry
  const { markerAssignment, deadlineImportant, flags } = shortTaskFlags(entry)
  const isNew = print && isTaskNewForWeek(markerAssignment?.created_at, print.week)
  const details = [
    ...flags.filter(([enabled]) => enabled).map(([, label]) => label),
    taskMarkerLabel(markerAssignment?.one_h_marker, markerAssignment?.one_h_marker_by_ga),
    task.note_task_type,
    products,
    isNew && "NEW",
    markerAssignment?.due_date && `Afati ${dateFormat.format(new Date(markerAssignment.due_date))}`,
  ].filter(Boolean)
  const heading = shortTaskHeading(task)
  const emailNote = task.is_note && isEmailNoteText(heading)
  return {
    text: [print ? `${print.number}. ${heading}` : heading, emailNote && emailNoteTitleKind(heading), details.join(" · ")].filter(Boolean).join("\n"),
    email_note: emailNote || undefined,
    from_claude: task.is_note ? task.from_claude : markerAssignment?.from_claude,
    claude_read: task.claude_read ?? undefined,
    text_color: entry.repeated ? "9CA3AF" : undefined,
    fill: task.is_note ? (task.claude_read ? "F8FAFC" : "E0F2FE")
      : print && status === "PAUSED" ? outputStatusFills.PAUSED
      : deadlineImportant && status !== "DONE" ? "FECACA"
      : isNew && status === "TODO" ? "DBEAFE"
      : isNew && status === "DONE" && !deadlineImportant ? "6EE7B7"
      : outputStatusFills[status],
  }
}

function shortMeetingOutput(meeting: ShortExternalMeeting): ShortPlanOutputItem {
  return { text: `${externalMeetingLabel(meeting)}\n${meeting.title}`, fill: "DBEAFE" }
}

function shortOutputDay(day: string) {
  const date = new Date(`${day}T12:00:00Z`)
  return `${weekdayFormat.format(date)} · ${dateFormat.format(date)}`
}

function ShortCard({ entry, products, busy, onRemove, showOwner = false,
  week, days, moveTarget, onDragStart, onDragEnd, onFillStart, onMove, onEditTask, onNoteType, onAddAssignees, onSourceSaved }: {
  entry: PlacedTask; products?: string; busy: boolean; onRemove?: () => void; showOwner?: boolean
  week: string; days: string[]; moveTarget: MoveTarget | null
  onDragStart: (target: MoveTarget) => void; onDragEnd: () => void
  onFillStart: (event: React.PointerEvent<HTMLSpanElement>, target: MoveTarget) => void
  onMove: (target: MoveTarget, slot: Slot) => void
  onEditTask: (taskId: string) => void
  onNoteType: (id: string, type: PxJavPlanningBrief["lloji_det"]) => void
  onAddAssignees?: () => void
  onSourceSaved: () => void
}) {
  const [addMenuOpen, setAddMenuOpen] = useState(false)
  const { task, assignments, taskId, status, range } = entry
  const { markerAssignment, deadlineImportant, flags } = shortTaskFlags(entry)
  const heading = shortTaskHeading(task)
  const isPxNote = task.kind === "px_note"
  const noteHref = `/ga-ka-notes#ga-note-content-${task.reference_id}`
  const createTaskHref = `/ga-ka-notes?${new URLSearchParams({
    taskFor: task.reference_id, quick: "1", returnTo: `/weekly-planner-short?week=${week}#confirmed-week-plan`,
  })}`
  const noteSchedule = range && (range.through ? `${slotLabel(range)} – ${slotLabel(range.through)}` : slotLabel(range))
  const color = task.is_note ? (task.claude_read
      ? "border-slate-300 bg-slate-50 text-slate-900"
      : "border-sky-300 bg-sky-50 text-sky-950 dark:border-sky-700 dark:bg-sky-950 dark:text-sky-100")
    : deadlineImportant && status !== "DONE"
    ? "border-red-800 bg-red-600 text-white"
    : weeklyPlannerStatusClasses(status)
  return (
    <li className={cn("relative min-w-0 rounded border px-1.5 py-0.5 text-xs", color, moveTarget && "cursor-grab",
      entry.repeated && "text-[#9ca3af]! [&_*]:text-[#9ca3af]! [&_[data-task-marker-id]]:grayscale")}
      draggable={Boolean(moveTarget) && !busy}
      onDragStart={(event) => {
        if (!moveTarget || busy) { event.preventDefault(); return }
        event.dataTransfer.effectAllowed = "move"
        event.dataTransfer.setData("text/plain", assignmentKey(moveTarget.assignment))
        onDragStart(moveTarget)
      }}
      onDragEnd={onDragEnd}>
      <div className="space-y-0.5">
        <div className="flex items-start justify-between gap-1">
          <Link draggable={false} className="min-w-0 text-sm font-bold leading-tight [overflow-wrap:anywhere] hover:underline" title={heading}
            href={isPxNote ? noteHref : task.is_note ? `/next-week-plan#ga-note-content-${task.reference_id}` : `/tasks/${taskId}`}>
            {task.is_note && isEmailNoteText(heading) ? <EmailNoteTitle title={heading} kind={emailNoteTitleKind(heading)} /> : heading}
            {isPxNote && noteSchedule && <span className="ml-1 text-xs font-normal">· {noteSchedule}</span>}
          </Link>
          {onRemove && <button type="button" className="inline-flex size-5 shrink-0 cursor-pointer items-center justify-center rounded hover:bg-black/10 focus-visible:outline focus-visible:outline-2 disabled:cursor-default disabled:opacity-50 dark:hover:bg-white/15"
            aria-label={`${moveTarget?.slot ? "Hiqe nga kjo qelizë" : "Hiqe nga plani Short"}: ${heading}`}
            title={moveTarget?.slot ? "Hiqe vetëm nga kjo qelizë" : "Hiqe përzgjedhjen nga plani"} disabled={busy} onClick={onRemove}>
            <X className="size-3.5" aria-hidden="true" />
          </button>}
        </div>
        <div className="flex flex-wrap items-center gap-0.5">
          {isPxNote && <Link draggable={false} className="rounded px-1 py-0.5 font-medium underline-offset-2 hover:underline"
            href={task.converted_task_id ? `/tasks/${task.converted_task_id}` : createTaskHref}>
            {task.converted_task_id ? "Hap detyrën" : "Krijo detyrë"}
          </Link>}
          {flags.map(([enabled, label, style]) => enabled && <span key={label}
            className={cn("rounded-full border px-1 text-[10px] font-medium", style)}>{label}</span>)}
          {(task.is_note ? task.from_claude : markerAssignment?.from_claude) && <ClaudeSourceBadge read={task.claude_read ?? undefined} />}
          {markerAssignment?.date_only && !task.placement?.overrides[assignmentKey(markerAssignment)] &&
            <span className="rounded bg-black/10 px-1.5 py-0.5"
              title="Shfaqet sipas datave të detyrës. Vendosja manuale ruhet në planin Short.">Nga datat</span>}
          {products && <span className="whitespace-nowrap rounded bg-black/10 px-1.5 py-0.5 text-xs font-semibold tabular-nums">{products}</span>}
          <TaskOneHMarkerEditor taskId={task.is_note ? undefined : taskId}
            noteId={task.is_note ? task.reference_id : undefined} noteSource={isPxNote ? "ga-notes" : "plan-notes"}
            marker={markerAssignment?.one_h_marker} markerByGa={markerAssignment?.one_h_marker_by_ga}
            markerComment={markerAssignment?.one_h_marker_comment ?? null} onSaved={onSourceSaved}
            className="h-5 min-w-9 px-1 text-[10px]" />
          {!task.is_note ? (
            <button type="button" disabled={busy} onClick={() => onEditTask(taskId)}
              className="rounded px-1 py-0.5 font-medium hover:bg-black/10" aria-label={`Ndrysho llojin e detyrës: ${heading}`}>
              Lloji
            </button>
          ) : onAddAssignees && <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" disabled={busy} className="rounded px-1 py-0.5 font-medium hover:bg-black/10"
                aria-label={`Ndrysho llojin e detyrës: ${heading}`}>{task.note_task_type || "Lloji"}</button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="start">
              {(["1H", "P", "BLLOK", "R1", null] as const).map((value) => (
                <DropdownMenuItem key={value ?? "none"} onSelect={() => onNoteType(task.reference_id, value)}>
                  {value ?? "Pa lloj"}{task.note_task_type === value ? " ✓" : ""}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>}
          {onAddAssignees && <button type="button" disabled={busy} onClick={onAddAssignees}
            className="inline-flex items-center gap-0.5 rounded px-1 py-0.5 font-medium hover:bg-black/10"
            aria-label={`Cakto edhe te një person tjetër: ${heading}`}>
            <Plus className="size-3" aria-hidden="true" /> Cakto edhe te…
          </button>}
          {moveTarget && !moveTarget.slot && <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <button type="button" aria-label={`Planifiko: ${heading}`} disabled={busy}
                title="Zgjidh ditën dhe periudhën"
                className="inline-flex cursor-grab items-center gap-0.5 rounded px-1 py-0.5 font-medium hover:bg-black/10 active:cursor-grabbing">
                <GripVertical className="size-3.5" aria-hidden="true" />
                Planifiko
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {days.flatMap((day) => periods.map((period) => (
                <DropdownMenuItem key={`${day}:${period}`}
                  onSelect={() => onMove(moveTarget, { day, period })}>
                  {weekdayFormat.format(new Date(`${day}T12:00:00Z`))} · {period.toUpperCase()}
                </DropdownMenuItem>
              )))}
            </DropdownMenuContent>
          </DropdownMenu>}
          {/* Open on click so the menu cannot intercept the start of a native drag. */}
          {moveTarget?.slot && <DropdownMenu open={addMenuOpen} onOpenChange={setAddMenuOpen}>
            <DropdownMenuTrigger asChild>
              <button type="button" aria-label={`Shto interval: ${heading}`} disabled={busy} draggable={!busy}
                title="Tërhiq ose zgjidh një qelizë për të shtuar një interval"
                className="inline-flex cursor-copy items-center gap-0.5 rounded px-1 py-0.5 font-medium hover:bg-black/10"
                onPointerDownCapture={(event) => event.stopPropagation()}
                onClick={() => setAddMenuOpen((open) => !open)}
                onDragStart={(event) => {
                  event.stopPropagation()
                  if (busy) { event.preventDefault(); return }
                  event.dataTransfer.effectAllowed = "copy"
                  event.dataTransfer.setData("text/plain", assignmentKey(moveTarget.assignment))
                  onDragStart({ ...moveTarget, append: true })
                }}
                onDragEnd={(event) => { event.stopPropagation(); onDragEnd() }}>
                <Plus className="size-3.5" aria-hidden="true" />
                Shto interval
              </button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end">
              {weekSlots(days).map((slot) => (
                <DropdownMenuItem key={slotKey(slot)}
                  disabled={Boolean(moveTarget.range && slotIsIncluded(moveTarget.range, slot))}
                  onSelect={() => onMove({ ...moveTarget, append: true }, slot)}>
                  {weekdayFormat.format(new Date(`${slot.day}T12:00:00Z`))} · {slot.period.toUpperCase()}
                </DropdownMenuItem>
              ))}
            </DropdownMenuContent>
          </DropdownMenu>}
        </div>
      </div>
      {showOwner && task.project_title && <p className="[overflow-wrap:anywhere]">{task.project_title}</p>}
      {assignments.length > 0 && <ul className="space-y-0.5">
        {assignments.map((entry) => {
          const displayedStatus = showOwner ? entry.status : status
          return (
            <li key={assignmentKey(entry)} className="flex flex-wrap gap-x-1.5">
              {showOwner && (entry.task_id === taskId ? <span>{entry.name ?? "Pa përgjegjës"}</span>
                : <Link className="underline underline-offset-2" href={`/tasks/${entry.task_id}`}>{entry.name ?? "Pa përgjegjës"}</Link>)}
              <span>{entry.due_date ? `Afati ${dateFormat.format(new Date(entry.due_date))}` : "Pa afat"}</span>
              {task.is_note
                ? <span>· {isPxNote ? "PX Notes" : "PX JAV"}</span>
                : <span className="sr-only">{statusLabels[displayedStatus] ?? displayedStatus}</span>}
            </li>
          )
        })}
      </ul>}
      {moveTarget?.slot && moveTarget.range &&
        slotKey(moveTarget.slot) === slotKey(moveTarget.range.through ?? moveTarget.range) && (
        <span title="Tërhiq për ta shtrirë në disa qeliza"
          className="absolute -bottom-px -right-px grid size-5 touch-none select-none cursor-crosshair place-items-end p-0.5"
          onPointerDown={(event) => { if (!busy) onFillStart(event, moveTarget) }}
          onClick={(event) => event.stopPropagation()}>
          <span className={cn("size-2.5 rounded-[1px] border border-white", entry.repeated ? "bg-[#9ca3af]" : "bg-blue-700")} />
        </span>
      )}
    </li>
  )
}

export function ShortTaskPicker({ week, linking = false, busy = false, revision = 0, onChoose, onClose }: {
  week: string
  linking?: boolean
  busy?: boolean
  revision?: number
  onChoose: (task: { task_id: string; title: string }) => void
  onClose: () => void
}) {
  const { apiFetch } = useAuth()
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<ShortTask[] | "error" | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const params = new URLSearchParams({ q: query.trim(), include_selected: String(linking) })
        const response = await apiFetch(`${root(week)}/task-candidates?${params}`, { signal: controller.signal })
        if (!response.ok) throw new Error()
        const items = await response.json() as ShortTask[]
        if (!controller.signal.aborted) setResults(items)
      } catch {
        if (!controller.signal.aborted) setResults("error")
      }
    }, 200)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [apiFetch, linking, query, revision, week])

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !busy) onClose() }}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{linking ? "Lidh një detyrë me vendimin" : "Shto detyrë në planin Short"}</DialogTitle>
          <DialogDescription>Kërko sipas titullit, projektit ose përgjegjësit.</DialogDescription>
        </DialogHeader>
        <Input aria-label="Kërko detyrë" value={query} maxLength={160} onChange={(event) => {
          setResults(null)
          setQuery(event.target.value)
        }} />
        {results === "error" ? <p role="alert" className="text-sm">Kërkimi dështoi. Provo përsëri.</p>
          : results === null ? <p role="status" className="text-sm text-muted-foreground">Duke kërkuar…</p>
            : results.length === 0 ? <p className="text-sm text-muted-foreground">S’u gjetën detyra.</p>
              : <ul className="max-h-80 divide-y overflow-y-auto">
                {results.map((task) => (
                  <li key={selectionKey(task)} className="flex items-center gap-2 py-2">
                    <div className="min-w-0 flex-1 break-words">
                      <p className="text-sm font-medium">
                        {task.is_note && isEmailNoteText(task.title)
                          ? <EmailNoteTitle title={getPlainMarkedText(task.title)} kind={emailNoteTitleKind(task.title)} />
                          : getPlainMarkedText(task.title)}
                        {task.from_claude && <> <ClaudeSourceBadge read={task.claude_read ?? undefined} /></>}
                      </p>
                      <p className="text-xs text-muted-foreground">{[task.project_title, ...task.assignments.map((entry) => entry.name)].filter(Boolean).join(" · ")}</p>
                    </div>
                    <Button type="button" size="sm" variant="outline"
                      aria-label={`${linking ? "Zgjidh" : "Shto"} ${getPlainMarkedText(task.title)}`}
                      disabled={busy} onClick={() => onChoose(task)}>{linking ? "Zgjidh" : "Shto"}</Button>
                  </li>
                ))}
              </ul>}
      </DialogContent>
    </Dialog>
  )
}

export function WeeklyPlannerShortPlan({ week, today, externalMeetings, pxJavNotes, onPxJavPlaced, confirmations, canManage, onConfirmation,
  selectionRevision }: {
  week: string
  today: string
  externalMeetings?: ShortExternalMeeting[] | "error"
  pxJavNotes?: SidebarNote[] | "error"
  onPxJavPlaced: (id: string) => Promise<void>
  confirmations: Record<string, ShortWeekConfirmation> | undefined
  canManage: boolean
  onConfirmation: (departmentId: string, confirmation: ShortWeekConfirmation) => void
  selectionRevision: number
}) {
  const { apiFetch, user } = useAuth()
  const [cards, setCards] = useState<ShortTask[]>([])
  const [editingTask, setEditingTask] = useState<Task | null>(null)
  const [assigneeCard, setAssigneeCard] = useState<PlacedTask | null>(null)
  const [newAssignees, setNewAssignees] = useState<string[]>([])
  const [departments, setDepartments] = useState<Department[]>([])
  const [roster, setRoster] = useState<UserLookup[]>([])
  const [tableFailed, setTableFailed] = useState(false)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [leaveBlocks, setLeaveBlocks] = useState<LeaveBlock[] | null>(null)
  const [exporting, setExporting] = useState(false)
  const [generatingPng, setGeneratingPng] = useState(false)
  const [png, setPng] = useState<{ url: string; width: number; height: number; department: string } | null>(null)
  const pngRequest = useRef<AbortController | null>(null)
  useEffect(() => () => pngRequest.current?.abort(), [])
  const pngUrl = png?.url
  useEffect(() => {
    if (pngUrl) return () => URL.revokeObjectURL(pngUrl)
  }, [pngUrl])
  const [revision, setRevision] = useState(0)
  const needsWeeklyTable = cards.some(card => card.project_id && card.assignments.some(a => !a.planner_products))
  const { labels: productLabels, ready: productLabelsReady } = useWeeklyPlannerProductLabels(
    apiFetch, week, Boolean(user) && needsWeeklyTable, revision + selectionRevision, true
  )
  const productsForEntry = (entry: PlacedTask, day?: string) => {
    const assignment = entry.assignments.find((item) => item.task_id === entry.taskId)
    const daily = day && assignment?.products_by_day?.[day]
    const planned = day && assignment?.planner_products?.[day]
    if (planned) return formatTaskProducts(planned, {
      project_title: entry.task.project_title, project_type: planned.project_type,
    }, planned.department_name) ?? undefined
    return taskProductLabel(productLabels, entry.taskId, day, assignment?.user_id)
      ?? (daily ? formatTaskProducts({ total_products: daily[0], completed_products: daily[1] }) : null)
      ?? (assignment ? formatTaskProducts(assignment) ?? undefined : undefined)
  }
  const [open, setOpen] = useState(false)
  const [cellNote, setCellNote] = useState<CellNote | null>(null)
  const cellNoteLastSlot: Slot | null = cellNote?.startPeriods.length ? {
    day: cellNote.startDay, period: cellNote.startPeriods.includes("pm") ? "pm" : "am",
  } : null
  const cellNoteDueTooEarly = Boolean(cellNote?.due.day && cellNoteLastSlot && slotKey(cellNote.due) < slotKey(cellNoteLastSlot))
  const [notePlacement, setNotePlacement] = useState<{ note: SidebarNote; ownerId: string; slot: Slot } | null>(null)
  const [pending, setPending] = useState<string | null>(null)
  const [taskOwnerId, setTaskOwnerId] = useState("")
  const [selectedDepartment, setSelectedDepartment] = useState("")
  const departmentReadOnly = (id: string | null | undefined) => !confirmations || Boolean(id && confirmations[id]?.confirmed_at)
  const readOnly = departmentReadOnly(selectedDepartment)
  const [departmentPickerOpen, setDepartmentPickerOpen] = useState(false)
  const planRef = useRef<HTMLElement>(null)
  const tableAreaRef = useRef<HTMLDivElement>(null)
  const revealPlan = useRef(false)
  const [tableFitsViewport, setTableFitsViewport] = useState(false)
  const [dragged, setDragged] = useState<DragTarget | null>(null)
  const [dragHover, setDragHover] = useState<{ column: string; slot: Slot } | null>(null)
  const dragTarget = useRef<DragTarget | null>(null)
  const fillListeners = useRef<AbortController | null>(null)
  function markDrag(target: DragTarget | null) {
    dragTarget.current = target
    setDragged(target)
    setDragHover(null)
  }

  useEffect(() => () => fillListeners.current?.abort(), [week])

  useEffect(() => {
    const controller = new AbortController()
    let requestNumber = 0
    async function load() {
      const request = ++requestNumber
      const isCurrent = () => !controller.signal.aborted && request === requestNumber
      try {
        const response = await apiFetch(`${root(week)}/plan`, { signal: controller.signal })
        if (!response.ok) throw new Error()
        const items = await response.json() as ShortTask[]
        const [directory, teams] = await Promise.allSettled([
          fetchUsersLookupCached(apiFetch).then((users) => {
            if (!users) throw new Error()
            return users as UserLookup[]
          }),
          apiFetch("/departments", { signal: controller.signal }).then(async (reply) => {
            if (!reply.ok) throw new Error()
            return await reply.json() as Department[]
          }),
        ])
        if (isCurrent()) {
          setCards(items)
          if (directory.status === "fulfilled") setRoster(directory.value)
          if (teams.status === "fulfilled") setDepartments(teams.value)
          setTableFailed([directory, teams].some((result) => result.status === "rejected"))
          setFailed(false)
        }
      } catch {
        if (isCurrent()) setFailed(true)
      } finally {
        if (isCurrent()) setLoading(false)
      }
    }
    void load()
    window.addEventListener("focus", load)
    return () => { controller.abort(); window.removeEventListener("focus", load) }
  }, [apiFetch, week, today, revision, selectionRevision])

  useEffect(() => {
    const controller = new AbortController()
    const end = weekDays(week)[4]
    async function loadLeave() {
      try {
        const response = await apiFetch(
          `/common-entries/blocks?start=${week}&end=${end}&include_company_holidays=true`,
          { signal: controller.signal },
        )
        if (!response.ok) throw new Error()
        const blocks = await response.json() as LeaveBlock[]
        if (!controller.signal.aborted) setLeaveBlocks(blocks)
      } catch {
        if (!controller.signal.aborted) setLeaveBlocks([])
      }
    }
    void loadLeave()
    return () => controller.abort()
  }, [apiFetch, week])

  const sourceSaved = () => setRevision((value) => value + 1)

  async function openTaskEditor(id: string) {
    if (pending) return
    setPending(id)
    try {
      const response = await apiFetch(`/tasks/${id}`)
      if (!response.ok) throw new Error()
      setEditingTask(await response.json() as Task)
    } catch {
      toast.error("Detyra nuk u hap. Provo përsëri.")
    } finally {
      setPending(null)
    }
  }

  async function saveCardOptions(entry: PlacedTask, options: {
    add_user_ids?: string[]
    note_task_type?: PxJavPlanningBrief["lloji_det"]
  }) {
    if (pending) return
    setPending(entry.taskId)
    try {
      const selected = entry.assignments.find((assignment) => assignment.task_id === entry.taskId)
      const response = await apiFetch(`${root(week)}/plan/${selectionKey(entry.task)}/card-options`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ task_id: entry.taskId, user_id: selected?.user_id, ...options }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Ndryshimi nuk u ruajt. Provo përsëri.")
      }
      if (options.add_user_ids) setAssigneeCard(null)
      sourceSaved()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Ndryshimi nuk u ruajt. Provo përsëri.")
    } finally {
      setPending(null)
    }
  }

  async function update(task: Pick<ShortTask, "task_id">, removeKey?: string) {
    if (pending || readOnly) return
    setPending(task.task_id)
    try {
      if (!removeKey) {
        await addToShort(apiFetch, week, task.task_id)
      } else {
        const response = await apiFetch(`${root(week)}/plan/${removeKey}`, { method: "DELETE" })
        if (!response.ok) {
          const error = await response.json().catch(() => null)
          throw new Error(typeof error?.detail === "string" ? error.detail : "Detyra nuk u hoq nga plani Short.")
        }
      }
      setRevision((value) => value + 1)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Ndryshimi nuk u ruajt.")
    } finally {
      setPending(null)
    }
  }

  async function move(target: MoveTarget, slot: Slot, removeSlot = false) {
    if (pending || departmentReadOnly(target.column.split(":")[0])
        || (!removeSlot && target.slot && slotKey(target.slot) === slotKey(slot))) return
    const source = !removeSlot && !target.append ? target.range : undefined
    const range = removeSlot ? slot : dragDestination(target, slot, weekSlots(weekDays(week)))
    if (!range) {
      toast.error("Intervali duhet të përfundojë brenda javës.")
      return
    }
    const key = selectionKey(target.task)
    setPending(key)
    try {
      const response = await apiFetch(`${root(week)}/plan/${key}/placement`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          ...range, task_id: target.assignment.task_id, user_id: target.assignment.user_id,
          source, append: target.append, remove_slot: removeSlot,
        }),
      })
      if (response.status === 503 || response.status === 409) {
        const error = await response.json().catch(() => null)
        if (typeof error?.detail === "string") {
          toast.error(error.detail)
          return
        }
      }
      if (!response.ok) throw new Error()
      const placement = await response.json() as ShortTask["placement"]
      setCards((items) => items.map((item) => selectionKey(item) === key ? { ...item, placement } : item))
      if (removeSlot || target.task.kind === "px_note") setRevision((value) => value + 1)
      else if (target.task.project_id && needsWeeklyTable) setRevision((value) => value + 1)
    } catch {
      toast.error(removeSlot ? "Detyra nuk u hoq nga kjo qelizë." : "Ndryshimi i intervalit nuk u ruajt.")
    } finally {
      setPending(null)
    }
  }

  async function saveCellNote(event: React.FormEvent) {
    event.preventDefault()
    if (!cellNote || !cellNote.startPeriods.length || !cellNote.content.trim() || !days.includes(cellNote.startDay) ||
        cellNoteDueTooEarly || pending || departmentReadOnly(roster.find(({ id }) => id === cellNote.ownerId)?.department_id)) return
    setPending(cellNote.id)
    try {
      const response = await apiFetch(`${root(week)}/plan/px-notes`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ day: cellNote.startDay, period: cellNote.startPeriods.includes("am") ? "am" : "pm",
          all_day: cellNote.startPeriods.length === periods.length, due: cellNote.due.day ? cellNote.due : undefined, id: cellNote.id,
          user_id: cellNote.ownerId, content: cellNote.content.trim() }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Shënimi nuk u ruajt.")
      }
      setCellNote(null)
      setRevision((value) => value + 1)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Shënimi nuk u ruajt.")
    } finally {
      setPending(null)
    }
  }

  async function placeCurrentTask(target: SidebarTask, slot: Slot) {
    if (pending || departmentReadOnly(target.column.split(":")[0])) return
    setPending(target.taskId)
    try {
      const response = await apiFetch(`${root(week)}/plan/tasks/${target.taskId}/slot`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ ...slot, user_id: target.ownerId, append: true }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Detyra nuk u vendos në plan.")
      }
      setRevision((value) => value + 1)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Detyra nuk u vendos në plan.")
    } finally {
      setPending(null)
    }
  }

  async function placePxJavNote(noteId: string, ownerId: string, slot: Slot) {
    if (pending || !ownerId || departmentReadOnly(roster.find(({ id }) => id === ownerId)?.department_id)) return
    setPending(noteId)
    try {
      const response = await apiFetch(`${root(week)}/plan/px-jav-notes/${noteId}`, {
        method: "PUT", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ user_ids: [ownerId], slot }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Shënimi nuk u vendos në plan.")
      }
      setNotePlacement(null)
      setRevision((value) => value + 1)
      void onPxJavPlaced(noteId).catch(() => undefined)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Shënimi nuk u vendos në plan.")
    } finally {
      setPending(null)
    }
  }

  async function changeConfirmation(departmentId: string) {
    if (!confirmations || pending || (!canManage && user?.department_id !== departmentId)) return
    const confirmed = Boolean(confirmations[departmentId]?.confirmed_at)
    if (confirmed && !canManage) return
    setPending(departmentId)
    try {
      const response = await apiFetch(`${root(week)}/confirmation?department_id=${encodeURIComponent(departmentId)}`, {
        method: confirmed ? "DELETE" : "PUT",
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Statusi i javës nuk u ruajt.")
      }
      onConfirmation(departmentId, await response.json() as ShortWeekConfirmation)
      setRevision((value) => value + 1)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Statusi i javës nuk u ruajt.")
    } finally {
      setPending(null)
    }
  }

  const days = weekDays(week)
  const slots = weekSlots(days)
  const leaveCells = useMemo(() => {
    const cells = new Map<string, LeaveBlock>()
    const workdays = weekDays(week)
    for (const block of leaveBlocks ?? []) {
      const coveredDays = workdays.filter((day) => day >= block.start_date && day <= block.end_date)
      const coveredPeriods = leavePeriods(block)
      for (const day of coveredDays) {
        for (const period of coveredPeriods) {
          const key = meetingCell(day, period, block.user_id)
          if (!cells.has(key)) cells.set(key, block)
        }
      }
    }
    return cells
  }, [leaveBlocks, week])
  const dragPreview = dragged && dragHover ? dragDestination(dragged, dragSlot(dragged, dragHover.slot), slots) : null
  const { sections, unplaced } = useMemo(() => arrangeWeek(week, cards, roster, departments, leaveCells),
    [week, cards, roster, departments, leaveCells])
  const { meetingsByCell, sharedMeetings, outsideMeetings, meetingDaysByUser } = useMemo(() => {
    const users = new Set(sections.flatMap((section) => section.columns.map(([id]) => id)))
    const meetingsByCell = new Map<string, ShortExternalMeeting[]>()
    const meetingDaysByUser = new Map<string, Set<string>>()
    const sharedMeetings: ShortExternalMeeting[] = []
    const outsideMeetings: ShortExternalMeeting[] = []
    for (const meeting of Array.isArray(externalMeetings) ? externalMeetings : []) {
      if (meeting.occurrence?.status === "canceled") continue
      if (!meeting.participantIds.length) {
        sharedMeetings.push(meeting)
        continue
      }
      const participants = [...new Set(meeting.participantIds)].filter((id) => users.has(id))
      if (!participants.length) outsideMeetings.push(meeting)
      for (const id of participants) {
        const key = meetingCell(meeting.date, meetingPeriod(meeting), id)
        const entries = meetingsByCell.get(key) ?? []
        entries.push(meeting)
        meetingsByCell.set(key, entries)
        const days = meetingDaysByUser.get(id) ?? new Set()
        days.add(meeting.date)
        meetingDaysByUser.set(id, days)
      }
    }
    return { meetingsByCell, sharedMeetings, outsideMeetings, meetingDaysByUser }
  }, [externalMeetings, sections])
  const showMeetingSidebar = sharedMeetings.length > 0 || (outsideMeetings.length > 0 && !loading)
  const pickedOwner = roster.find((entry) => entry.id === taskOwnerId && entry.is_active !== false &&
    !entry.weekly_planner_hidden && entry.department_id)
  const ownerDepartmentId = selectedDepartment || pickedOwner?.department_id
  const departmentOptions = sections.filter((department) => department.columns.some(([id]) => id))
  const visibleSections = (ownerDepartmentId ? sections.filter((department) => department.id === ownerDepartmentId) : sections)
    .map((department) => {
      const representedDays = new Set(department.rows.map((row) => row.day))
      const extraDays = [...new Set(department.columns.flatMap(([id]) => [...(meetingDaysByUser.get(id) ?? [])]))]
        .filter((day) => !representedDays.has(day)).sort()
      const rows = [...department.rows, ...extraDays.map((day): DayRow => ({ day, periods: { am: new Map(), pm: new Map() } }))]
      return { ...department, rows }
    })
  const outputReady = Boolean(confirmations && !loading && !failed && !tableFailed && leaveBlocks !== null && pending === null && productLabelsReady)
  const canPrint = outputReady && visibleSections.length > 0
  const canOutput = outputReady && externalMeetings !== undefined && Boolean(visibleSections.length || showMeetingSidebar)
  function confirmationLabel(departmentId: string) {
    const confirmation = confirmations?.[departmentId]
    return confirmation?.confirmed_at
      ? ["Konfirmuar", confirmation.confirmed_by_name, confirmationFormat.format(new Date(confirmation.confirmed_at))].filter(Boolean).join(" · ")
      : "Draft"
  }

  function buildOutput(format: "print" | "excel" | "png"): ShortPlanOutput {
    const usePrintLayout = format !== "excel"
    const kinds = ["SYS", "FT", "PRJK"] as const
    const calendar = visibleSections.map((department) => ({
      name: department.name,
      status: confirmationLabel(department.id),
      columns: department.columns.map(([, name]) => name),
      rows: department.rows.filter((row) => format !== "print" || days.includes(row.day)).flatMap((row) => periods.flatMap((period) => {
        const cells = department.columns.map(([id]) => {
          const key = meetingCell(row.day, period, id)
          const leave = leaveCells.get(key)
          const base: ShortPlanOutputItem[] = leave
            ? [{ text: ["PV/FEST", leave.note].filter(Boolean).join(" · "), fill: usePrintLayout ? "D3D3D3" : "E2E8F0" }]
            : []
          if (format !== "print") base.push(...(meetingsByCell.get(key) ?? []).map(shortMeetingOutput))
          const groups = row.periods[period].get(id) ?? []
          const items: Record<typeof kinds[number], ShortPlanOutputItem[]> = { SYS: [], PRJK: [], FT: base }
          if (!usePrintLayout) {
            for (const group of groups) {
              if (group.title) base.push({ text: group.title, fill: "F1F5F9" })
              base.push(...group.entries.map((entry) =>
                shortTaskOutput(entry, productsForEntry(entry, row.day))))
            }
            return items
          }
          let projectNumber = 0
          let fastNumber = 0
          let systemNumber = 0
          for (const group of groups) {
            const projectEntries = group.entries.filter((entry) => entry.task.project_id && !entry.assignments[0].is_system)
            if (projectEntries.length && group.title) items.PRJK.push({ text: group.title, fill: "F1F5F9" })
            items.PRJK.push(...projectEntries.map((entry) =>
              shortTaskOutput(entry, productsForEntry(entry, row.day), { week, number: ++projectNumber })))
            for (const entry of group.entries) {
              if (entry.assignments[0].is_system) items.SYS.push(shortTaskOutput(entry, productsForEntry(entry, row.day), { week, number: ++systemNumber }))
              else if (!entry.task.project_id) items.FT.push(shortTaskOutput(entry, productsForEntry(entry, row.day), { week, number: ++fastNumber }))
            }
          }
          return items
        })
        const rowKinds = usePrintLayout ? kinds.filter((kind) => kind !== "SYS" || cells.some((cell) => cell.SYS.length)) : ["FT"] as const
        return rowKinds.map((kind) => ({
          day: shortOutputDay(row.day),
          period: period.toUpperCase(),
          kind,
          cells: cells.map((cell) => cell[kind]),
        }))
      })),
    }))
    const extraMeetings = (format === "excel" ? externalMeetingGroups(sharedMeetings, outsideMeetings) : [])
      .filter(({ meetings }) => meetings.length > 0)
      .map(({ title, meetings }) => {
        const bySlot = new Map<string, ShortPlanOutput["sections"][number]["rows"][number]>()
        for (const meeting of meetings) {
          const period = meetingPeriod(meeting)
          const key = slotKey({ day: meeting.date, period })
          const row = bySlot.get(key) ?? { day: shortOutputDay(meeting.date), period: period.toUpperCase(), kind: "TAK EXT", cells: [[]] }
          row.cells[0].push(shortMeetingOutput(meeting))
          bySlot.set(key, row)
        }
        return { name: title, columns: ["Takimi"], rows: [...bySlot.values()] }
      })
    return { week, weekEnd: days[4], author: user?.full_name || user?.username || "",
      status: ownerDepartmentId ? confirmationLabel(ownerDepartmentId) : "Konfirmim sipas departamentit",
      sections: [...calendar, ...extraMeetings] }
  }

  async function exportExcel() {
    if (!canOutput || exporting) return
    setExporting(true)
    try {
      const { status, sections } = buildOutput("excel")
      const response = await apiFetch(`${root(week)}/plan.xlsx`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status, sections }),
      })
      if (!response.ok) throw new Error()
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = `weekly-planner-short-${week}.xlsx`
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      toast.error("Eksporti Excel i planit nuk u krijua. Provo përsëri.")
    } finally {
      setExporting(false)
    }
  }

  async function previewPng() {
    if (!canOutput || pngRequest.current) return
    const department = departmentOptions.find(({ id }) => id === ownerDepartmentId)
    if (!department) {
      setDepartmentPickerOpen(true)
      return
    }
    const controller = new AbortController()
    pngRequest.current = controller
    setGeneratingPng(true)
    try {
      const { blob, width, height } = await createShortPlanPng(buildOutput("png"))
      if (!controller.signal.aborted) setPng({ url: URL.createObjectURL(blob), width, height, department: department.name })
    } catch {
      if (!controller.signal.aborted) toast.error("Parapamja PNG nuk u krijua. Provo përsëri.")
    } finally {
      pngRequest.current = null
      if (!controller.signal.aborted) setGeneratingPng(false)
    }
  }

  function selectTaskOwner(id: string) {
    if (id === taskOwnerId) return
    const nextDepartment = roster.find((entry) => entry.id === id)?.department_id
    revealPlan.current = ownerDepartmentId !== nextDepartment
    setTaskOwnerId(id)
  }

  function selectDepartment(id: string) {
    revealPlan.current = false
    setSelectedDepartment(id)
    if (pickedOwner && pickedOwner.department_id !== id) setTaskOwnerId("")
  }

  useEffect(() => {
    const plan = planRef.current
    if (!revealPlan.current || !plan) return
    revealPlan.current = false
    const { top, width } = plan.getBoundingClientRect()
    if (width >= 928 && (top < 0 || top > window.innerHeight / 2)) plan.scrollIntoView({ block: "start" })
  }, [ownerDepartmentId])

  useEffect(() => {
    const area = tableAreaRef.current
    if (!ownerDepartmentId || !area) return
    const measure = () => setTableFitsViewport(area.getBoundingClientRect().height + 24 <= window.innerHeight)
    const observer = new ResizeObserver(measure)
    observer.observe(area)
    window.addEventListener("resize", measure)
    measure()
    return () => {
      observer.disconnect()
      window.removeEventListener("resize", measure)
    }
  }, [ownerDepartmentId])

  const plannedTaskIds = new Set(cards.flatMap((card) => card.assignments
    .filter((entry) => {
      const range = card.placement?.overrides[assignmentKey(entry)]
      return entry.user_id === pickedOwner?.id && (range ? hasWeekSlot(days, range) : !entry.date_only)
    })
    .map((entry) => entry.task_id)))
  const placedPxJavIds = new Set(cards.filter((card) => card.kind === "px_jav" && card.assignments.some((entry) =>
    entry.user_id && hasWeekSlot(days, card.placement?.overrides[assignmentKey(entry)])))
    .map((card) => card.reference_id))
  const sidebarNotes = Array.isArray(pxJavNotes) ? pxJavNotes.map((note) => ({
    ...note,
    placed: placedPxJavIds.has(note.id),
    needsPlacement: note.thisWeek && !loading && !failed && !placedPxJavIds.has(note.id),
  })).sort((a, b) => Number(b.needsPlacement) - Number(a.needsPlacement) || Number(b.thisWeek) - Number(a.thisWeek)) : []
  const notesToPlace = sidebarNotes.filter((note) => note.needsPlacement).length
  const visibleUnplaced = pickedOwner ? unplaced.filter((entry) => entry.assignments[0].user_id === pickedOwner.id) : unplaced
  function acceptsDrag(target: DragTarget | null, departmentId: string, ownerId: string, slot: Slot): target is DragTarget {
    if (!target || departmentReadOnly(departmentId) || !days.includes(slot.day) || pending) return false
    const destination = dragSlot(target, slot)
    return Boolean(
      ("taskId" in target && target.kind === "px_jav" ? ownerId : target.column === `${departmentId}:${ownerId}`) &&
      ("taskId" in target || !target.slot || slotKey(target.slot) !== slotKey(destination)) &&
      !leaveCells.has(meetingCell(destination.day, destination.period, ownerId)),
    )
  }

  function startFill(event: React.PointerEvent<HTMLSpanElement>, source: MoveTarget) {
    if (event.button !== 0 || !event.isPrimary || fillListeners.current) return
    // Pointer capture keeps the handle active while the browser scrolls the page.
    event.preventDefault()
    const handle = event.currentTarget
    const pointer = event.pointerId
    const target = { ...source, fill: true }
    let { clientX, clientY } = event
    const listeners = new AbortController()
    fillListeners.current = listeners
    const options = { signal: listeners.signal }
    listeners.signal.addEventListener("abort", () => {
      fillListeners.current = null
      if (handle.hasPointerCapture(pointer)) handle.releasePointerCapture(pointer)
      markDrag(null)
    }, { once: true })
    handle.setPointerCapture(pointer)
    markDrag(target)

    function destinationAtPointer() {
      const cell = document.elementFromPoint(clientX, clientY)?.closest<HTMLElement>("[data-short-plan-day]")
      if (!cell || !planRef.current?.contains(cell)) return null
      const { shortPlanDepartment, shortPlanOwner, shortPlanDay, shortPlanPeriod } = cell.dataset
      if (!shortPlanDepartment || shortPlanOwner === undefined || !shortPlanDay ||
          (shortPlanPeriod !== "am" && shortPlanPeriod !== "pm")) return null
      const slot: Slot = { day: shortPlanDay, period: shortPlanPeriod }
      return acceptsDrag(target, shortPlanDepartment, shortPlanOwner, slot) ? slot : null
    }

    function updatePreview() {
      const slot = destinationAtPointer()
      setDragHover((current) => {
        if (!slot) return null
        return current && slotKey(current.slot) === slotKey(slot) ? current : { column: target.column, slot }
      })
    }

    window.addEventListener("pointermove", (moveEvent) => {
      if (moveEvent.pointerId !== pointer) return
      clientX = moveEvent.clientX
      clientY = moveEvent.clientY
      updatePreview()
    }, options)
    window.addEventListener("pointerup", (upEvent) => {
      if (upEvent.pointerId !== pointer) return
      clientX = upEvent.clientX
      clientY = upEvent.clientY
      const slot = destinationAtPointer()
      listeners.abort()
      if (slot) void move(target, dragSlot(target, slot))
    }, options)
    for (const type of ["pointercancel", "lostpointercapture"] as const) {
      window.addEventListener(type, (cancelEvent) => {
        if (cancelEvent.pointerId === pointer) listeners.abort()
      }, options)
    }
    window.addEventListener("keydown", (keyEvent) => {
      if (keyEvent.key === "Escape") listeners.abort()
    }, options)
    window.addEventListener("blur", () => listeners.abort(), options)
    window.addEventListener("scroll", updatePreview, { ...options, capture: true })
  }

  const renderTask = (entry: PlacedTask, cell?: { column: string; slot: Slot }) => {
    const assignment = entry.assignments[0]
    const section = cell ? undefined : sections.find((section) => assignment.user_id
      ? section.columns.some(([id]) => id === assignment.user_id)
      : section.id === (entry.task.department_id || (entry.task.is_note ? noteSection : null)))
    const column = cell?.column ?? (section ? `${section.id}:${assignment.user_id ?? ""}` : null)
    const locked = departmentReadOnly(column?.split(":")[0])
    const target = !locked && column !== null
      ? { task: entry.task, assignment, column, slot: cell?.slot, range: entry.range } : null
    const onRemove = locked || (!cell && assignment.automatic) ? undefined : () => {
      if (target && cell) void move(target, cell.slot, true)
      else void update(entry.task, selectionKey(entry.task))
    }
    return <ShortCard key={`${selectionKey(entry.task)}:${entry.taskId}:${assignment?.user_id ?? ""}`} entry={entry} showOwner={!cell}
      products={productsForEntry(entry, cell?.slot.day)}
      busy={pending !== null} week={week} days={days} moveTarget={target}
      onDragStart={markDrag} onDragEnd={() => markDrag(null)} onFillStart={startFill}
      onMove={(target, slot) => void move(target, slot)}
      onEditTask={(id) => void openTaskEditor(id)} onNoteType={(_, type) => void saveCardOptions(entry, { note_task_type: type })}
      onAddAssignees={!locked && entry.status !== "DONE" ? () => {
        setNewAssignees([])
        setAssigneeCard(entry)
      } : undefined}
      onSourceSaved={sourceSaved}
      onRemove={onRemove} />
  }

  return (
    <section ref={planRef} id="confirmed-week-plan" className="scroll-mt-5 space-y-3" aria-labelledby="confirmed-week-plan-title">
      <TaskEditDialog task={editingTask} open={Boolean(editingTask)}
        onOpenChange={(value) => { if (!value) setEditingTask(null) }} onUpdated={sourceSaved} />
      <Dialog open={Boolean(assigneeCard)} onOpenChange={(value) => { if (!value && !pending) setAssigneeCard(null) }}>
        {assigneeCard && <DialogContent>
          <DialogHeader>
            <DialogTitle>Cakto detyrën edhe te persona të tjerë</DialogTitle>
            <DialogDescription>Detyra shtohet te personat e zgjedhur me të njëjtat intervale.</DialogDescription>
          </DialogHeader>
          <PxJavUserPicker users={roster.filter((person) => person.is_active && !person.weekly_planner_hidden
            && person.department_id && !departmentReadOnly(person.department_id)
            && !assigneeCard.task.assignments.some((assignment) => assignment.user_id === person.id))}
            selected={newAssignees} label="Persona të tjerë" placeholder="Zgjidh personat" disabled={pending !== null} onChange={setNewAssignees} />
          <Button type="button" disabled={pending !== null || !newAssignees.length}
            onClick={() => void saveCardOptions(assigneeCard, { add_user_ids: newAssignees })}>Cakto detyrën</Button>
        </DialogContent>}
      </Dialog>
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="confirmed-week-plan-title" className="text-lg font-semibold">Plani i javës</h2>
        </div>
        <div className="flex flex-wrap items-end gap-2">
          <div className="space-y-1.5">
            <Label htmlFor="short-plan-department">Departamenti</Label>
            <Select value={ownerDepartmentId || allDepartments}
              open={departmentPickerOpen} onOpenChange={setDepartmentPickerOpen}
              onValueChange={(id) => selectDepartment(id === allDepartments ? "" : id)}
              disabled={!departmentOptions.length}>
              <SelectTrigger id="short-plan-department" size="sm" className="min-w-48">
                <SelectValue />
              </SelectTrigger>
              <SelectContent position="popper">
                <SelectItem value={allDepartments}>Të gjitha departamentet</SelectItem>
                {departmentOptions.map((department) => (
                  <SelectItem key={department.id} value={department.id}>{department.name}</SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <Button type="button" size="sm" variant="outline" disabled={!canPrint} onClick={() => {
            if (!printShortPlan(buildOutput("print"))) toast.error("Lejo dritaret e reja për të printuar planin.")
          }}>
            <Printer aria-hidden="true" /> Print
          </Button>
          <Button type="button" size="sm" variant="outline" disabled={!canOutput || exporting} onClick={() => void exportExcel()}>
            <Download aria-hidden="true" /> {exporting ? "Exporting..." : "Export Excel"}
          </Button>
          <Button type="button" size="sm" variant="outline" disabled={!canOutput || generatingPng || !departmentOptions.length}
            onClick={() => void previewPng()}>
            <ImageIcon aria-hidden="true" /> {generatingPng ? "Duke krijuar PNG…" : "PNG"}
          </Button>
          {!readOnly && <Button type="button" size="sm" variant="outline" disabled={pending !== null} onClick={() => setOpen(true)}>
            <Plus aria-hidden="true" /> Shto detyrë ekzistuese
          </Button>}
          {confirmations && <Button asChild size="sm" variant="outline">
            <Link href={`/weekly-planner?short_preview=${week}`}>Parapamje në Weekly Planner</Link>
          </Button>}
        </div>
      </div>
      {loading && <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar planin…</p>}
      {failed && <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        Plani nuk u ngarkua.<Button type="button" size="sm" variant="outline" onClick={() => setRevision((value) => value + 1)}>Provo përsëri</Button>
      </div>}
      {!loading && !failed && cards.length === 0 && <p className="text-sm text-muted-foreground">Ende s’ka detyra në plan për këtë javë.</p>}
      {tableFailed && <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        Ndarja sipas ditëve nuk u ngarkua.
        <Button type="button" size="sm" variant="outline" onClick={() => setRevision((value) => value + 1)}>Provo përsëri</Button>
      </div>}
      {externalMeetings === "error" && <p role="alert" className="text-sm text-destructive">Takimet externe nuk u ngarkuan.</p>}
      <div className="grid min-w-0 items-start gap-4 @min-[58rem]:grid-cols-[minmax(0,1fr)_clamp(13rem,23cqw,17rem)]">
        <div ref={tableAreaRef} className={cn("min-w-0 space-y-3", ownerDepartmentId && tableFitsViewport &&
          "@min-[58rem]:sticky @min-[58rem]:top-3")}>
          {visibleUnplaced.length > 0 && <section className="space-y-2" aria-labelledby="short-unplanned-title">
            <h3 id="short-unplanned-title" className="font-semibold">{tableFailed ? "Detyrat e përzgjedhura" : "Pa planifikuar"}</h3>
            <ul className="grid gap-2 @min-[44rem]:grid-cols-2 @min-[68rem]:grid-cols-3">
              {visibleUnplaced.map((entry) => renderTask(entry))}
            </ul>
          </section>}
          {visibleSections.map((department) => {
            const locked = departmentReadOnly(department.id)
            const isDepartment = departmentOptions.some(({ id }) => id === department.id)
            const canConfirm = isDepartment && confirmations && (canManage || user?.department_id === department.id)
            return (
                <div key={department.id} className="min-w-0 space-y-2">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div>
                      <h3 className="font-semibold">{department.name}</h3>
                      {isDepartment && confirmations && <p role="status" className="text-sm text-muted-foreground">{confirmationLabel(department.id)}</p>}
                    </div>
                    {canConfirm && (!locked || canManage) && <Button type="button" size="sm"
                      disabled={pending !== null || loading || failed || tableFailed}
                      onClick={() => void changeConfirmation(department.id)}>
                      {locked ? "Rihap departamentin" : "Konfirmo departamentin"}
                    </Button>}
                  </div>
                  <div className="max-w-full overflow-x-auto rounded-lg border">
                    <table className="w-full table-fixed border-collapse text-sm" style={{ minWidth: 116 + department.columns.length * 128 }}
                      aria-label={`Plani Short · ${department.name}`}>
                      <thead className="bg-muted/50">
                        <tr>
                          <th scope="col" className="sticky left-0 z-10 w-[4.5rem] border-b bg-muted px-2 py-2 text-left">Dita</th>
                          <th scope="col" className="w-11 border-b px-1.5 py-2 text-left">Koha</th>
                          {department.columns.map(([id, name]) => <th key={id} scope="col" className="border-b px-2 py-2 text-left">
                            {id ? <button type="button" className={cn("rounded px-1 text-left [overflow-wrap:anywhere] hover:underline", pickedOwner?.id === id && "bg-primary/10")}
                              aria-pressed={pickedOwner?.id === id} title="Shfaq detyrat aktuale"
                              onClick={() => selectTaskOwner(id)}>{name}</button> : name}
                          </th>)}
                        </tr>
                      </thead>
                      {department.rows.map((row) => {
                        const day = new Date(`${row.day}T12:00:00Z`)
                        return (
                          <tbody key={row.day} className="border-b last:border-b-0">
                            {periods.map((period) => (
                              <tr key={period}>
                                {period === "am" && <th scope="rowgroup" rowSpan={2} className="sticky left-0 z-10 bg-muted px-2 py-2 text-left align-top">
                                  <span className="block capitalize">{weekdayFormat.format(day)}</span>
                                  <time className="text-xs font-normal" dateTime={row.day}>{dateFormat.format(day)}</time>
                                </th>}
                                <th scope="row" className="border-b px-2 py-2 text-left align-top text-xs">{period.toUpperCase()}</th>
                                {department.columns.map(([id, name]) => {
                                  const column = `${department.id}:${id}`
                                  const isWorkday = days.includes(row.day)
                                  const slot = { day: row.day, period }
                                  const cellKey = meetingCell(row.day, period, id)
                                  const leave = leaveCells.get(cellKey)
                                  const onLeave = Boolean(leave)
                                  const canCreateNote = Boolean(id && isWorkday && !locked && !pending && !onLeave &&
                                    (canManage || user?.department_id === department.id))
                                  const openCellNote = () => setCellNote({
                                    id: crypto.randomUUID(), ownerId: id, ownerName: name, startDay: slot.day, startPeriods: [period],
                                    due: { day: "", period }, content: "",
                                  })
                                  const canDrop = acceptsDrag(dragged, department.id, id, slot) && dragSlot(dragged, slot).period === period
                                  const visualHover = dragged && dragHover?.column === column && dragSlot(dragged, dragHover.slot)
                                  const isHover = visualHover && slotKey(visualHover) === slotKey(slot)
                                  const preview = dragHover?.column === column ? dragPreview : null
                                  const inPreview = Boolean(preview && slotIsIncluded(preview, slot))
                                  const meetings = meetingsByCell.get(cellKey) ?? []
                                  const groups = row.periods[period].get(id) ?? []
                                  return <td key={id} className={cn(
                                    "relative space-y-1 border-b px-1.5 py-1.5 align-top",
                                    id && "cursor-pointer hover:bg-muted/60",
                                    inPreview ? "bg-blue-100 ring-2 ring-inset ring-blue-500 dark:bg-blue-950"
                                      : canDrop ? "bg-primary/10" : onLeave ? "bg-slate-100/70 text-slate-600 dark:bg-slate-800/60 dark:text-slate-300"
                                        : pickedOwner?.id === id && "bg-muted/40",
                                    isHover && (preview ? "ring-4 ring-blue-600" : "bg-red-100 ring-2 ring-inset ring-red-500 dark:bg-red-950"),
                                  )}
                                    data-short-drag-preview={inPreview ? "range" : undefined}
                                    data-short-plan-department={department.id}
                                    data-short-plan-owner={id}
                                    data-short-plan-day={row.day}
                                    data-short-plan-period={period}
                                    onClick={id ? (event) => {
                                      if (dragTarget.current || (event.target as Element).closest("a, button, [role='menuitem'], [draggable='true']")) return
                                      if (canCreateNote) openCellNote()
                                      else selectTaskOwner(id)
                                    } : undefined}
                                    onDragOver={(event) => {
                                      const target = dragTarget.current
                                      if (acceptsDrag(target, department.id, id, slot)) {
                                        event.preventDefault()
                                        setDragHover((current) => current?.column === column && slotKey(current.slot) === slotKey(slot)
                                          ? current : { column, slot })
                                        event.dataTransfer.dropEffect = !dragDestination(target, dragSlot(target, slot), slots) ? "none"
                                          : "taskId" in target || target.fill || target.append ? "copy" : "move"
                                      } else {
                                        setDragHover(null)
                                      }
                                    }}
                                    onDragLeave={(event) => {
                                      if (event.relatedTarget instanceof Node && event.currentTarget.contains(event.relatedTarget)) return
                                      setDragHover((current) => current?.column === column && slotKey(current.slot) === slotKey(slot) ? null : current)
                                    }}
                                    onDrop={(event) => {
                                      const target = dragTarget.current
                                      if (!acceptsDrag(target, department.id, id, slot)) return
                                      event.preventDefault()
                                      if ("taskId" in target && target.kind === "px_jav") void placePxJavNote(target.taskId, id, slot)
                                      else if ("taskId" in target) void placeCurrentTask(target, slot)
                                      else void move(target, dragSlot(target, slot))
                                      markDrag(null)
                                    }}>
                                    {isHover && <span className={cn(
                                      "pointer-events-none absolute right-0 top-0 z-20 max-w-full rounded-bl px-1.5 py-0.5 text-[10px] font-semibold text-white",
                                      preview ? "bg-blue-700" : "bg-red-700",
                                    )}>
                                      {preview ? (preview.through && slotKey(preview) !== slotKey(preview.through)
                                        ? `${slotLabel(preview)} – ${slotLabel(preview.through)}` : slotLabel(preview))
                                        : "Jashtë javës"}
                                    </span>}
                                    {leave && <div className="flex items-start justify-between gap-2 rounded-md border border-slate-300 bg-slate-200/50 px-2 py-1 dark:border-slate-600 dark:bg-slate-700/50"
                                      title={`PV/FEST${leave.note ? `: ${leave.note}` : ""}`}>
                                      <span className="min-w-0 text-xs font-semibold text-slate-600 [overflow-wrap:anywhere] dark:text-slate-300">{leave.note ?? null}</span>
                                      <span className="shrink-0 rounded bg-slate-200/90 px-1.5 py-0.5 text-[10px] font-semibold uppercase tracking-wide text-slate-600 dark:bg-slate-600 dark:text-slate-100">PV/FEST</span>
                                    </div>}
                                    {meetings.map((meeting) => <ExternalMeetingCard key={meeting.id} meeting={meeting} />)}
                                    {groups.map((group) => group.title ? (
                                      <div key={group.id} className="min-w-0 rounded-md border bg-muted/60 p-1">
                                        <p className="mb-0.5 px-0.5 text-xs font-semibold [overflow-wrap:anywhere]">{group.title}</p>
                                        <ul className="space-y-0.5">{group.entries.map((entry) => renderTask(entry, { column, slot }))}</ul>
                                      </div>
                                    ) : <ul key={group.id} className="space-y-0.5">{group.entries.map((entry) => renderTask(entry, { column, slot }))}</ul>)}
                                    {canCreateNote ? (
                                      <button type="button" className="rounded px-1 text-muted-foreground hover:bg-muted hover:text-foreground"
                                        title="Shto shënim" aria-label={`Shto shënim për ${name}, ${slotLabel(slot)}`} onClick={openCellNote}>
                                        <Plus className="size-3.5" aria-hidden="true" />
                                      </button>
                                    ) : !onLeave && meetings.length === 0 && groups.length === 0 && <span className="px-1 text-muted-foreground">—</span>}
                                  </td>
                                })}
                              </tr>
                            ))}
                          </tbody>
                        )
                      })}
                    </table>
                  </div>
                </div>
            )
          })}
        </div>
        <aside className="min-w-0 space-y-3">
          <section aria-labelledby="short-px-jav-title" className="space-y-2 rounded-lg border bg-muted/30 p-3">
            <h3 id="short-px-jav-title" className="text-sm font-semibold">Shënime nga PX JAV</h3>
            {notesToPlace > 0 && <p role="status" className="rounded-md bg-red-100 px-2 py-1.5 text-xs font-semibold text-red-900 dark:bg-red-950 dark:text-red-200">
              {notesToPlace} për t’u vendosur këtë javë
            </p>}
            {pxJavNotes === undefined && <p className="text-xs text-muted-foreground">Duke ngarkuar shënimet…</p>}
            {pxJavNotes === "error" && <p className="text-xs text-destructive">Shënimet nuk u ngarkuan.</p>}
            {Array.isArray(pxJavNotes) && (sidebarNotes.length ? <ul className="max-h-64 space-y-1 overflow-y-auto">
              {sidebarNotes.map((note) => (
                <li key={note.id} draggable={!readOnly && !pending}
                  className={cn("flex items-center gap-1 rounded border p-1.5 text-xs", !readOnly && "cursor-grab",
                    note.needsPlacement
                      ? "border-red-400 border-s-4 border-s-red-600 bg-red-50 dark:border-red-700 dark:border-s-red-400 dark:bg-red-950"
                      : "bg-background")}
                  onDragStart={(event) => {
                    event.dataTransfer.effectAllowed = "copy"
                    event.dataTransfer.setData("text/plain", note.id)
                    markDrag({ taskId: note.id, ownerId: "", column: "", kind: "px_jav" })
                  }} onDragEnd={() => markDrag(null)}>
                  {!readOnly && <GripVertical className="size-4 shrink-0 text-muted-foreground" aria-hidden="true" />}
                  <div className="min-w-0 flex-1">
                    {note.thisWeek && <span className={cn("block text-[11px] font-semibold",
                      note.needsPlacement ? "text-red-900 dark:text-red-200" : "text-muted-foreground")}>
                      This Week{note.needsPlacement ? " · Pa vendosje" : note.placed ? " · Në plan" : ""}
                    </span>}
                    <Link href={`/next-week-plan#ga-note-content-${note.id}`} draggable={false}
                      className="font-medium [overflow-wrap:anywhere] hover:underline">
                      {isEmailNoteText(note.label) ? <EmailNoteTitle title={note.label} kind={emailNoteTitleKind(note.label)} /> : note.label}
                    </Link>
                  </div>
                  {!readOnly && <button type="button" disabled={pending !== null} className={cn("rounded p-1 hover:bg-muted",
                    note.needsPlacement && "bg-red-100 text-red-900 hover:bg-red-200 dark:bg-red-900 dark:text-red-100 dark:hover:bg-red-800")}
                    aria-label={`Vendose në plan: ${note.label}`}
                    onClick={() => setNotePlacement({ note, ownerId: pickedOwner?.id ?? "", slot: { day: week, period: "am" } })}>
                    <CalendarDays className="size-4" aria-hidden="true" />
                  </button>}
                </li>
              ))}
            </ul> : <p className="text-xs text-muted-foreground">S’ka shënime për këtë javë.</p>)}
          </section>
          <section aria-labelledby="short-current-tasks-title" className="space-y-2 rounded-lg border bg-muted/30 p-3">
            <div className={cn("space-y-2", pickedOwner && "@min-[58rem]:sticky @min-[58rem]:top-0 @min-[58rem]:z-20 @min-[58rem]:bg-background @min-[58rem]:py-2")}>
              <h3 id="short-current-tasks-title" className="text-sm font-semibold">Detyrat aktuale</h3>
              <select aria-label="Zgjidh personin për detyrat aktuale" value={pickedOwner?.id ?? ""}
                className="w-full rounded border bg-background px-2 py-1.5 text-sm"
                onChange={(event) => selectTaskOwner(event.target.value)}>
                <option value="">Zgjidh personin</option>
                {sections.filter((department) => (!selectedDepartment || department.id === selectedDepartment)
                  && department.columns.some(([id]) => id)).map((department) => (
                  <optgroup key={department.id} label={department.name}>
                    {department.columns.filter(([id]) => id).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
                  </optgroup>
                ))}
              </select>
            </div>
            {pickedOwner && <CurrentTaskList key={pickedOwner.id} apiFetch={apiFetch} owner={pickedOwner} week={week} today={today}
              days={days} planned={plannedTaskIds} busy={pending !== null}
              readOnly={departmentReadOnly(pickedOwner.department_id)} onDrag={markDrag}
              onPlace={(target, slot) => void placeCurrentTask(target, slot)} />}
          </section>
          {showMeetingSidebar && <ExternalMeetingSidebar shared={sharedMeetings} outside={loading ? [] : outsideMeetings} />}
        </aside>
      </div>
      <Dialog open={png !== null} onOpenChange={(open) => { if (!open) setPng(null) }}>
        {png && <DialogContent className="max-h-[90dvh] min-w-0 grid-rows-[auto_minmax(0,1fr)_auto] sm:max-w-6xl">
          <DialogHeader>
            <DialogTitle>Parapamja PNG</DialogTitle>
            <DialogDescription>{png.department}</DialogDescription>
          </DialogHeader>
          <div className="min-h-0 overflow-auto rounded-md border bg-white">
            <Image unoptimized src={png.url} alt="Plani i javës në format PNG"
              width={png.width} height={png.height} className="h-auto w-full min-w-[640px]" />
          </div>
          <div className="flex justify-end">
            <Button asChild>
              <a href={png.url} download={`weekly-planner-short-${week}-${png.department.replace(/[<>:"/\\|?*]/g, "-")}.png`}>
                <Download aria-hidden="true" /> Shkarko PNG
              </a>
            </Button>
          </div>
        </DialogContent>}
      </Dialog>
      {open && !readOnly && <ShortTaskPicker week={week} revision={revision} busy={pending !== null}
        onChoose={(task) => void update(task)} onClose={() => setOpen(false)} />}
      {notePlacement && !readOnly && <Dialog open onOpenChange={(open) => { if (!open && !pending) setNotePlacement(null) }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Vendos shënimin në plan</DialogTitle>
            <DialogDescription>
              {isEmailNoteText(notePlacement.note.label)
                ? <EmailNoteTitle title={notePlacement.note.label} kind={emailNoteTitleKind(notePlacement.note.label)} />
                : notePlacement.note.label}
            </DialogDescription>
          </DialogHeader>
          <select aria-label="Personi" value={notePlacement.ownerId} disabled={pending !== null}
            className="rounded-md border border-input bg-background p-2 text-sm"
            onChange={(event) => setNotePlacement({ ...notePlacement, ownerId: event.target.value })}>
            <option value="">Zgjidh personin</option>
            {sections.filter(({ id }) => !departmentReadOnly(id)).map((department) => <optgroup key={department.id} label={department.name}>
              {department.columns.filter(([id]) => id).map(([id, name]) => <option key={id} value={id}>{name}</option>)}
            </optgroup>)}
          </select>
          <select aria-label="Dita dhe periudha" value={slotKey(notePlacement.slot)} disabled={pending !== null}
            className="rounded-md border border-input bg-background p-2 text-sm"
            onChange={(event) => {
              const slot = slots.find((item) => slotKey(item) === event.target.value)
              if (slot) setNotePlacement({ ...notePlacement, slot })
            }}>
            {slots.map((slot) => <option key={slotKey(slot)} value={slotKey(slot)}>{slotLabel(slot)}</option>)}
          </select>
          <Button type="button" disabled={!notePlacement.ownerId || pending !== null}
            onClick={() => void placePxJavNote(notePlacement.note.id, notePlacement.ownerId, notePlacement.slot)}>Vendose në plan</Button>
        </DialogContent>
      </Dialog>}
      {cellNote && !readOnly && <Dialog open onOpenChange={(open) => { if (!open && !pending) setCellNote(null) }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Shënim i ri</DialogTitle>
            <DialogDescription>{cellNote.ownerName}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={saveCellNote}>
            <label className="block space-y-1 text-sm font-medium">
              <span>Shënimi</span>
              <Textarea required maxLength={4000} rows={4} value={cellNote.content} disabled={pending !== null}
                onChange={(event) => setCellNote({ ...cellNote, content: event.target.value })} />
            </label>
            <fieldset className="flex flex-wrap items-center gap-x-4 gap-y-2" disabled={pending !== null}>
              <legend className="mb-1 text-sm font-medium">Nisja</legend>
              <select aria-label="Nisja · Data" value={cellNote.startDay}
                className="h-9 min-w-24 flex-1 rounded-md border border-input bg-background px-2 text-sm"
                onChange={(event) => setCellNote({ ...cellNote, startDay: event.target.value })}>
                {days.map((day) => <option key={day} value={day}>{dateFormat.format(new Date(`${day}T12:00:00Z`))}</option>)}
              </select>
              <div className="flex flex-wrap items-center gap-3 text-sm">
                {periods.map((period) => (
                  <label key={period} className="flex items-center gap-1.5">
                    <Checkbox checked={cellNote.startPeriods.includes(period)} onCheckedChange={(checked) => setCellNote({
                      ...cellNote, startPeriods: checked === true ? [...cellNote.startPeriods, period]
                        : cellNote.startPeriods.filter((value) => value !== period),
                    })} />
                    {period.toUpperCase()}
                  </label>
                ))}
                <label className="flex items-center gap-1.5">
                  <Checkbox checked={cellNote.startPeriods.length === periods.length}
                    onCheckedChange={(checked) => setCellNote({ ...cellNote, startPeriods: checked === true ? [...periods] : [] })} />
                  All day
                </label>
              </div>
            </fieldset>
            <fieldset className="grid grid-cols-[1fr_auto] gap-2" disabled={pending !== null}>
              <legend className="mb-1 text-sm font-medium">Afati (opsional)</legend>
              <Input aria-label="Afati · Data" type="date" value={cellNote.due.day} min={cellNote.startDay}
                onInput={(event) => setCellNote({ ...cellNote, due: { ...cellNote.due, day: event.currentTarget.value } })} />
              <select aria-label="Afati · AM/PM" value={cellNote.due.period}
                className="rounded-md border border-input bg-background px-2 text-sm"
                onChange={(event) => setCellNote({ ...cellNote, due: { ...cellNote.due, period: event.target.value === "pm" ? "pm" : "am" } })}>
                <option value="am">AM</option>
                <option value="pm">PM</option>
              </select>
            </fieldset>
            {cellNoteDueTooEarly && (
              <p role="alert" className="text-sm text-destructive">Afati duhet të jetë pas intervalit të zgjedhur.</p>
            )}
            <Button type="submit" disabled={pending !== null || !cellNote.content.trim() || !cellNote.startPeriods.length ||
              cellNoteDueTooEarly}>Ruaj në PX Notes</Button>
          </form>
        </DialogContent>
      </Dialog>}
    </section>
  )
}
