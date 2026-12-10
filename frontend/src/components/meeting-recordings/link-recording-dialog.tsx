"use client"

import * as React from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Label } from "@/components/ui/label"
import { useAuth } from "@/lib/auth"
import { isoDate } from "@/lib/meeting-notes"
import { meetingTranslator } from "@/lib/meeting-notes-language"
import { recordingJson } from "@/lib/recording-outbox"
import { recordingKindLabel, type MeetingRecording } from "@/lib/recording-types"
import { RecordingSessionFields, useRecordingSession } from "./session-fields"

const pageSize = 50

export function LinkRecordingDialog({ meetingId, meetingTitle, english, onClose, onLinked }: {
  meetingId: string
  meetingTitle: string
  english: boolean
  onClose: () => void
  onLinked: (recording: MeetingRecording) => void
}) {
  const { apiFetch } = useAuth()
  const t = meetingTranslator(english)
  const [recordings, setRecordings] = React.useState<MeetingRecording[]>([])
  const [offset, setOffset] = React.useState(0)
  const [hasMore, setHasMore] = React.useState(true)
  const [loading, setLoading] = React.useState(true)
  const [recordingId, setRecordingId] = React.useState("")
  const [day, setDay] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState("")
  const selected = recordings.find(recording => recording.id === recordingId)
  const session = useRecordingSession(meetingId, day, selected ? isoDate(new Date(selected.recording_started_at)) : "")

  const load = React.useCallback(async (start: number, signal?: AbortSignal) => {
    setLoading(true)
    setError("")
    try {
      const items: MeetingRecording[] = await recordingJson(await apiFetch(
        `/meeting-recordings?unlinked_only=true&offset=${start}&limit=${pageSize}`, { cache: "no-store", signal },
      ))
      if (signal?.aborted) return
      setRecordings(current => start ? [...current, ...items.filter(item => !current.some(row => row.id === item.id))] : items)
      setOffset(start + items.length)
      setHasMore(items.length === pageSize)
    } catch (error) {
      if (!signal?.aborted) setError(error instanceof Error ? error.message : String(error))
    } finally {
      if (!signal?.aborted) setLoading(false)
    }
  }, [apiFetch])

  React.useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => { if (!controller.signal.aborted) void load(0, controller.signal) })
    return () => controller.abort()
  }, [load])

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || !session.ready || saving) return
    setSaving(true)
    setError("")
    try {
      const response = await apiFetch(`/meeting-recordings/${selected.id}?only_if_unlinked=true`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ meeting_id: meetingId, ...session.registration }),
      })
      if (response.status === 409) {
        setRecordingId("")
        setDay("")
        await load(0)
      }
      onLinked(await recordingJson(response))
    } catch (error) {
      setError(error instanceof Error ? error.message : String(error))
    } finally {
      setSaving(false)
    }
  }

  return <Dialog open onOpenChange={open => { if (!open && !saving) onClose() }}>
    <DialogContent>
      <form className="min-w-0 space-y-4" onSubmit={event => void submit(event)}>
        <DialogHeader>
          <DialogTitle>{t("Lidh regjistrim")}</DialogTitle>
          <DialogDescription>{meetingTitle}</DialogDescription>
        </DialogHeader>
        <div className="space-y-2">
          <Label htmlFor="meeting-recording-picker">{t("Regjistrimi")}</Label>
          <select id="meeting-recording-picker" value={recordingId} disabled={saving || !recordings.length}
            onChange={event => { setRecordingId(event.target.value); setDay("") }}
            className="h-9 w-full rounded-md border bg-background px-3 text-sm">
            <option value="">{t("Zgjidh regjistrimin")}</option>
            {recordings.map(recording => <option key={recording.id} value={recording.id}>
              {recording.title} · {new Date(recording.recording_started_at).toLocaleString(english ? "en-GB" : "sq-AL")}
              {" · "}{recordingKindLabel(recording.mime_type, english)}
              {recording.recorded_by_name && ` · ${recording.recorded_by_name}`}
            </option>)}
          </select>
          {loading && <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p>}
          {!loading && !error && !recordings.length && <p className="text-sm text-muted-foreground">{t("Nuk ka regjistrime pa takim.")}</p>}
          {!loading && hasMore && <Button type="button" variant="outline" size="sm" disabled={saving}
            onClick={() => void load(offset)}>{t(offset ? "Ngarko më shumë" : "Provo përsëri")}</Button>}
        </div>
        <RecordingSessionFields session={session} idPrefix="link-existing-recording" disabled={saving}
          setDay={setDay} english={english} allowOtherDate />
        {error && <p role="alert" className="text-sm text-destructive">{t(error)}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" disabled={saving} onClick={onClose}>{t("Anulo")}</Button>
          <Button type="submit" disabled={!selected || !session.ready || saving}>{t(saving ? "Duke ruajtur…" : "Lidh regjistrimin")}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}
