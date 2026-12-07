"use client"

import Link from "next/link"
import { useEffect, useRef } from "react"
import { useRecorder } from "./recorder-provider"

export function RelatedRecordingStatus({ meetingId, meetingIds, projectId, english, onSaved }: {
  meetingId?: string
  meetingIds?: string[]
  projectId?: string
  english: boolean
  onSaved: () => void
}) {
  const recorder = useRecorder()
  const lastSaved = useRef(recorder.savedId)
  useEffect(() => {
    if (recorder.savedId && recorder.savedId !== lastSaved.current) onSaved()
    lastSaved.current = recorder.savedId
  }, [onSaved, recorder.savedId])
  const recordings = recorder.manifest ? [recorder.manifest, ...recorder.recoveries] : recorder.recoveries
  return recordings.filter(({ registration }) => registration && (
    Boolean(projectId && registration.project_id === projectId) ||
    Boolean(registration.meeting_id && (
      registration.meeting_id === meetingId || meetingIds?.includes(registration.meeting_id)
    ))
  )).map(recording => {
    const current = recorder.manifest?.id === recording.id
    let label = english ? "Recording needs recovery" : "Regjistrimi kërkon rikuperim"
    if (current && recorder.state === "recording") {
      label = english ? "Recording in progress" : "Regjistrimi është aktiv"
      if (recorder.uploadWaiting) label += english ? " · Upload pending" : " · Ngarkimi në pritje"
      if (recorder.uploadError) label += english ? " · Upload needs attention" : " · Ngarkimi kërkon vëmendje"
    } else if (current && recorder.state === "paused") {
      label = english ? "Recording paused" : "Regjistrimi në pauzë"
    } else if (current && (recorder.saving || recorder.state === "stopping")) {
      label = english ? "Saving recording" : "Duke ruajtur regjistrimin"
    } else if (current && recorder.uploadWaiting) {
      label = english ? "Recording upload pending" : "Ngarkimi i regjistrimit në pritje"
    }
    return <p key={recording.id} role="status" className="text-sm">
      <Link href="/meeting-recordings" className="font-semibold text-violet-700 underline dark:text-violet-300">{label}</Link>
      {" · "}{recording.title}
    </p>
  })
}
