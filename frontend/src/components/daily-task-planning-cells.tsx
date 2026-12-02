"use client"

import * as React from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import {
  dailyTaskPeriodOptions,
  dailyTaskPeriodPatch,
  dailyTaskSubtypeOptions,
  dailyTaskSubtypePatch,
  type DailyTaskKind,
} from "@/lib/daily-task-planning"
import { taskResponseError } from "@/lib/task-completion"
import type { Task } from "@/lib/types"

type Props = {
  task?: Task
  editable: boolean
  kind: DailyTaskKind
  subtype: string
  period: string
  className?: string
  onSaved: (task: Task) => Promise<void> | void
}

export function DailyTaskPlanningCells({
  task, editable, kind, subtype, period, className, onSaved,
}: Props) {
  const { apiFetch } = useAuth()
  const savingRef = React.useRef(false)
  const [saving, setSaving] = React.useState(false)
  const canEdit = editable && kind !== "SYS"
  const subtypeOptions = dailyTaskSubtypeOptions(kind)

  async function save(updates: Record<string, unknown>) {
    if (!task || !canEdit || savingRef.current) return
    savingRef.current = true
    setSaving(true)
    const fallback = "Ndryshimi nuk u ruajt."
    try {
      const response = await apiFetch(`/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(updates),
      })
      if (!response.ok) throw new Error(await taskResponseError(response, fallback))
      const updated = (await response.json()) as Task
      window.dispatchEvent(new Event("primex:tasks-changed"))
      try {
        await onSaved(updated)
      } catch {
        toast.error("Ndryshimi u ruajt. Rifresko faqen për ta parë.")
        return
      }
      toast.success("Ndryshimi u ruajt.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : fallback)
    } finally {
      savingRef.current = false
      setSaving(false)
    }
  }

  function renderSelect(
    label: string,
    printedValue: string,
    value: string,
    options: readonly { value: string; label: string }[],
    patch: (value: string) => Record<string, unknown>,
  ) {
    if (!task || !canEdit || !options.length) return printedValue
    return (
      <>
        <span className="hidden print:inline">{printedValue}</span>
        <select
          className="w-full min-w-0 cursor-pointer rounded border border-current/30 bg-transparent px-0.5 py-0.5 text-inherit focus-visible:outline-2 focus-visible:outline-blue-600 disabled:cursor-wait print:hidden"
          aria-label={`${label} – ${task.title.split("\n")[0]}`}
          aria-busy={saving}
          value={value}
          disabled={saving}
          onMouseDown={(event) => event.stopPropagation()}
          onClick={(event) => event.stopPropagation()}
          onChange={(event) => void save(patch(event.target.value))}
        >
          {options.every((option) => option.value !== value) && <option value={value} disabled>{printedValue}</option>}
          {options.map((option) => (
            <option key={option.value} value={option.value} className="bg-background text-foreground">
              {option.label}
            </option>
          ))}
        </select>
      </>
    )
  }

  return (
    <>
      <td className={className}>{renderSelect("NLL", subtype, subtype, subtypeOptions, dailyTaskSubtypePatch)}</td>
      <td className={className}>
        {renderSelect("AM/PM", period, task?.finish_period ?? "", dailyTaskPeriodOptions(), dailyTaskPeriodPatch)}
      </td>
    </>
  )
}
