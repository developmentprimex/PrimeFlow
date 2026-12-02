"use client"

import * as React from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { formatDateDMY, normalizeDueDateInput, toDateInputValue } from "@/lib/dates"
import type { Task } from "@/lib/types"
import { cn } from "@/lib/utils"

const DATE_FIELDS = [
  { field: "start_date", label: "Start" },
  { field: "due_date", label: "Due" },
] as const

type TaskDates = Record<(typeof DATE_FIELDS)[number]["field"], string>
type TaskPlanningPatch = Partial<TaskDates> | { is_deadline_important: boolean }

type PlanningControlProps = {
  task: Task
  editable: boolean
  onSaved: () => Promise<void>
}

function useSaveTaskPlanning({ task, editable: canEdit, onSaved }: PlanningControlProps) {
  const { apiFetch } = useAuth()
  const [saving, setSaving] = React.useState(false)
  const editable = canEdit && !task.system_template_origin_id && !task.system_task_slot_id

  async function savePlanningChange(patch: TaskPlanningPatch, afterSave?: () => void) {
    if (!editable || saving) return
    const isDeadlineChange = "is_deadline_important" in patch
    const failure = isDeadlineChange ? "Klasifikimi i afatit nuk u ruajt." : "Data nuk u ruajt."
    setSaving(true)
    let saved = false
    try {
      const response = await apiFetch(`/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(patch),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        toast.error(typeof body?.detail === "string" ? body.detail : body?.detail?.message || failure)
        return
      }
      saved = true
      afterSave?.()
      await onSaved()
      window.dispatchEvent(new Event("primex:tasks-changed"))
      toast.success(isDeadlineChange ? "Klasifikimi i afatit u ruajt." : "Data u ruajt.")
    } catch {
      toast.error(saved ? "Ndryshimi u ruajt. Rifresko raportin për ta parë." : failure)
    } finally {
      setSaving(false)
    }
  }
  return { editable, saving, savePlanningChange }
}

export function DailyTaskDeadlineButton(props: PlanningControlProps) {
  const { task } = props
  const { editable, saving, savePlanningChange } = useSaveTaskPlanning(props)
  const deadlineImportant = Boolean(task.is_deadline_important)
  if (!editable) return null

  return (
    <button
      type="button"
      aria-label="Deadline Important"
      aria-pressed={deadlineImportant}
      title={deadlineImportant ? "Hiqe Deadline Important" : "Shëno Deadline Important"}
      disabled={saving}
      className={cn(
        "inline-flex h-6 w-6 shrink-0 items-center justify-center rounded-md border text-[10px] font-bold leading-none focus-visible:outline-2 focus-visible:outline-blue-600 disabled:opacity-60 print:hidden",
        deadlineImportant
          ? "border-red-700 bg-red-700 text-white hover:bg-red-800 dark:border-red-500"
          : "border-red-300 bg-red-50 text-red-700 hover:bg-red-100 dark:border-red-800 dark:bg-red-950 dark:text-red-300",
      )}
      onClick={(event) => {
        event.stopPropagation()
        void savePlanningChange({ is_deadline_important: !deadlineImportant })
      }}
    >
      DL
    </button>
  )
}

export function DailyTaskDates(props: PlanningControlProps) {
  const { task } = props
  const { editable, saving, savePlanningChange } = useSaveTaskPlanning(props)
  const [editor, setEditor] = React.useState<{
    focus: keyof TaskDates
    original: TaskDates
    draft: TaskDates
  } | null>(null)
  const dateInputId = React.useId()
  const focusInput = React.useRef<HTMLInputElement>(null)
  const updates: Partial<TaskDates> = {}
  if (editor) {
    for (const { field } of DATE_FIELDS) {
      if (editor.draft[field] && editor.draft[field] !== editor.original[field]) {
        updates[field] = editor.draft[field]
      }
    }
  }
  const missingDate = editor && DATE_FIELDS.some(({ field }) => editor.original[field] && !editor.draft[field])
  const invalidRange = editor?.draft.start_date && editor.draft.due_date && editor.draft.start_date > editor.draft.due_date
  const canSave = editable && !missingDate && !invalidRange && Object.keys(updates).length > 0

  async function saveDate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (canSave) await savePlanningChange(updates, () => setEditor(null))
  }

  return (
    <>
      <div className="mb-1 grid gap-1">
        {DATE_FIELDS.map((dateField) => {
          const date = formatDateDMY(task[dateField.field], "—")
          const DateRow = editable ? "button" : "div"
          return (
            <DateRow
              key={dateField.field}
              className={cn(
                "grid grid-cols-[1.5rem_1fr] items-center gap-0.5 rounded-md border border-transparent px-0.5 py-px text-left leading-4",
                editable && "border-blue-200 bg-blue-50/80 text-blue-800 hover:border-blue-400 hover:bg-blue-100 focus-visible:outline-2 focus-visible:outline-blue-600 dark:border-blue-800 dark:bg-blue-950/70 dark:text-blue-200 dark:hover:bg-blue-900",
              )}
              {...(editable ? {
                type: "button" as const,
                "aria-label": `Ndrysho ${dateField.label}: ${date}`,
                onClick: (event: React.MouseEvent<HTMLElement>) => {
                  event.stopPropagation()
                  const dates = {
                    start_date: toDateInputValue(task.start_date),
                    due_date: toDateInputValue(task.due_date),
                  }
                  setEditor({ focus: dateField.field, original: dates, draft: dates })
                },
              } : {})}
            >
              <span className="text-[10px] font-medium text-slate-600 dark:text-slate-300">{dateField.label}</span>
              <span className="whitespace-nowrap text-[11px] font-semibold tabular-nums">{date}</span>
            </DateRow>
          )
        })}
      </div>
      <Dialog open={editor !== null} onOpenChange={(open) => { if (!open && !saving) setEditor(null) }}>
        <DialogContent
          onClick={(event) => event.stopPropagation()}
          onOpenAutoFocus={(event) => {
            if (!focusInput.current) return
            event.preventDefault()
            focusInput.current.focus()
          }}
        >
          <DialogHeader>
            <DialogTitle>Ndrysho datat</DialogTitle>
            <DialogDescription className="break-words">{task.title.split("\n")[0]}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={saveDate}>
            {editor && (
              <div className="grid gap-3 sm:grid-cols-2">
                {DATE_FIELDS.map(({ field, label }) => (
                  <div key={field} className="space-y-1">
                    <label htmlFor={`${dateInputId}-${field}`} className="block text-sm font-medium">Data {label}</label>
                    <input
                      id={`${dateInputId}-${field}`}
                      ref={editor.focus === field ? focusInput : undefined}
                      type="date"
                      className="w-full rounded-md border bg-background p-2"
                      required={Boolean(editor.original[field])}
                      disabled={saving}
                      value={editor.draft[field]}
                      onChange={(event) => {
                        const date = normalizeDueDateInput(event.target.value)
                        setEditor((current) => current && { ...current, draft: { ...current.draft, [field]: date } })
                      }}
                    />
                  </div>
                ))}
              </div>
            )}
            {invalidRange && <p role="alert" className="text-sm text-destructive">Data Start duhet të jetë para ose e njëjtë me datën Due.</p>}
            <DialogFooter>
              <Button type="button" variant="outline" disabled={saving} onClick={() => setEditor(null)}>Anulo</Button>
              <Button type="submit" disabled={!canSave || saving}>
                {saving ? "Duke ruajtur…" : "Ruaj"}
              </Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
