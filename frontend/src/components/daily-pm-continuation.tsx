"use client"

import * as React from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { DAILY_RLZ_REASONS } from "@/lib/daily-rlz-ui"
import { taskResponseError } from "@/lib/task-completion"
import { useVisibleRefresh } from "@/lib/use-visible-refresh"

export type DailyReportChoice = "PO" | "JO"
type Choice = DailyReportChoice
type Choices = Record<string, Choice | null>
const endpoint = "/m2-reporting-points/daily-pm-continuations"

export function useDailyPmContinuation(day: string, enabled: boolean, subjectUserId?: string) {
  const { apiFetch, user } = useAuth()
  const key = enabled && user?.id ? `${user.id}:${subjectUserId ?? user.id}:${day}` : ""
  const [state, setState] = React.useState<{ key: string; choices: Choices } | null>(null)
  const pendingLoad = React.useRef<{ key: string } | null>(null)

  const load = React.useCallback(async (signal?: AbortSignal) => {
    if (!key) return
    const request = { key }
    pendingLoad.current = request
    try {
      const query = new URLSearchParams({ report_date: day, ...(subjectUserId ? { user_id: subjectUserId } : {}) })
      const response = await apiFetch(`${endpoint}?${query}`, { cache: "no-store", signal })
      if (!response.ok) return
      const choices: Choices = await response.json()
      if (!signal?.aborted && pendingLoad.current === request) setState({ key, choices })
    } catch {
      // A later visible refresh can retry without interrupting the report.
    }
  }, [apiFetch, day, key, subjectUserId])

  React.useEffect(() => {
    if (!key) return
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [key, load])
  useVisibleRefresh(load, Boolean(key))

  async function save(taskId: string, choice: Choice, comment?: string, reasonCode?: string) {
    const fallback = "Përgjigjja për PM nuk u ruajt."
    try {
      const response = await apiFetch(`${endpoint}/${taskId}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report_date: day, choice, user_id: subjectUserId, comment, reason_code: reasonCode }),
      })
      if (!response.ok) {
        toast.error(await taskResponseError(response, fallback))
        if (response.status === 403 || response.status === 409) void load()
        return false
      }
      if (pendingLoad.current?.key === key) pendingLoad.current = null
      setState((current) => current?.key === key
        ? { key, choices: { ...current.choices, [taskId]: choice } }
        : current)
      return true
    } catch {
      toast.error(fallback)
      return false
    }
  }

  return { choices: key && state?.key === key ? state.choices : {}, save }
}

export function DailyPmContinuationCell({ taskId, title, className, continuation }: {
  taskId?: string
  title: string
  className?: string
  continuation: ReturnType<typeof useDailyPmContinuation>
}) {
  const choice = taskId ? continuation.choices[taskId] : undefined
  if (!taskId || choice === undefined) return <td className={className}>—</td>
  return <td className={`${className ?? ""} ${dailyChoiceTone(choice)}`}>
    <DailyReportChoiceControl choice={choice} title={title} question="Vazhdon në PM?"
      commentTitle="Pse nuk vazhdon në PM?" commentLabel="Komenti për PM"
      requireReason
      saveChoice={(next, comment, reasonCode) => continuation.save(taskId, next, comment, reasonCode)} />
  </td>
}

export function dailyChoiceTone(choice?: Choice | null) {
  return choice === "PO" ? "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-100"
    : choice === "JO" ? "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-100" : ""
}

export function DailyReportChoiceControl({ choice, title, question, commentTitle, commentLabel, requireReason = false, saveChoice }: {
  choice: Choice | null
  title: string
  question: string
  commentTitle: string
  commentLabel: string
  requireReason?: boolean
  saveChoice: (choice: Choice, comment?: string, reasonCode?: string) => Promise<boolean>
}) {
  const [saving, setSaving] = React.useState(false)
  const [showComment, setShowComment] = React.useState(false)
  const [comment, setComment] = React.useState("")
  const [reasonCode, setReasonCode] = React.useState("")
  const heading = title.split("\n")[0]
  const canSubmitNo = Boolean(comment.trim() && (!requireReason || reasonCode))
  const save = async (next: Choice, explanation?: string, reason?: string) => {
    setSaving(true)
    try {
      if (await saveChoice(next, explanation, reason)) setShowComment(false)
    } finally {
      setSaving(false)
    }
  }
  return (
    <>
      <span className="hidden print:inline">{choice || "—"}</span>
      <select
        aria-label={`${question} ${heading}`}
        className="w-full cursor-pointer rounded border border-current/30 bg-transparent px-1 py-0.5 font-semibold focus-visible:outline-2 focus-visible:outline-blue-600 disabled:cursor-wait print:hidden"
        aria-busy={saving}
        disabled={saving}
        value={choice ?? ""}
        onMouseDown={(event) => event.stopPropagation()}
        onClick={(event) => event.stopPropagation()}
        onChange={async (event) => {
          const value = event.currentTarget.value
          if (saving || (value !== "PO" && value !== "JO") || value === choice) return
          if (value === "JO") {
            setComment("")
            setReasonCode("")
            setShowComment(true)
          } else await save("PO")
        }}
      >
        <option value="" disabled>—</option>
        <option value="PO" className="bg-background text-foreground">PO</option>
        <option value="JO" className="bg-background text-foreground">JO</option>
      </select>
      <Dialog open={showComment} onOpenChange={(open) => { if (!saving) setShowComment(open) }}>
        <DialogContent onClick={(event) => event.stopPropagation()} onMouseDown={(event) => event.stopPropagation()}>
          <DialogHeader>
            <DialogTitle>{commentTitle}</DialogTitle>
            <DialogDescription>{heading}</DialogDescription>
          </DialogHeader>
          <form className="space-y-3" onSubmit={(event) => {
            event.preventDefault()
            if (!saving && canSubmitNo) void save("JO", comment.trim(), requireReason ? reasonCode : undefined)
          }}>
            {requireReason && <label className="block space-y-1 text-sm font-medium">
              <span>Arsyeja</span>
              <select className="block w-full rounded-md border bg-background px-3 py-2 text-sm"
                value={reasonCode} onChange={(event) => setReasonCode(event.target.value)} required disabled={saving}>
                <option value="" disabled>Zgjidh arsyen</option>
                {DAILY_RLZ_REASONS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
            </label>}
            <Textarea aria-label={commentLabel} value={comment} maxLength={4000}
              onChange={(event) => setComment(event.target.value)} required disabled={saving} />
            <DialogFooter>
              <Button type="button" variant="outline" disabled={saving} onClick={() => setShowComment(false)}>Anulo</Button>
              <Button type="submit" disabled={saving || !canSubmitNo}>Ruaj</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </>
  )
}
