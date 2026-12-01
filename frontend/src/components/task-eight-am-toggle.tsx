"use client"

import * as React from "react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"

export function EightAmButton({ active, disabled, onClick }: {
  active: boolean
  disabled?: boolean
  onClick: () => void
}) {
  return (
    <Button
      type="button"
      variant="outline"
      aria-label="08:00"
      aria-pressed={active}
      title={active ? "Çaktivizo 08:00" : "Aktivizo 08:00"}
      disabled={disabled}
      className={`no-print h-6 shrink-0 px-2 text-xs print:hidden ${active ? "border-red-300 bg-red-100 font-semibold text-red-700 hover:bg-red-200" : "text-muted-foreground"}`}
      onClick={(event) => {
        event.stopPropagation()
        onClick()
      }}
    >
      08:00
    </Button>
  )
}

export function TaskEightAmToggle({ taskId, active, disabled, onSaved, printIndicator }: {
  taskId: string
  active: boolean
  disabled?: boolean
  printIndicator?: boolean
  onSaved: (taskIds: string[], enabled: boolean) => void | Promise<void>
}) {
  const { apiFetch } = useAuth()
  const [saving, setSaving] = React.useState(false)
  const toggle = async () => {
    setSaving(true)
    try {
      const response = await apiFetch(`/tasks/${taskId}/eight-am`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ enabled: !active }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Zgjedhja 08:00 nuk u ruajt.")
      }
      await onSaved(await response.json() as string[], !active)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Zgjedhja 08:00 nuk u ruajt.")
    } finally {
      setSaving(false)
    }
  }
  return <>
    <EightAmButton active={active} disabled={disabled || saving} onClick={() => void toggle()} />
    {active && printIndicator ? <span className="hidden font-semibold text-red-700 print:inline">08:00</span> : null}
  </>
}
