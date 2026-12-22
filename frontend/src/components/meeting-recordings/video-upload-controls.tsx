"use client"

import * as React from "react"
import Link from "next/link"
import { Upload } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { useAuth } from "@/lib/auth"
import { createVideoUploader, uploadVideoMime } from "@/lib/recording-video-upload"
import { recordingJson, RetryableRecordingUploadError, type RecordingUploader } from "@/lib/recording-outbox"
import type { MeetingRecording } from "@/lib/recording-types"

type VideoRecordingFields = {
  title: string; description: string | null; meeting_id: string | null; project_id: string | null
  occurrence_date?: string; note_page_id?: string | null
}

export function VideoUploadControls({ fields, canUpload, onChoose, onActiveChange, onSaved }: {
  fields: VideoRecordingFields
  canUpload: boolean
  onChoose: (title: string) => void
  onActiveChange: (active: boolean) => void
  onSaved: (id: string) => void
}) {
  const { apiFetch, user } = useAuth()
  const input = React.useRef<HTMLInputElement>(null)
  const [file, setFile] = React.useState<File | null>(null)
  const [job, setJob] = React.useState<RecordingUploader | null>(null)
  const running = React.useRef(false)
  const [busy, setBusy] = React.useState(false)
  const [progress, setProgress] = React.useState(0)
  const [error, setError] = React.useState("")
  const [waitingForNetwork, setWaitingForNetwork] = React.useState(false)
  const [saved, setSaved] = React.useState<MeetingRecording | null>(null)

  const clear = React.useCallback(() => {
    onActiveChange(false)
    setJob(null)
    setFile(null)
    if (input.current) input.current.value = ""
  }, [onActiveChange])

  const run = React.useCallback(async (uploader: RecordingUploader) => {
    if (running.current) return
    running.current = true
    setBusy(true)
    setError("")
    setWaitingForNetwork(false)
    try {
      const result: MeetingRecording = await uploader.complete()
      clear()
      setSaved(result)
      onSaved(result.id)
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
      setWaitingForNetwork(e instanceof RetryableRecordingUploadError)
    } finally {
      running.current = false
      setBusy(false)
    }
  }, [clear, onSaved])

  React.useEffect(() => {
    if (!job) return
    const warn = (event: BeforeUnloadEvent) => { event.preventDefault(); event.returnValue = "" }
    const resume = () => { if (waitingForNetwork) void run(job) }
    window.addEventListener("beforeunload", warn)
    window.addEventListener("online", resume)
    return () => {
      window.removeEventListener("beforeunload", warn)
      window.removeEventListener("online", resume)
    }
  }, [job, run, waitingForNetwork])

  function start() {
    if (running.current || job || !file || !user || !canUpload) return
    const mime = uploadVideoMime(file)
    if (!mime || !file.size) return
    const uploader = createVideoUploader(file, user.id, {
      ...fields, capture_source_type: "upload", mime_type: mime,
      has_microphone_audio: false, has_system_audio: false,
      consent_acknowledged: true, recording_started_at: new Date().toISOString(),
    }, apiFetch, setProgress)
    onActiveChange(true)
    setProgress(0)
    setJob(uploader)
    void run(uploader)
  }

  async function discard() {
    if (!job || running.current) return
    running.current = true
    setBusy(true)
    setWaitingForNetwork(false)
    try {
      const response = await apiFetch(`/meeting-recordings/${job.id}/fail`, {
        method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ reason: "discarded" }),
        signal: AbortSignal.timeout(15_000),
      })
      if (response.status !== 404) await recordingJson(response)
      clear()
      setError("")
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e))
    } finally {
      running.current = false
      setBusy(false)
    }
  }

  const savedQuery = new URLSearchParams()
  if (saved?.meeting_id) savedQuery.set("fromMeeting", saved.meeting_id)
  if (saved?.occurrence_date) savedQuery.set("fromSession", saved.occurrence_date)
  const percent = Math.floor(progress * 100)
  return <div className="space-y-3">
    <div className="max-w-xl space-y-2">
      <Label htmlFor="recording-video-file">Skedari i videos (MP4 ose WebM)</Label>
      <Input ref={input} id="recording-video-file" type="file" accept=".mp4,.webm,video/mp4,video/webm" disabled={!!job}
        onChange={event => {
          const selected = event.target.files?.[0]
          setSaved(null)
          setError("")
          if (!selected || !uploadVideoMime(selected) || !selected.size) {
            if (selected) setError("Zgjidh një video MP4 ose WebM që nuk është bosh.")
            setFile(null)
            onChoose("")
            event.target.value = ""
            return
          }
          setFile(selected)
          onChoose(selected.name.replace(/\.(mp4|webm)$/i, "").trim().slice(0, 200))
        }} />
    </div>
    {job && <div role="status" className="space-y-2 text-sm">
      <p>{percent === 100 && busy ? "Serveri po verifikon videon." : `Ngarkuar ${percent}%`}</p>
      <progress className="w-full" aria-label="Progresi i ngarkimit të videos" max={100} value={percent} />
      <p className="text-muted-foreground">Mbaje këtë faqe hapur deri në përfundim.</p>
    </div>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {!job && <Button type="button" disabled={!file || !canUpload || !user} onClick={start}><Upload aria-hidden="true" />Fillo ngarkimin</Button>}
    {job && !busy && <div className="flex flex-wrap gap-2">
      <Button type="button" onClick={() => void run(job)}>Riprovo ngarkimin</Button>
      <Button type="button" variant="outline" onClick={() => void discard()}>Braktis ngarkimin</Button>
    </div>}
    {saved && <p role="status" className="text-sm font-medium">
      Videoja u ruajt. <Link className="underline" href={`/meeting-recordings/${saved.id}${savedQuery.size ? `?${savedQuery}` : ""}`}>Hap regjistrimin</Link>
    </p>}
  </div>
}
