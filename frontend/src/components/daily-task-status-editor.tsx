"use client"

import * as React from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { TaskPauseField } from "@/components/task-pause-field"
import { useAuth } from "@/lib/auth"
import { confirmerLabel, getConfirmerCandidates, getInlineTaskStatusOptions } from "@/lib/task-confirmation"
import { currentTaskPauseDay, editableTaskPause, taskPausePayload, type TaskPauseRange } from "@/lib/task-pause"
import { weeklyPlanStatusBgClass } from "@/lib/weekly-plan-status"
import type { Task, UserLookup } from "@/lib/types"

type Props = {
  task: Task
  status: string
  label: string
  users: UserLookup[]
  subjectUserId?: string
  pausedOnReportDay?: boolean
  pauseLabel?: string
  coloredMenu?: boolean
  onSaved: (task: Task) => Promise<void> | void
}

type RequiredField = "confirmer" | "comment" | "override" | "pause"

export function DailyTaskStatusEditor({ task, status, label, users, subjectUserId, pausedOnReportDay, pauseLabel = "Pauzë", coloredMenu, onSaved }: Props) {
  const { apiFetch } = useAuth()
  const [saving, setSaving] = React.useState(false)
  const [requiredField, setRequiredField] = React.useState<RequiredField | null>(null)
  const [detail, setDetail] = React.useState("")
  const [pauseRange, setPauseRange] = React.useState<TaskPauseRange | null>()
  const inputId = React.useId()
  const options = getInlineTaskStatusOptions(task, status)
  const today = currentTaskPauseDay()
  const existingPause = editableTaskPause(task, today)
  const displayedStatus = status !== "DONE" && (pausedOnReportDay || status === "PAUSED") ? "PAUSED" : status
  const canSubmit = requiredField === "pause"
    ? pauseRange !== undefined && (pauseRange === null || Boolean(detail.trim()))
    : Boolean(detail.trim())

  async function saveStatus(nextStatus: string, field?: RequiredField) {
    setSaving(true)
    try {
      if (field === "comment") {
        const commentResponse = await apiFetch(`/tasks/${task.id}/comment`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ comment: detail.trim(), user_id: subjectUserId }),
        })
        if (!commentResponse.ok) {
          const body = await commentResponse.json().catch(() => null)
          toast.error(typeof body?.detail === "string" ? body.detail : "Komenti nuk u ruajt.")
          return
        }
      }
      const response = await apiFetch(`/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          daily_report_user_id: subjectUserId,
          ...(field === "pause"
            ? { ...taskPausePayload(pauseRange), ...(pauseRange ? { pause_comment: detail.trim() } : {}) }
            : {
              status: nextStatus,
              ...(field === "confirmer" ? { confirmation_assignee_id: detail } : {}),
              ...(field === "override" ? { completion_override_reason: detail.trim() } : {}),
            }),
        }),
      })
      if (!response.ok) {
        const body = await response.json().catch(() => null)
        const error = body?.detail
        if (nextStatus === "DONE" && !field && error?.code === "RLZ_TASK_COMMENT_REQUIRED") {
          setDetail(task.user_comment || "")
          setRequiredField("comment")
        } else if (nextStatus === "DONE" && !field && error?.code === "RLZ_COMPLETION_OVERRIDE_REASON_REQUIRED") {
          setDetail("")
          setRequiredField("override")
        } else {
          toast.error(typeof error === "string" ? error : error?.message || "Statusi nuk u ruajt.")
        }
        return
      }
      const updated = (await response.json()) as Task
      setRequiredField(null)
      window.dispatchEvent(new Event("primex:tasks-changed"))
      try {
        await onSaved(updated)
      } catch {
        toast.error("Statusi u ruajt. Rifresko faqen për ta parë.")
        return
      }
      toast.success(field === "pause" ? (pauseRange === null ? "Pauza u hoq." : "Pauza u ruajt.") : "Statusi u ruajt.")
    } catch {
      toast.error("Statusi nuk u ruajt.")
    } finally {
      setSaving(false)
    }
  }

  const detailLabel = requiredField === "confirmer"
    ? "Konfirmuesi"
    : requiredField === "override" ? "Arsyeja e mbylljes për përgjegjësin" : "Komenti i rezultatit"

  const menuOptions: { value: string; label: string; disabled: boolean }[] = options.map(({ value, label }) => ({
    value,
    label: value === "PAUSE" ? (existingPause ? "Ndrysho pauzën" : pauseLabel) : label,
    disabled: false,
  }))
  if (menuOptions.every(({ value }) => value !== displayedStatus)) {
    menuOptions.unshift({ value: displayedStatus, label: displayedStatus === "PAUSED" ? pauseLabel : label, disabled: true })
  }
  const statusLabel = `Statusi i detyrës: ${task.title}`
  const selectedLabel = menuOptions.find(({ value }) => value === displayedStatus)?.label ?? label

  function chooseStatus(nextStatus: string) {
    if (nextStatus === "PAUSE") {
      setDetail("")
      setPauseRange(existingPause ? undefined : { from: today, until: today })
      setRequiredField("pause")
      return
    }
    if (nextStatus === "WAITING_CONFIRMATION") {
      setDetail(task.confirmation_assignee_id || "")
      setRequiredField("confirmer")
      return
    }
    void saveStatus(nextStatus)
  }

  return (
    <>
      <span className="hidden print:inline">{label}</span>
      {coloredMenu ? (
        <Select value={displayedStatus} onValueChange={chooseStatus} disabled={saving}>
          <SelectTrigger
            aria-label={statusLabel}
            aria-busy={saving}
            title={selectedLabel}
            className="data-[size=default]:h-6 w-full min-w-0 gap-1 rounded border-current/30 px-1.5 py-0 text-[11px] text-inherit shadow-none print:hidden [&_svg]:size-3"
            onClick={(event) => event.stopPropagation()}
          >
            <SelectValue placeholder={selectedLabel}><span className="truncate">{selectedLabel}</span></SelectValue>
          </SelectTrigger>
          <SelectContent position="popper" align="start" className="min-w-36" onClick={(event) => event.stopPropagation()}>
            {menuOptions.filter(({ value }) => value).map(({ value, label, disabled }) => (
              <SelectItem
                key={value}
                value={value}
                disabled={disabled}
                className="cursor-pointer py-0.5 pl-0.5 text-xs focus:ring-1 focus:ring-inset focus:ring-ring"
              >
                <span className={`block w-full rounded-sm px-2 py-1 font-medium ${weeklyPlanStatusBgClass(value === "PAUSE" ? "PAUSED" : value)}`}>{label}</span>
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      ) : <select
        className="w-full cursor-pointer rounded border border-current/30 bg-transparent px-1 py-0.5 text-inherit focus-visible:outline-2 focus-visible:outline-blue-600 disabled:cursor-wait print:hidden"
        aria-label={statusLabel}
        aria-busy={saving}
        value={displayedStatus}
        disabled={saving}
        onClick={(event) => event.stopPropagation()}
        onChange={(event) => chooseStatus(event.target.value)}
      >
        {menuOptions.map(({ value, label, disabled }) => (
          <option key={value} value={value} disabled={disabled} className="bg-background text-foreground">
            {label}
          </option>
        ))}
      </select>}
      <Dialog open={requiredField !== null} onOpenChange={(open) => {
        if (!open && !saving) setRequiredField(null)
      }}>
        <DialogContent className="print:hidden" onClick={(event) => event.stopPropagation()}>
          <DialogHeader>
            <DialogTitle>{requiredField === "pause" ? "Pauza e detyrës" : requiredField === "confirmer" ? "Dërgo për konfirmim" : "Mbyll detyrën"}</DialogTitle>
            <DialogDescription className="break-words">{task.title.split("\n")[0]}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault()
            if (!requiredField || saving || !canSubmit) return
            const nextStatus = requiredField === "pause" ? "PAUSE" : requiredField === "confirmer" ? "WAITING_CONFIRMATION" : "DONE"
            void saveStatus(nextStatus, requiredField)
          }}>
            {requiredField === "pause" ? (
              <>
                <TaskPauseField value={pauseRange} onChange={setPauseRange} existing={existingPause} disabled={saving} />
                {pauseRange && (
                  <>
                    <label htmlFor={inputId} className="block text-sm font-medium">Komenti i pauzës</label>
                    <Textarea id={inputId} required maxLength={500} disabled={saving} value={detail} onChange={(event) => setDetail(event.target.value)} />
                  </>
                )}
              </>
            ) : (
              <>
                <label htmlFor={inputId} className="block text-sm font-medium">{detailLabel}</label>
                {requiredField === "confirmer" ? (
                  <select
                    id={inputId}
                    required
                    disabled={saving}
                    className="w-full rounded-md border bg-background p-2"
                    value={detail}
                    onChange={(event) => setDetail(event.target.value)}
                  >
                    <option value="">Zgjidh konfirmuesin</option>
                    {getConfirmerCandidates(users).map((candidate) => (
                      <option key={candidate.id} value={candidate.id}>{confirmerLabel(candidate)}</option>
                    ))}
                  </select>
                ) : (
                  <Textarea id={inputId} required disabled={saving} value={detail} onChange={(event) => setDetail(event.target.value)} />
                )}
              </>
            )}
            <DialogFooter>
              <Button type="button" variant="outline" disabled={saving} onClick={() => setRequiredField(null)}>Anulo</Button>
              <Button type="submit" disabled={saving || !canSubmit}>{saving ? "Duke ruajtur…" : "Ruaj"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
