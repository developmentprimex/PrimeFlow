import type { Department, Meeting } from "@/lib/types"
import type { MeetingOverviewRow } from "@/lib/meeting-notes"
import { compareDepartments } from "@/lib/department-name"
import { CommandGroup, CommandItem } from "@/components/ui/command"

export function RecordingMeetingOptions({ meetings, departments, onSelect, now, todayById }: {
  meetings: Meeting[]
  now: Date
  todayById: Map<string, MeetingOverviewRow["recording_day"]>
  departments: Department[]
  onSelect: (id: string) => void
}) {
  const byId = new Map(departments.map(department => [department.id, department]))
  const groups = new Map<string, Meeting[]>()
  for (const meeting of meetings) {
    const key = todayById.has(meeting.id) ? "today" : meeting.department_id || ""
    const group = groups.get(key) || []
    group.push(meeting)
    groups.set(key, group)
  }
  const label = (id: string) => id ? byId.get(id)?.name || "Departament tjetër" : "Pa departament"
  const timestamp = (meeting: Meeting) => {
    const value = meeting.starts_at ? Date.parse(meeting.starts_at) : NaN
    return Number.isFinite(value) ? value : -Infinity
  }
  return <>{[...groups].sort(([a], [b]) => {
    if (a === "today" || b === "today") return a === "today" ? -1 : 1
    return Number(!a) - Number(!b) || compareDepartments(byId.get(a), byId.get(b))
  }).map(([id, items]) => <CommandGroup key={id} heading={id === "today" ? "Takimet e sotme" : label(id)}>
    {[...items].sort((a, b) => (id === "today"
      ? Math.abs(timestamp(a) - now.getTime()) - Math.abs(timestamp(b) - now.getTime())
      : timestamp(b) - timestamp(a)) || a.title.localeCompare(b.title, "sq"))
      .map(meeting => {
        const date = Number.isFinite(timestamp(meeting)) ? new Date(meeting.starts_at!) : null
        const canceled = todayById.get(meeting.id)?.status === "canceled"
        return <CommandItem disabled={canceled} key={meeting.id} value={meeting.id} onSelect={() => onSelect(meeting.id)}>
          <span className="grid w-full min-w-0 grid-cols-[minmax(0,1fr)_6rem_3.5rem] items-center gap-3">
            <span className="truncate" title={meeting.title}>{canceled && "Anuluar · "}{meeting.title}</span>
            <span className="text-right tabular-nums text-muted-foreground">{date ? date.toLocaleDateString("en-GB").replaceAll("/", ".") : "Pa datë"}</span>
            <span className="text-right tabular-nums text-muted-foreground">{date ? date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : "—"}</span>
          </span>
        </CommandItem>
      })}
  </CommandGroup>)}</>
}
