"use client"

import * as React from "react"
import { toast } from "sonner"

import { DailyReportChoiceControl, dailyChoiceTone, type DailyReportChoice } from "@/components/daily-pm-continuation"
import { useAuth } from "@/lib/auth"
import { taskResponseError } from "@/lib/task-completion"
import { useVisibleRefresh } from "@/lib/use-visible-refresh"

const endpoint = "/reports/daily-deliveries"
const phases = ["M2", "M3"] as const
type Phase = typeof phases[number]
export type StaffDeliveryAnswer = { choice: DailyReportChoice; comment: string }
export type StaffDeliveryAnswers = Partial<Record<Phase, StaffDeliveryAnswer | null>>
type Deliveries = Record<string, StaffDeliveryAnswers>

export function deliveryAnswerText(answers?: StaffDeliveryAnswers) {
  return phases.flatMap((phase) => {
    const answer = answers?.[phase]
    return answer ? [`${phase}: ${answer.choice}${answer.comment ? ` · ${answer.comment}` : ""}`] : []
  }).join("\n")
}

export function DailyTaskDeliveryPrintCell({ answers }: { answers?: StaffDeliveryAnswers }) {
  const lines = phases.flatMap((phase) => {
    const answer = answers?.[phase]
    return answer ? [<div key={phase} className={`px-1 print:[print-color-adjust:exact] ${dailyChoiceTone(answer.choice)}`}>
      <strong>{phase}: {answer.choice}</strong>{answer.comment && ` · ${answer.comment}`}
    </div>] : []
  })
  return <td className="border border-slate-900 px-2 py-2 align-top whitespace-pre-wrap break-words">
    {lines.length ? lines : "—"}
  </td>
}

export function useDailyTaskDelivery(day: string, enabled: boolean, subjectUserId?: string) {
  const { apiFetch, user } = useAuth()
  const key = enabled && user?.id ? `${user.id}:${subjectUserId ?? user.id}:${day}` : ""
  const [state, setState] = React.useState<{ key: string; rows: Deliveries } | null>(null)
  const pendingLoad = React.useRef<{ key: string } | null>(null)
  const load = React.useCallback(async (signal?: AbortSignal) => {
    if (!key) return
    const token = { key }
    pendingLoad.current = token
    try {
      const query = new URLSearchParams({ report_date: day, ...(subjectUserId ? { user_id: subjectUserId } : {}) })
      const response = await apiFetch(`${endpoint}?${query}`, { cache: "no-store", signal })
      if (!response.ok) return
      const rows: Deliveries = await response.json()
      if (!signal?.aborted && pendingLoad.current === token) setState({ key, rows })
    } catch {
      // Retry during the next visible refresh.
    }
  }, [apiFetch, day, key, subjectUserId])

  React.useEffect(() => {
    if (!key) return
    const controller = new AbortController()
    void load(controller.signal)
    return () => controller.abort()
  }, [key, load])
  useVisibleRefresh(load, Boolean(key))

  async function save(taskId: string, report: Phase, choice: DailyReportChoice, comment?: string) {
    const fallback = "Përgjigjja për dorëzimin nuk u ruajt."
    try {
      const response = await apiFetch(`${endpoint}/${taskId}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report_date: day, user_id: subjectUserId, report, choice, comment }),
      })
      if (!response.ok) {
        toast.error(await taskResponseError(response, fallback))
        if (response.status === 403 || response.status === 409) void load()
        return false
      }
      const answer: StaffDeliveryAnswer = await response.json()
      if (pendingLoad.current?.key === key) pendingLoad.current = null
      setState((current) => current?.key === key
        ? { key, rows: { ...current.rows, [taskId]: { ...current.rows[taskId], [report]: answer } } }
        : current)
      return true
    } catch {
      toast.error(fallback)
      return false
    }
  }

  return { key, rows: key && state?.key === key ? state.rows : {}, save, refresh: load }
}

export function DailyTaskDeliveryCell({ taskId, title, className, delivery }: {
  taskId?: string
  title: string
  className?: string
  delivery: ReturnType<typeof useDailyTaskDelivery>
}) {
  const answers = taskId ? delivery.rows[taskId] : undefined
  if (!taskId || !answers) return <td className={className}>—</td>
  const slots = phases.filter((phase) => answers[phase] !== undefined)
  const singleTone = slots.length === 1 ? dailyChoiceTone(answers[slots[0]]?.choice) : ""
  return <td className={`${className ?? ""} ${singleTone}`}>
    {slots.map((phase) => {
      const answer = answers[phase]
      const choice = answer?.choice ?? null
      return <div key={`${delivery.key}:${taskId}:${phase}`} className={`flex items-center gap-1 rounded px-1 py-0.5 ${dailyChoiceTone(choice)}`}>
        <span className="text-[10px] font-semibold">{phase}</span>
        <DailyReportChoiceControl choice={choice} title={title} question={`Dorëzuar për ${phase}?`}
          commentTitle={`Pse nuk është dorëzuar për ${phase}?`} commentLabel={`Komenti i dorëzimit për ${phase}`}
          saveChoice={(next, comment) => delivery.save(taskId, phase, next, comment)} />
        {answer?.comment && <span className="hidden whitespace-pre-wrap print:inline">{answer.comment}</span>}
      </div>
    })}
  </td>
}
