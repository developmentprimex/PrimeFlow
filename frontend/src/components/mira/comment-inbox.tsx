"use client"

import { Fragment, useEffect, useState } from "react"
import Link from "next/link"
import { RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { TaskCommentAssignment, type MiraCommentProposal } from "@/components/mira/meeting-task-comments"
import { useAuth } from "@/lib/auth"
import { formatDateDMY } from "@/lib/dates"
import { json, transcriptTime } from "@/lib/mira"

type CommentRow = {
  id: string
  meeting_id: string
  meeting_title: string
  meeting_date: string
  source_url: string
  comment: string
  speaker: string
  start_ms: number
  reference: string
  task_id: string | null
  task_title: string | null
}
type CommentPage = { items: CommentRow[]; has_more: boolean }
const pageSize = 30

export function AssignMiraComment({ row, onSaved }: { row: Pick<CommentRow, "meeting_id" | "id">; onSaved: () => void }) {
  const { apiFetch } = useAuth()
  const path = `/mira/meeting-catalog/discord/${row.meeting_id}/task-comments`
  const [proposal, setProposal] = useState<MiraCommentProposal | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const result = await json<{ proposals: MiraCommentProposal[] }>(await apiFetch(path))
        if (!active) return
        const item = result.proposals.find(item => item.id === row.id)
        if (!item) setError("Komenti nuk u gjet. Ringarko listën.")
        else setProposal(item)
      } catch {
        if (active) setError("Detyrat e propozuara nuk u ngarkuan. Provo përsëri.")
      }
    }
    void load()
    return () => { active = false }
  }, [apiFetch, path, row.id])

  if (error) return <p role="alert" className="text-destructive">{error}</p>
  if (!proposal) return <p role="status">Duke ngarkuar detyrat…</p>
  if (proposal.saved_task_id) return <Link href={`/tasks/${proposal.saved_task_id}`} className="underline">
    Komenti u ruajt te detyra
  </Link>
  return <TaskCommentAssignment proposal={proposal} path={path} onSaved={onSaved} />
}

export function MiraCommentInbox() {
  const { apiFetch } = useAuth()
  const [status, setStatus] = useState("all")
  const [offset, setOffset] = useState(0)
  const [revision, setRevision] = useState(0)
  const [page, setPage] = useState<CommentPage | null>(null)
  const [expanded, setExpanded] = useState<string | null>(null)
  const [error, setError] = useState("")

  useEffect(() => {
    let active = true
    async function load() {
      try {
        const params = new URLSearchParams({ status, offset: String(offset), limit: String(pageSize) })
        const result = await json<CommentPage>(await apiFetch(`/mira/task-comments?${params}`))
        if (active) setPage(result)
      } catch {
        if (active) setError("Komentet nga Mira nuk u ngarkuan. Provo përsëri.")
      }
    }
    void load()
    return () => { active = false }
  }, [apiFetch, offset, revision, status])

  function resetView() {
    setPage(null)
    setExpanded(null)
    setError("")
  }

  function reload() {
    resetView()
    setRevision(value => value + 1)
  }

  return <section className="space-y-3" aria-label="Komentet nga Mira">
    <div className="flex flex-wrap items-center justify-between gap-2">
      <select aria-label="Gjendja e komentit" value={status} className="h-9 rounded-md border bg-background px-3 text-sm"
        onChange={event => { resetView(); setStatus(event.target.value); setOffset(0) }}>
        <option value="all">Të gjitha gjendjet</option>
        <option value="pending">Pret lidhje me detyrën</option>
        <option value="saved">I ruajtur</option>
      </select>
      <Button variant="outline" onClick={reload}><RefreshCw className="size-4" />Ringarko</Button>
    </div>
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {!page && !error && <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar komentet…</p>}
    {page && (page.items.length ? <Table aria-label="Komentet e detyrave nga Mira" className="min-w-[780px]">
      <TableHeader><TableRow>
        {["Detyra", "Komenti", "Folësi", "Data", "Takimi burimor", "Gjendja"].map(label =>
          <TableHead key={label} scope="col">{label}</TableHead>)}
      </TableRow></TableHeader>
      <TableBody>{page.items.map(row => {
        const key = `${row.meeting_id}/${row.id}`
        return <Fragment key={key}>
          <TableRow>
            <TableCell className="max-w-64 whitespace-normal break-words">{row.task_id && row.task_title
              ? <Link className="font-medium underline" href={`/tasks/${row.task_id}`}>{row.task_title}</Link>
              : row.task_title || row.reference || "—"}</TableCell>
            <TableCell className="max-w-md whitespace-normal break-words">{row.comment}</TableCell>
            <TableCell className="whitespace-normal">{row.speaker || "—"}</TableCell>
            <TableCell><time dateTime={row.meeting_date}>{formatDateDMY(row.meeting_date)}</time></TableCell>
            <TableCell className="max-w-64 whitespace-normal break-words">
              <Link href={row.source_url} className="underline">{row.meeting_title} · {transcriptTime(row.start_ms)}</Link>
            </TableCell>
            <TableCell className="whitespace-normal">
              {row.task_id ? <span className="font-medium">I ruajtur</span> : <Button type="button" variant="outline" size="sm"
                aria-expanded={expanded === key} onClick={() => setExpanded(current => current === key ? null : key)}>
                Pret lidhje me detyrën
              </Button>}
            </TableCell>
          </TableRow>
          {expanded === key && <TableRow><TableCell colSpan={6} className="whitespace-normal">
            <AssignMiraComment row={row} onSaved={() => { reload(); setOffset(0) }} />
          </TableCell></TableRow>}
        </Fragment>
      })}</TableBody>
    </Table> : <p className="py-5 text-sm text-muted-foreground">Nuk ka komente nga Mira për këtë gjendje.</p>)}
    {page && (page.has_more || offset > 0) && <div className="flex justify-end gap-2">
      <Button variant="outline" size="sm" disabled={!offset}
        onClick={() => { resetView(); setOffset(value => value - pageSize) }}>Mëparshëm</Button>
      <Button variant="outline" size="sm" disabled={!page.has_more}
        onClick={() => { resetView(); setOffset(value => value + pageSize) }}>Tjetër</Button>
    </div>}
  </section>
}
