"use client"

import * as React from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate } from "@/lib/meeting-notes"
import { meetingTranslator } from "@/lib/meeting-notes-language"
import { recordingJson } from "@/lib/recording-outbox"
import { recordingKindLabel, type MeetingRecording } from "@/lib/recording-types"
import { RecordingSessionFields, useRecordingSession } from "./session-fields"

const pageSize = 50
const recordingClock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })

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
  const byDate = new Map<string, { recording: MeetingRecording; time: string }[]>()
  for (const recording of recordings) {
    const started = new Date(recording.recording_started_at)
    const date = isoDate(started)
    const group = byDate.get(date) ?? []
    group.push({ recording, time: recordingClock.format(started) })
    byDate.set(date, group)
  }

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
        <fieldset className="min-w-0 space-y-2" disabled={saving}>
          <legend className="mb-2 text-sm font-medium">{t("Zgjidh regjistrimin")}</legend>
          {!!recordings.length && <div className="max-h-[min(18rem,38dvh)] overflow-y-auto overscroll-contain rounded-md border">
            {Array.from(byDate, ([date, group]) => <div key={date} role="group" aria-label={dmy(date)}>
              <div className="sticky top-0 border-b bg-muted px-3 py-1.5 text-xs font-semibold tabular-nums">
                <time dateTime={date}>{dmy(date)}</time>
              </div>
              <div className="space-y-1 p-1.5">
                {group.map(({ recording, time }) => <label key={recording.id}
                  className="flex cursor-pointer items-start gap-2 rounded-md border border-transparent px-2 py-1.5 text-sm hover:bg-muted/50 has-[:checked]:border-primary/50 has-[:checked]:bg-primary/5">
                  <input type="radio" name="meeting-recording" value={recording.id} checked={recordingId === recording.id}
                    onChange={() => { setRecordingId(recording.id); setDay("") }}
                    className="mt-0.5 size-3.5 shrink-0 accent-primary" />
                  <time dateTime={recording.recording_started_at} className="shrink-0 font-medium tabular-nums">{time}</time>
                  <span className="min-w-0 flex-1">
                    <span className="block break-words font-medium">{recording.title}</span>
                    <span className="block break-words text-xs text-muted-foreground">
                      {recordingKindLabel(recording.mime_type, english)}
                      {recording.recorded_by_name && ` · ${recording.recorded_by_name}`}
                    </span>
                  </span>
                </label>)}
              </div>
            </div>)}
          </div>}
          {loading && <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p>}
          {!loading && !error && !recordings.length && <p className="text-sm text-muted-foreground">{t("Nuk ka regjistrime pa takim.")}</p>}
          {!loading && hasMore && <Button type="button" variant="outline" size="sm" disabled={saving}
            onClick={() => void load(offset)}>{t(offset ? "Ngarko më shumë" : "Provo përsëri")}</Button>}
        </fieldset>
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
