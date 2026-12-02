"use client"

import Link from "next/link"
import { Plus, X } from "lucide-react"
import { useEffect, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { getPlainMarkedText } from "@/lib/note-markup"
import { weeklyPlannerStatusClasses } from "@/lib/weekly-planner-card-style"
import { cn } from "@/lib/utils"

type ApiFetch = ReturnType<typeof useAuth>["apiFetch"]
type ShortTask = {
  kind: "px_jav" | "task"
  reference_id: string
  task_id: string
  title: string
  project_id: string | null
  project_title: string | null
  assignments: { user_id: string | null; name: string | null; task_id: string; due_date: string | null; status: string }[]
  is_bllok: boolean
  is_r1: boolean
  is_1h_report: boolean
  is_deadline_important: boolean
}

const statusLabels: Record<string, string> = {
  TODO: "Për t’u bërë", IN_PROGRESS: "Në punë", DONE: "Kryer",
  WAITING_CLIENT: "Në pritje të klientit", WAITING_CONFIRMATION: "Në pritje të konfirmimit", PAUSED: "Pauzë",
}
const dateFormat = new Intl.DateTimeFormat("sq-AL", { day: "numeric", month: "short", timeZone: "Europe/Budapest" })
const root = (week: string) => `/weekly-planner-short/${week}`
const selectionKey = (task: ShortTask) => `${task.kind}/${task.reference_id}`

async function addToShort(apiFetch: ApiFetch, week: string, id: string) {
  const response = await apiFetch(`${root(week)}/plan/tasks/${id}`, { method: "PUT" })
  if (!response.ok) throw new Error("Përzgjedhja nuk u ruajt.")
}

export function AddToWeeklyShortButton({ apiFetch, taskId, week, compact = false }: {
  apiFetch: ApiFetch
  taskId: string
  week: string
  compact?: boolean
}) {
  const [saving, setSaving] = useState(false)
  const label = "Shto te plani Short"
  return (
    <button type="button" aria-label={compact ? label : undefined} title={compact ? label : undefined}
      disabled={saving}
      className={cn("inline-flex shrink-0 items-center justify-center gap-1 rounded border border-current/20 bg-white/80 text-slate-800 hover:bg-white disabled:opacity-50",
        compact ? "size-5" : "px-2 py-1 text-xs")}
      onClick={async (event) => {
        event.stopPropagation()
        setSaving(true)
        try {
          await addToShort(apiFetch, week, taskId)
          toast.success("Detyra është në planin Short.", {
            action: { label: "Hap planin", onClick: () => window.location.assign(`/weekly-planner-short?week=${week}#confirmed-week-plan`) },
          })
        } catch {
          toast.error("Detyra nuk u shtua në planin Short.")
        } finally {
          setSaving(false)
        }
      }}>
      <Plus className="size-3" aria-hidden="true" />{!compact && label}
    </button>
  )
}

function ShortCard({ task, removing, onRemove }: { task: ShortTask; removing: boolean; onRemove: () => void }) {
  const status = task.assignments.find((assignment) => assignment.status !== "DONE")?.status ?? "DONE"
  const flags = [
    [task.is_bllok, "BLL", "border-red-200 bg-red-50 text-red-800"],
    [task.is_r1, "R1", "border-indigo-200 bg-indigo-50 text-indigo-800"],
    [task.is_1h_report, "1H", "border-amber-200 bg-amber-50 text-amber-800"],
    [task.is_deadline_important, "DL", "border-red-200 bg-red-50 text-red-800"],
  ] as const
  const title = getPlainMarkedText(task.title)
  const color = task.is_deadline_important && status !== "DONE"
    ? "border-red-800 bg-red-600 text-white"
    : weeklyPlannerStatusClasses(status)
  return (
    <li className={cn("rounded-md border px-2.5 py-2 text-sm", color)}>
      <div className="flex items-start gap-2">
        <Link className="min-w-0 flex-1 break-words font-semibold hover:underline" href={`/tasks/${task.task_id}`}>{title}</Link>
        <div className="flex shrink-0 items-center gap-1">
          {flags.map(([enabled, label, style]) => enabled && <span key={label}
            className={cn("rounded-full border px-1.5 py-0.5 text-xs font-medium", style)}>{label}</span>)}
          <button type="button" className="inline-flex size-6 items-center justify-center rounded hover:bg-black/10 disabled:opacity-50"
            aria-label={`Hiqe nga plani Short: ${title}`} disabled={removing} onClick={onRemove}>
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>
      </div>
      <ul className="mt-1 space-y-0.5 text-xs">
        {task.assignments.map((entry) => (
          <li key={`${entry.task_id}:${entry.user_id ?? ""}`} className="flex flex-wrap gap-x-1.5">
            {entry.task_id === task.task_id ? <span>{entry.name ?? "Pa përgjegjës"}</span>
              : <Link className="underline underline-offset-2" href={`/tasks/${entry.task_id}`}>{entry.name ?? "Pa përgjegjës"}</Link>}
            <span>· {entry.due_date ? dateFormat.format(new Date(entry.due_date)) : "Pa afat"}</span>
            <span>· {statusLabels[entry.status] ?? entry.status}</span>
          </li>
        ))}
      </ul>
    </li>
  )
}

export function WeeklyPlannerShortPlan({ week }: { week: string }) {
  const { apiFetch } = useAuth()
  const [cards, setCards] = useState<ShortTask[]>([])
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [revision, setRevision] = useState(0)
  const [open, setOpen] = useState(false)
  const [query, setQuery] = useState("")
  const [results, setResults] = useState<ShortTask[] | null>(null)
  const [searchError, setSearchError] = useState(false)
  const [pending, setPending] = useState<string | null>(null)

  useEffect(() => {
    const controller = new AbortController()
    let requestNumber = 0
    async function load() {
      const request = ++requestNumber
      const isCurrent = () => !controller.signal.aborted && request === requestNumber
      try {
        const response = await apiFetch(`${root(week)}/plan`, { signal: controller.signal })
        if (!response.ok) throw new Error()
        const items = await response.json() as ShortTask[]
        if (isCurrent()) {
          setCards(items)
          setFailed(false)
        }
      } catch {
        if (isCurrent()) setFailed(true)
      } finally {
        if (isCurrent()) setLoading(false)
      }
    }
    void load()
    window.addEventListener("focus", load)
    return () => { controller.abort(); window.removeEventListener("focus", load) }
  }, [apiFetch, week, revision])

  useEffect(() => {
    if (!open) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      try {
        const response = await apiFetch(`${root(week)}/task-candidates?q=${encodeURIComponent(query.trim())}`, { signal: controller.signal })
        if (!response.ok) throw new Error()
        const items = await response.json() as ShortTask[]
        if (!controller.signal.aborted) {
          setResults(items)
          setSearchError(false)
        }
      } catch {
        if (!controller.signal.aborted) setSearchError(true)
      }
    }, 200)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [apiFetch, open, query, week, revision])

  async function update(task: ShortTask, include: boolean) {
    if (pending) return
    setPending(selectionKey(task))
    try {
      if (include) {
        await addToShort(apiFetch, week, task.task_id)
        setResults((items) => items?.filter((item) => selectionKey(item) !== selectionKey(task)) ?? null)
      } else {
        const response = await apiFetch(`${root(week)}/plan/${selectionKey(task)}`, { method: "DELETE" })
        if (!response.ok) throw new Error()
      }
      setRevision((value) => value + 1)
    } catch {
      toast.error(include ? "Detyra nuk u shtua në planin Short." : "Detyra nuk u hoq nga plani Short.")
    } finally {
      setPending(null)
    }
  }

  const groups = new Map<string | null, ShortTask[]>()
  for (const card of cards) {
    const group = groups.get(card.project_id) ?? []
    group.push(card)
    groups.set(card.project_id, group)
  }
  const projects = [...groups.values()].sort((a, b) => {
    if (!a[0].project_title) return b[0].project_title ? 1 : 0
    return b[0].project_title ? a[0].project_title.localeCompare(b[0].project_title, "sq") : -1
  })

  return (
    <section id="confirmed-week-plan" className="scroll-mt-5 space-y-3 border-t pt-5" aria-labelledby="confirmed-week-plan-title">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h2 id="confirmed-week-plan-title" className="text-lg font-semibold">Plani i konfirmuar i javës</h2>
        <Button type="button" size="sm" onClick={() => { setQuery(""); setResults(null); setSearchError(false); setOpen(true) }}>
          <Plus aria-hidden="true" /> Shto detyrë ekzistuese
        </Button>
      </div>
      {loading && <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar planin…</p>}
      {failed && <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
        Plani nuk u ngarkua.<Button type="button" size="sm" variant="outline" onClick={() => setRevision((value) => value + 1)}>Provo përsëri</Button>
      </div>}
      {!loading && !failed && cards.length === 0 && <p className="text-sm text-muted-foreground">Ende s’ka detyra të konfirmuara për këtë javë.</p>}
      <div className="grid gap-3 @min-[48rem]:grid-cols-2 @min-[78rem]:grid-cols-3">
        {projects.map((tasks) => (
          <div key={tasks[0].project_id ?? ""} className="min-w-0 space-y-2 rounded-lg border bg-muted/50 p-3">
            <h3 className="break-words font-medium">{tasks[0].project_title ?? "Detyra pa projekt"}</h3>
            <ul className="space-y-1.5">
              {tasks.map((task) => <ShortCard key={selectionKey(task)} task={task}
                removing={pending === selectionKey(task)} onRemove={() => void update(task, false)} />)}
            </ul>
          </div>
        ))}
      </div>
      <Dialog open={open} onOpenChange={setOpen}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Shto detyrë në planin Short</DialogTitle>
            <DialogDescription>Kërko sipas titullit, projektit ose përgjegjësit.</DialogDescription>
          </DialogHeader>
          <Input aria-label="Kërko detyrë" value={query} maxLength={160} onChange={(event) => {
            setResults(null); setSearchError(false); setQuery(event.target.value)
          }} />
          {searchError ? <p role="alert" className="text-sm">Kërkimi dështoi. Provo përsëri.</p>
            : results === null ? <p role="status" className="text-sm text-muted-foreground">Duke kërkuar…</p>
              : results.length === 0 ? <p className="text-sm text-muted-foreground">S’u gjetën detyra për të shtuar.</p>
                : <ul className="max-h-80 divide-y overflow-y-auto">
                  {results.map((task) => (
                    <li key={selectionKey(task)} className="flex items-center gap-2 py-2">
                      <div className="min-w-0 flex-1 break-words">
                        <p className="text-sm font-medium">{getPlainMarkedText(task.title)}</p>
                        <p className="text-xs text-muted-foreground">{[task.project_title, ...task.assignments.map((entry) => entry.name)].filter(Boolean).join(" · ")}</p>
                      </div>
                      <Button type="button" size="sm" variant="outline" aria-label={`Shto ${getPlainMarkedText(task.title)}`}
                        disabled={pending !== null} onClick={() => void update(task, true)}>Shto</Button>
                    </li>
                  ))}
                </ul>}
        </DialogContent>
      </Dialog>
    </section>
  )
}
