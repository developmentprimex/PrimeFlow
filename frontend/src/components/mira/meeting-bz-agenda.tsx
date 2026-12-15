"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { json } from "@/lib/mira"

type FollowUp = {
  meeting_id: string
  task_id: string
  fingerprint: string
  title: string
  source: string
  status: "pending" | "clarify" | "confirmed"
  fields: Record<string, { before: string | null; after: string | null }>
}

const fieldLabels: Record<string, string> = {
  title: "Titulli", description: "Description", internal_notes: "Internal Notes",
  checklist: "Checklista", comments: "Komentet", due_date: "Afati",
  priority: "Prioriteti", status: "Statusi",
}

export function LiveMeetingBzAgenda() {
  const { apiFetch } = useAuth()
  const [meetingId, setMeetingId] = useState<string | null>(null)
  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const value = await json<{ meeting_id: string | null }>(await apiFetch("/mira/bz-agenda/live", {
          cache: "no-store", signal: controller.signal,
        }))
        if (!controller.signal.aborted) setMeetingId(value.meeting_id)
      } catch {
        // Keep the last active meeting on a temporary network error.
      }
    }
    void refresh()
    const poll = window.setInterval(() => void refresh(), 15_000)
    return () => { controller.abort(); window.clearInterval(poll) }
  }, [apiFetch])
  return meetingId ? <MeetingBzAgenda key={meetingId} meetingId={meetingId} /> : null
}

export function MeetingBzAgenda({ meetingId }: { meetingId: string }) {
  const { apiFetch } = useAuth()
  const [rows, setRows] = useState<FollowUp[]>([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const path = `/mira/meeting-catalog/discord/${meetingId}/bz-agenda`

  useEffect(() => {
    const controller = new AbortController()
    async function refresh() {
      try {
        const result = await json<FollowUp[]>(await apiFetch(path, { cache: "no-store", signal: controller.signal }))
        if (!controller.signal.aborted) {
          setRows(result)
          setError("")
        }
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : "BZ nuk u ngarkua.")
      }
    }
    if (!busy) void refresh()
    const poll = !busy ? window.setInterval(() => void refresh(), 30_000) : undefined
    return () => { controller.abort(); window.clearInterval(poll) }
  }, [apiFetch, path, busy])

  async function confirm(row: FollowUp, status: "clarify" | "confirmed") {
    setBusy(true)
    setError("")
    try {
      setRows(await json<FollowUp[]>(await apiFetch(path, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ source: row.meeting_id, task: row.task_id, fingerprint: row.fingerprint, status }),
      })))
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : "Konfirmimi nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  if (!rows.length && !error) return null
  return <section className="space-y-2 rounded-md border p-3 text-sm">
    <h3 className="font-semibold">BZ nga takimet paraprake</h3>
    {error && <p role="alert">{error}</p>}
    <ul className="divide-y">
      {rows.map(row => <li key={`${row.meeting_id}:${row.task_id}:${row.fingerprint}`} className="flex flex-wrap items-center justify-between gap-2 py-2">
        <div>
          <Link href={`/tasks/${row.task_id}`} target="_blank" rel="noopener" className="font-medium underline">{row.title}</Link>
          <p className="text-muted-foreground">{row.source} · {row.status === "confirmed" ? "Barazuar" :
            row.status === "clarify" ? "Kërkohet sqarim" : "Në pritje të BZ"}</p>
          {Object.keys(row.fields).length > 0 && <details className="mt-1">
            <summary className="cursor-pointer">Çfarë ndryshoi</summary>
            <dl className="mt-1 space-y-2">
              {Object.entries(row.fields).map(([field, values]) => <div className="whitespace-pre-wrap break-words" key={field}>
                <dt className="font-medium">{fieldLabels[field] || field}</dt>
                {values.before && <dd>Para · {values.before}</dd>}
                <dd>Pas · {values.after || "—"}</dd>
              </div>)}
            </dl>
          </details>}
        </div>
        {row.status !== "confirmed" && <div className="flex flex-wrap gap-2">
          <Button size="sm" variant="outline" disabled={busy} onClick={() => void confirm(row, "clarify")}>Kërkoj sqarim</Button>
          <Button size="sm" disabled={busy} onClick={() => void confirm(row, "confirmed")}>E kuptova</Button>
        </div>}
      </li>)}
    </ul>
  </section>
}
