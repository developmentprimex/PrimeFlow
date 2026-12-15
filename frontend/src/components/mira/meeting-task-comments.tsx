"use client"

import { useEffect, useId, useState, type FormEvent } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { json, transcriptTime } from "@/lib/mira"

type TaskOption = { id: string; title: string; project: string | null; assignee: string | null }
export type MiraCommentProposal = {
  id: string
  comment: string
  reference: string
  evidence: string
  speaker: string
  start_ms: number
  segment_id: string
  saved_task_id?: string
  candidates: TaskOption[]
}
type Analysis = { analyzed: boolean; proposals: MiraCommentProposal[] }

export function TaskCommentAssignment({ proposal, path, onSaved }: {
  proposal: MiraCommentProposal
  path: string
  onSaved: (taskId: string) => void
}) {
  const { apiFetch } = useAuth()
  const [taskId, setTaskId] = useState(proposal.candidates.length === 1 ? proposal.candidates[0].id : "")
  const [query, setQuery] = useState("")
  const [matches, setMatches] = useState<TaskOption[] | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const options = matches ?? proposal.candidates

  async function search(event: FormEvent) {
    event.preventDefault()
    if (query.trim().length < 2) return
    setBusy(true)
    setError("")
    try {
      const params = new URLSearchParams({ query: query.trim() })
      setMatches(await json<TaskOption[]>(await apiFetch(`${path}/tasks?${params}`)))
      setTaskId("")
    } catch {
      setError("Kërkimi nuk u krye. Provo përsëri.")
    } finally {
      setBusy(false)
    }
  }

  async function save() {
    setBusy(true)
    setError("")
    try {
      const result = await json<{ saved_task_id: string }>(
        await apiFetch(`${path}/${proposal.id}`, { method: "POST", body: JSON.stringify({ task_id: taskId }) }),
      )
      onSaved(result.saved_task_id)
    } catch (error) {
      setError(error instanceof Error ? error.message : "Komenti nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  return <div className="space-y-2">
    <blockquote className="border-l-2 pl-2 text-xs text-muted-foreground">{proposal.evidence}</blockquote>
    <form onSubmit={search} className="flex flex-wrap items-center gap-2">
      <input aria-label="Kërko detyrën për këtë koment" value={query} onChange={event => setQuery(event.target.value)}
        className="min-w-0 flex-1 rounded-md border bg-background px-2 py-1.5" placeholder="Kërko sipas detyrës, projektit ose emrit" />
      <Button type="submit" size="sm" variant="outline" disabled={busy || query.trim().length < 2}>Kërko</Button>
    </form>
    <div className="flex flex-wrap items-center gap-2">
      <select aria-label="Zgjidh detyrën" value={taskId} onChange={event => setTaskId(event.target.value)}
        className="min-w-0 flex-1 rounded-md border bg-background px-2 py-1.5" disabled={!options.length || busy}>
        <option value="">{options.length ? "Zgjidh detyrën" : "Asnjë detyrë e gjetur"}</option>
        {options.map(task => <option key={task.id} value={task.id}>
          {[task.title, task.assignee, task.project].filter(Boolean).join(" · ")}
        </option>)}
      </select>
      <Button type="button" size="sm" disabled={!taskId || busy} onClick={() => void save()}>Ruaj komentin</Button>
    </div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
  </div>
}

function TaskCommentProposal({ proposal, path, source, onSaved }: {
  proposal: MiraCommentProposal
  path: string
  source: string
  onSaved: (taskId: string) => void
}) {
  return <li className="space-y-2 rounded-md border p-3">
    <p>{proposal.comment}</p>
    <p className="text-xs text-muted-foreground">
      {proposal.reference && <>{proposal.reference} · </>}
      <Link href={source} className="underline">{proposal.speaker} · {transcriptTime(proposal.start_ms)}</Link>
    </p>
    {proposal.saved_task_id ? <Link href={`/tasks/${proposal.saved_task_id}`} className="text-sm underline">
      Komenti u ruajt te detyra
    </Link> : <TaskCommentAssignment proposal={proposal} path={path} onSaved={onSaved} />}
  </li>
}

export function MeetingTaskComments({ meetingId, transcriptUrl }: { meetingId: string; transcriptUrl: string }) {
  const { apiFetch } = useAuth()
  const path = `/mira/meeting-catalog/discord/${meetingId}/task-comments`
  const [analysis, setAnalysis] = useState<Analysis | null>(null)
  const [expanded, setExpanded] = useState(false)
  const listId = useId()
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    let timer: ReturnType<typeof setTimeout> | undefined
    let remainingChecks = 12
    async function load() {
      try {
        const response = await apiFetch(path)
        if (response.status === 403) return
        const result = await json<Analysis>(response)
        if (!active) return
        setAnalysis(current => current?.analyzed ? current : result)
        if (!result.analyzed && remainingChecks-- > 0) timer = setTimeout(() => void load(), 10_000)
      } catch {
        if (active) setError("Komentet nga takimi nuk u ngarkuan.")
      }
    }
    void load()
    return () => { active = false; clearTimeout(timer) }
  }, [apiFetch, path])

  async function analyze() {
    setBusy(true)
    setError("")
    try {
      setAnalysis(await json<Analysis>(await apiFetch(path, { method: "POST" })))
      setExpanded(true)
    } catch (error) {
      setError(error instanceof Error ? error.message : "Transkripti nuk u analizua.")
    } finally {
      setBusy(false)
    }
  }

  if (!analysis) return error ? <p role="alert" className="text-sm text-destructive">{error}</p> : null

  const pending = analysis.proposals.filter(proposal => !proposal.saved_task_id).length

  return <section className="rounded-lg border px-3 py-2 text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <h3 className="font-semibold">Komente për detyrat</h3>
        {analysis.proposals.length > 0 && <span className="text-xs text-muted-foreground">
          {pending > 0 ? `${pending} në pritje` : `${analysis.proposals.length} të ruajtura`}
        </span>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        {(!analysis.analyzed || pending > 0) &&
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={() => void analyze()}>
            {busy ? "Duke analizuar…" : analysis.analyzed ? "Kontrollo përputhjet e mia" : "Analizo transkriptin"}
          </Button>}
        {analysis.proposals.length > 0 && <Button type="button" size="sm" variant="ghost"
          aria-expanded={expanded} aria-controls={listId} onClick={() => setExpanded(value => !value)}>
          {expanded ? "Mbyll komentet" : "Shfaq komentet"}
        </Button>}
      </div>
    </div>
    {error && <p role="alert" className="mt-2 text-destructive">{error}</p>}
    {analysis.analyzed && !analysis.proposals.length && <p className="mt-1 text-muted-foreground">Nuk u gjetën përditësime konkrete për detyrat.</p>}
    {!!analysis.proposals.length && <ul id={listId} hidden={!expanded} className="mt-2 space-y-2">
      {analysis.proposals.map(proposal => <TaskCommentProposal key={proposal.id} proposal={proposal} path={path}
        source={`${transcriptUrl}#segment-${proposal.segment_id}`} onSaved={id => setAnalysis(current => current && ({
          ...current, proposals: current.proposals.map(item => item.id === proposal.id ? { ...item, saved_task_id: id } : item),
        }))} />)}
    </ul>}
  </section>
}
