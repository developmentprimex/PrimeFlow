import { useId } from "react"

import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { titleHasEightAmIndicator } from "@/lib/task-title-rules"

type TaskReportSlotFieldProps<TSlot extends string> = {
  type: "hourly" | "r1"
  slots: readonly TSlot[]
  value: TSlot | null
  onChange: (slot: TSlot | null) => void
  title: string
  isSystemTask: boolean
  disabled: boolean
}

const NO_SLOT = "__none__"

export function TaskReportSlotField<TSlot extends string>({
  type, slots, value, onChange, title, isSystemTask, disabled,
}: TaskReportSlotFieldProps<TSlot>) {
  const id = useId()
  const onlyTen = titleHasEightAmIndicator(title, isSystemTask)

  return (
    <div className="space-y-2">
      <Label htmlFor={id} className="text-slate-700">{type === "r1" ? "R1 report time" : "1H report time"}</Label>
      <Select
        disabled={disabled}
        value={value ?? NO_SLOT}
        onValueChange={(selection) => onChange(slots.find((slot) => slot === selection) ?? null)}
      >
        <SelectTrigger id={id} className="w-full min-w-0 rounded-xl border-slate-200 focus:border-slate-400">
          <SelectValue />
        </SelectTrigger>
        <SelectContent>
          <SelectItem value={NO_SLOT}>No slot</SelectItem>
          {slots.map((slot) => (
            <SelectItem key={slot} value={slot} disabled={onlyTen && slot !== "10:00"}>{slot}</SelectItem>
          ))}
        </SelectContent>
      </Select>
    </div>
  )
}
