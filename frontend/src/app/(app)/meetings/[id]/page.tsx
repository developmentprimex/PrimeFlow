"use client"

import { Suspense } from "react"
import { useParams } from "next/navigation"
import { MeetingSessionDetail } from "@/components/meeting-notes/session-detail"

export default function MeetingPage() {
  const { id } = useParams<{ id: string }>()
  return <Suspense fallback={<p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>}>
    <MeetingSessionDetail key={id} id={id} />
  </Suspense>
}
