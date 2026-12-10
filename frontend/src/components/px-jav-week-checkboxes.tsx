"use client"

import { Checkbox } from "@/components/ui/checkbox"
import { pxJavWeekChoice } from "@/lib/px-jav-planning"
import { shiftDate } from "@/lib/weekly-planner-short-date"
import type { PlanNote } from "@/lib/types"

export function PxJavWeekCheckboxes({ note, week, planningWeek, disabled, onChange }: {
  note: PlanNote
  week: string
  planningWeek?: string
  disabled?: boolean
  onChange: (week: string | null) => void
}) {
  const value = pxJavWeekChoice(note, week, planningWeek)
  return <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[11px]">
    <label className="flex items-center gap-1 whitespace-nowrap">
      <Checkbox checked={value === "this"} disabled={disabled} onCheckedChange={(checked) => onChange(checked === true ? week : null)} />
      This Week
    </label>
    <label className="flex items-center gap-1 whitespace-nowrap">
      <Checkbox checked={value === "next"} disabled={disabled} onCheckedChange={(checked) => onChange(checked === true ? shiftDate(week, 7) : null)} />
      Next Week
    </label>
  </div>
}
