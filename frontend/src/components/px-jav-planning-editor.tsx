"use client"

import { useId, useRef, useState, type ReactNode } from "react"
import { toast } from "sonner"
import { PxJavUserPicker, pxJavUserName } from "@/components/px-jav-user-picker"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useAuth } from "@/lib/auth"
import { formatPxJavDate, parsePxJavDate, pxJavPlanningUsers } from "@/lib/px-jav-planning"
import { taskDateKey } from "@/lib/task-calendar-date"
import type { PlanNote, PxJavPlanningBrief, UserLookup } from "@/lib/types"

export function PxJavPlanningEditor({ note, users, disabled, onSaved }: {
  note: PlanNote
  users: UserLookup[]
  disabled?: boolean
  onSaved: (note: PlanNote) => void
}) {
  const { apiFetch } = useAuth()
  const [patch, setPatch] = useState<Partial<PxJavPlanningBrief> | null>(null)
  const queue = useRef(Promise.resolve())
  const pending = useRef(0)
  const [resetCount, setResetCount] = useState(0)
  const id = useId()
  const brief = { ...note.planning_brief, ...patch }
  const locked = disabled || note.status === "CLOSED"

  function save(fields: Partial<PxJavPlanningBrief>) {
    if (locked) return
    pending.current += 1
    setPatch((current) => ({ ...current, ...fields }))
    queue.current = queue.current.then(async () => {
      try {
        const response = await apiFetch(`/plan-notes/${note.id}`, {
          method: "PATCH",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ planning_brief: { ...brief, ...fields }, planning_fields: Object.keys(fields) }),
        })
        if (!response.ok) throw new Error()
        onSaved(await response.json() as PlanNote)
      } catch {
        setResetCount((value) => value + 1)
        toast.error("Planifikimi nuk u ruajt. Provo përsëri.")
      } finally {
        pending.current -= 1
        if (pending.current === 0) setPatch(null)
      }
    })
  }

  function row(label: string, control: ReactNode) {
    return <div className="grid min-h-6 grid-cols-[64px_minmax(0,1fr)]">
      <label htmlFor={`${id}-${label}`} className="bg-muted px-1 py-0.5 text-[10px] font-semibold">{label}</label>
      {control}
    </div>
  }

  function input(label: string, field: "dl" | "sq") {
    const value = brief[field] || ""
    return row(label, <Input key={`${resetCount}:${value}`} id={`${id}-${label}`} defaultValue={value} disabled={locked}
      className="h-6 rounded-none border-0 px-1.5 text-[11px] shadow-none"
      onKeyDown={(event) => { if (event.key === "Enter") event.currentTarget.blur() }}
      onBlur={(event) => {
        const text = event.currentTarget.value.trim()
        const date = field === "dl" ? parsePxJavDate(text, taskDateKey(new Date().toISOString())!) : null
        if (text !== value) void save({ [field]: date ? formatPxJavDate(date) : text })
      }} />)
  }

  function select(label: string, value: string, options: string[], onChange: (value: string) => void) {
    return <Select value={value || "—"} onValueChange={onChange} disabled={locked}>
      <SelectTrigger id={`${id}-${label}`} className="h-6 w-fit min-w-20 px-1.5 text-[11px]"><SelectValue /></SelectTrigger>
      <SelectContent>{["—", ...options].map((item) => <SelectItem value={item} key={item}>{item}</SelectItem>)}</SelectContent>
    </Select>
  }

  function usersPicker(field: "kush" | "dg_kush", label: string) {
    const idsField = field === "kush" ? "kush_user_ids" : "dg_kush_user_ids"
    const selected = brief[idsField]?.length ? brief[idsField] : pxJavPlanningUsers(brief[field], users)
    return <PxJavUserPicker label={label} users={users} selected={selected} disabled={locked}
      legacyText={brief[field]} onChange={(ids) => {
        const names = ids.map((id) => {
          const user = users.find((entry) => entry.id === id)
          return user ? pxJavUserName(user) : id
        })
        void save({ [field]: names.join(", "), [idsField]: ids })
      }} />
  }

  return <div className="divide-y rounded border bg-background" aria-busy={Boolean(patch)}>
    {input("DL", "dl")}
    {row("DG", <div className="flex min-w-0 items-center gap-1 p-0.5">
      {select("DG", brief.dg === true ? "Po" : brief.dg === false ? "Jo" : "", ["Jo", "Po"],
        (value) => void save({ dg: value === "—" ? null : value === "Po" }))}
      {brief.dg === true && usersPicker("dg_kush", "DG · KUSH")}
    </div>)}
    {row("HAPAT", <div className="p-0.5">{select("HAPAT", brief.hapat || "", ["Jo", "Po"], (value) => void save({ hapat: value === "—" ? null : value }))}</div>)}
    {row("KUSH", usersPicker("kush", "KUSH"))}
    {input("SQ", "sq")}
    {row("LLOJI DET", <div className="p-0.5">{select("LLOJI DET", brief.lloji_det || "", ["1H", "P", "BLLOK", "R1"],
      (value) => void save({ lloji_det: value === "—" ? null : value as PxJavPlanningBrief["lloji_det"] }))}</div>)}
  </div>
}
