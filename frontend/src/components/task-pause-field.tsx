"use client"

import * as React from "react"
import { Pause } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { currentTaskPauseDay, formatTaskPauseRange, shiftTaskPauseDay, type TaskPauseRange } from "@/lib/task-pause"

export function TaskPauseField({ value, onChange, existing, disabled }: {
  value: TaskPauseRange | null | undefined
  onChange: (range: TaskPauseRange | null | undefined) => void
  existing?: TaskPauseRange
  disabled?: boolean
}) {
  const id = React.useId()
  const today = currentTaskPauseDay()
  const editableFrom = value && value.from > today ? value.from : today

  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">Pauza</span>
      <div className="flex flex-wrap items-center gap-2">
        {value ? (
          <>
            <div className="space-y-1">
              <Label htmlFor={`${id}-from`}>Nga</Label>
              <Input id={`${id}-from`} type="date" required min={today} max="9999-12-31" value={value.from} disabled={disabled}
                onChange={(event) => {
                  const from = event.currentTarget.value
                  // DateInput only emits in-range ISO dates or an empty value.
                  if (!from) return
                  const max = shiftTaskPauseDay(from, 364)
                  const until = value.until < from ? from : value.until > max ? max : value.until
                  onChange({ from, until })
                }}
              />
            </div>
            <div className="space-y-1">
              <Label htmlFor={`${id}-until`}>Deri</Label>
              <Input id={`${id}-until`} type="date" required min={editableFrom} max={shiftTaskPauseDay(editableFrom, 364)}
                value={value.until} disabled={disabled}
                onChange={(event) => {
                  const until = event.currentTarget.value
                  if (until) onChange({ ...value, until })
                }}
              />
            </div>
          </>
        ) : value === undefined && existing ? (
          <span className="text-sm">{formatTaskPauseRange(existing)}</span>
        ) : null}
        {!value && (value !== undefined || !existing) && (
          <Button type="button" variant="outline" size="sm" disabled={disabled} onClick={() => onChange({ from: today, until: today })}>
            <Pause className="size-3.5" /> Vendos në pauzë
          </Button>
        )}
        {value === undefined && existing && (
          <Button type="button" variant="outline" size="sm" disabled={disabled}
            onClick={() => onChange({ from: existing.from, until: existing.until })}>
            Ndrysho datat
          </Button>
        )}
        {(value || (value === undefined && existing)) && (
          <Button type="button" variant="ghost" size="sm" disabled={disabled}
            onClick={() => onChange(existing ? null : undefined)}>
            Hiq pauzën
          </Button>
        )}
        {value === null && existing && (
          <Button type="button" variant="ghost" size="sm" disabled={disabled} onClick={() => onChange(undefined)}>
            Mbaj pauzën ekzistuese
          </Button>
        )}
      </div>
    </div>
  )
}

export function TaskPauseBadge({ label = "Pauzë", highlightTask = true, reportLabel }: {
  label?: string
  highlightTask?: boolean
  reportLabel?: string
} = {}) {
  const details = reportLabel?.replace(/^\[Pauzë\]\s*/, "")
  return (
    <>
      <span data-task-pause-badge={highlightTask || undefined} className="task-pause-badge">
        <Pause size={12} aria-hidden="true" />
        {label}
      </span>
      {details && <span className="block whitespace-normal break-words text-xs">{details}</span>}
    </>
  )
}
