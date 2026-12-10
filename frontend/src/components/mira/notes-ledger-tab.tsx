"use client"

import * as React from "react"
import Link from "next/link"
import { AlertCircle, Check, CheckCircle2, CircleDot, ExternalLink, Mic } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import {
  groupColors, groups, meetingDisplayDate, meetingDisplayTitle, miraMeetingUrl, type MeetingGroup,
} from "@/components/mira/notetaker-tab"
import { useAuth } from "@/lib/auth"
import { json } from "@/lib/mira"
import { developmentMeetingTitle } from "@/lib/mira-note-groups"
import { cn } from "@/lib/utils"

type LedgerMeeting = {
  id: string; source: "discord"; title: string; group: MeetingGroup; recorder: string | null
  has_custom_title: boolean; started_at: string
}
type Linked = { id: string; title: string }
type Placement = {
  kind: "TASK" | "TASK_COMMENT" | "PX_NOTE" | "MANUAL" | "CLOSED"
  task: Linked | null; note: Linked | null; by: string | null; at: string | null
}
type LedgerItem = {
  id: string; title: string; description: string; project: string | null; deadline_text: string | null
  group: "new" | "existing"; task: Linked | null; owners: string[]; meetings: string[]
  state: "open" | "auto" | "manual" | "closed"; placement: Placement | null; mine: boolean
}
type Ledger = { day: string; meetings: LedgerMeeting[]; items: LedgerItem[] }

const endpoint = "/mira-note-ledger"
const openGroups = { new: "Detyra të reja ose PX Notes", existing: "Te detyrat ekzistuese" } as const
const plannerShortColor = "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"
const time = new Intl.DateTimeFormat("en-GB", { timeZone: "Europe/Budapest", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })

function todayInBudapest() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Budapest" }).format(new Date())
}

function meetingTitle(meeting: LedgerMeeting) {
  const title = meetingDisplayTitle(meeting)
  return meeting.group === "AI_AGENT" && !meeting.has_custom_title ? developmentMeetingTitle(title) : title
}

function placementText(placement: Placement) {
  if (placement.kind === "TASK") return `Detyrë e re: ${placement.task?.title ?? ""}`
  if (placement.kind === "TASK_COMMENT") return `Koment te detyra: ${placement.task?.title ?? ""}`
  if (placement.kind === "PX_NOTE") return `PX Note: ${placement.note?.title ?? ""}`
  if (placement.kind === "CLOSED") return "U mbyll në takim"
  return `Shënuar ${placement.by ? `nga ${placement.by} ` : ""}${placement.at ? `· ${time.format(new Date(placement.at))}` : ""}`.trim()
}

function MeetingChip({ meeting }: { meeting: LedgerMeeting }) {
  const color = meeting.recorder === "px_jav_short" ? plannerShortColor : groupColors[meeting.group]
  return <Link href={miraMeetingUrl(meeting.id, meeting.source, "memory")} title="Hap takimin"
    className={cn("inline-flex max-w-full items-center gap-1 rounded-full px-2 py-0.5 text-xs hover:underline", color)}>
    <Mic aria-hidden className="size-3 shrink-0" />
    <span className="truncate">{meetingTitle(meeting)} · {meetingDisplayDate(meeting.started_at)}</span>
    <ExternalLink aria-hidden className="size-3 shrink-0" />
  </Link>
}

function PointText({ item }: { item: LedgerItem }) {
  // A point for an existing task needs no initials: the task already names who does it.
  const owners = item.group === "new" && item.owners.length ? `${item.owners.join("/")}: ` : ""
  const project = item.project && !item.title.toLowerCase().includes(item.project.toLowerCase()) ? `${item.project} – ` : ""
  return <p className="break-words text-sm">
    {owners && <span className="font-semibold">{owners}</span>}{project}{item.title}
  </p>
}

export function NotesLedgerTab({ initialDay }: { initialDay?: string }) {
  const { apiFetch } = useAuth()
  const [day, setDay] = React.useState(initialDay || todayInBudapest())
  const [group, setGroup] = React.useState<MeetingGroup | "">("")
  const [mine, setMine] = React.useState(false)
  const [ledger, setLedger] = React.useState<Ledger | null>(null)
  const [error, setError] = React.useState("")
  const [busy, setBusy] = React.useState("")
  const [version, setVersion] = React.useState(0)

  React.useEffect(() => {
    let active = true
    async function load() {
      try {
        const data = await json<Ledger>(await apiFetch(`${endpoint}?day=${encodeURIComponent(day)}`))
        if (active) { setLedger(data); setError("") }
      } catch (failure) {
        if (active) setError(failure instanceof Error ? failure.message : "Shënimet nuk u ngarkuan.")
      }
    }
    void load()
    // Mira checks new tasks and PX Notes every few minutes; refresh to show what she found.
    const timer = window.setInterval(() => setVersion(value => value + 1), 60000)
    return () => { active = false; window.clearInterval(timer) }
  }, [apiFetch, day, version])

  async function change(item: LedgerItem, placed: boolean) {
    setBusy(item.id)
    try {
      await json(await apiFetch(`${endpoint}/${item.id}/placed`, { method: placed ? "POST" : "DELETE" }))
      setVersion(value => value + 1)
    } catch (failure) {
      toast.error(failure instanceof Error ? failure.message : "Ndryshimi nuk u ruajt.")
    } finally {
      setBusy("")
    }
  }

  const meetings = new Map((ledger?.meetings ?? []).map(meeting => [meeting.id, meeting]))
  const visible = (ledger?.items ?? []).filter(item => (!mine || item.mine)
    && (!group || item.meetings.some(id => meetings.get(id)?.group === group)))
  const open = visible.filter(item => item.state === "open")
  const done = visible.filter(item => item.state !== "open")
  const counts = {
    total: visible.length, open: open.length,
    manual: visible.filter(item => item.state === "manual").length,
    auto: visible.filter(item => item.state === "auto" || item.state === "closed").length,
  }

  function row(item: LedgerItem) {
    const placed = item.state !== "open"
    const placement = item.placement
    return <li key={item.id} className="flex items-start gap-3 rounded-lg border bg-card px-3 py-2.5">
      {placed
        ? <CheckCircle2 aria-hidden className="mt-0.5 size-4 shrink-0 text-emerald-600" />
        : <CircleDot aria-hidden className="mt-0.5 size-4 shrink-0 text-red-600" />}
      <div className="min-w-0 flex-1 space-y-1">
        <PointText item={item} />
        {item.task && <p className="text-xs text-muted-foreground">Detyra: <Link className="underline" href={`/tasks/${item.task.id}`}>{item.task.title}</Link></p>}
        {placement && <p className="text-xs text-muted-foreground">
          {placement.task && placement.kind !== "MANUAL"
            ? <>{placementText(placement).split(":")[0]}: <Link className="underline" href={`/tasks/${placement.task.id}`}>{placement.task.title}</Link></>
            : placementText(placement)}
          {item.state === "manual" && <Button type="button" variant="link" size="sm" className="ml-1 h-auto p-0 text-xs"
            disabled={busy === item.id} onClick={() => void change(item, false)}>Kthe</Button>}
        </p>}
        <div className="flex flex-wrap gap-1.5">
          {item.meetings.map(id => meetings.get(id)).filter(Boolean).map(meeting =>
            <MeetingChip key={meeting!.id} meeting={meeting!} />)}
        </div>
      </div>
      {placed
        ? <span className={cn("shrink-0 rounded-full px-2 py-0.5 text-xs", item.state === "manual"
            ? "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"
            : "bg-emerald-100 text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200")}>
            {item.state === "manual" ? "Manualisht" : "Nga Mira"}</span>
        : <Button type="button" size="sm" variant="outline" className="shrink-0" disabled={busy === item.id}
            onClick={() => void change(item, true)}><Check aria-hidden className="size-4" />Është vendosur</Button>}
    </li>
  }

  return <section className="mt-5 space-y-4">
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-sm font-medium">Data
        <input type="date" value={day} onChange={event => { if (event.target.value) { setLedger(null); setDay(event.target.value) } }}
          className="h-9 rounded-md border bg-background px-2 font-normal" />
      </label>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Lloji i takimit">
        {(["", "1H", "AI_AGENT", "OTHER"] as const).map(value =>
          <Button key={value} type="button" size="sm" variant={group === value ? "default" : "outline"}
            className={value && group !== value ? groupColors[value] : undefined}
            aria-pressed={group === value} onClick={() => setGroup(value)}>
            {value ? groups[value] : "Të gjitha"}
          </Button>)}
      </div>
      <Button type="button" size="sm" variant={mine ? "default" : "outline"} aria-pressed={mine}
        className="ml-auto" onClick={() => setMine(value => !value)}>Vetëm të mijat</Button>
    </div>

    {error && <p role="alert" className="text-sm text-red-700 dark:text-red-300">{error}</p>}
    {ledger === null && !error ? <p role="status" className="text-sm">Po ngarkohen shënimet…</p> : ledger && <>
      {counts.total === 0
        ? <p className="rounded-lg border px-4 py-3 text-sm text-muted-foreground">Nuk ka shënime nga takimet e kësaj dite.</p>
        : <div role="status" className={cn("flex items-center gap-2 rounded-lg px-4 py-3 text-sm font-semibold", counts.open
            ? "bg-red-50 text-red-800 dark:bg-red-950/40 dark:text-red-200"
            : "bg-emerald-50 text-emerald-800 dark:bg-emerald-950/40 dark:text-emerald-200")}>
            {counts.open ? <AlertCircle aria-hidden className="size-4" /> : <CheckCircle2 aria-hidden className="size-4" />}
            {counts.open ? `${counts.open} ${counts.open === 1 ? "shënim pa u vendosur" : "shënime pa u vendosur"}`
              : "Të gjitha shënimet janë vendosur"}
          </div>}
      <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        {([["Shënime", counts.total], ["Vendosur nga Mira", counts.auto], ["Vendosur manualisht", counts.manual],
          ["Pa u vendosur", counts.open]] as const).map(([label, value]) =>
          <div key={label} className="rounded-lg bg-muted/60 px-4 py-3">
            <dt className="text-xs text-muted-foreground">{label}</dt>
            <dd className={cn("text-2xl font-semibold tabular-nums", label === "Pa u vendosur" && value > 0 && "text-red-700 dark:text-red-300")}>{value}</dd>
          </div>)}
      </dl>
      {open.length > 0 && <div className="space-y-2">
        <h2 className="text-base font-semibold">Pa u vendosur</h2>
        {(["new", "existing"] as const).map(key => {
          const rows = open.filter(item => item.group === key)
          return rows.length > 0 && <div key={key} className="space-y-1.5">
            <h3 className="text-sm text-muted-foreground">{openGroups[key]}</h3>
            <ul className="space-y-1.5">{rows.map(row)}</ul>
          </div>
        })}
      </div>}
      {done.length > 0 && <div className="space-y-2">
        <h2 className="text-base font-semibold">Të vendosura</h2>
        <ul className="space-y-1.5">{done.map(row)}</ul>
      </div>}
    </>}
  </section>
}
