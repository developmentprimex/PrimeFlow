"use client"

import * as React from "react"
import Link from "next/link"
import { useParams, useSearchParams } from "next/navigation"
import { MeetingSessionDetail } from "@/components/meeting-notes/session-detail"
import { useAuth } from "@/lib/auth"
import { isoDate, readError, type MeetingNotePageDetail } from "@/lib/meeting-notes"

export default function SharedMeetingPage() {
  const { pageId } = useParams<{ pageId: string }>()
  return <React.Suspense><MeetingProtocol key={pageId} pageId={pageId} /></React.Suspense>
}

function MeetingProtocol({ pageId }: { pageId: string }) {
  const { apiFetch } = useAuth()
  const [page, setPage] = React.useState<MeetingNotePageDetail | null>(null)
  const params = useSearchParams()
  const [error, setError] = React.useState("")

  React.useEffect(() => {
    const controller = new AbortController()
    void apiFetch(`/meeting-notes/pages/${pageId}`, { cache: "no-store", signal: controller.signal }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Faqja e shënimeve nuk u ngarkua."))
      const data = await response.json() as MeetingNotePageDetail
      if (!controller.signal.aborted) {
        setPage(data)
        setError("")
      }
    }).catch((error: Error) => { if (!controller.signal.aborted) setError(error.message) })
    return () => controller.abort()
  }, [apiFetch, pageId])

  if (!page) return error ? <p role="alert" className="text-sm text-destructive">{error}</p>
    : <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>

  const sessions = page.linked_sessions ?? []
  const english = page.meetings.length > 0 && page.meetings.every(meeting => meeting.kind === "EXTERNAL")
  if (!sessions.length) return <div className="space-y-3">
    <Link href="/meetings" className="underline">{english ? "← Meeting protocol" : "← Protokolli i takimeve"}</Link>
    <h1 className="text-xl font-semibold">{page.title}</h1>
    <p>{english ? "No linked sessions." : "Nuk ka seanca të lidhura. Përdor “Zgjidh takimet” te lista e protokollit."}</p>
  </div>

  const requested = params.get("meeting")
  const candidates = sessions.filter(item => item.meeting_id === requested)
  const available = candidates.length ? candidates : sessions
  const today = isoDate(new Date())
  const active = available.find(item => item.date === params.get("date"))
    ?? available.find(item => item.date >= today) ?? available[available.length - 1]

  return <MeetingSessionDetail key={active.meeting_id} id={active.meeting_id}
    protocol={{ pageId, day: active.date, title: page.title }} />
}
