"use client"

import * as React from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate } from "@/lib/meeting-notes"
import { meetingTranslator } from "@/lib/meeting-notes-language"
import { recordingJson } from "@/lib/recording-outbox"
import { recordingKindLabel, recordingTime, type MeetingRecording } from "@/lib/recording-types"
import { confirmRecordingLink, linkExpectation, RecordingSessionFields, useRecordingSession } from "./session-fields"

const pageSize = 50
const recordingClock = new Intl.DateTimeFormat("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" })

export function LinkRecordingDialog({ meetingId, meetingTitle, occurrence, english, onClose, onLinked }: {
  meetingId: string
  meetingTitle: string
  occurrence: { day: string; time: string } | null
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
  const [day, setDay] = React.useState(occurrence?.day ?? "")
  const [linked, setLinked] = React.useState(false)
  const [otherDays, setOtherDays] = React.useState(false)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState("")
  const session = useRecordingSession(meetingId, day)
  const sessionDay = session.day
  const target = occurrence && sessionDay ? new Date(`${sessionDay}T${occurrence.time}`).getTime() : NaN
  const distance = (item: MeetingRecording) => Math.abs(Date.parse(item.recording_started_at) - target)
  const visible = recordings.filter(item => Boolean(item.meeting_id) === linked
    && (isoDate(new Date(item.recording_started_at)) === sessionDay) !== otherDays
    && !(item.meeting_id === meetingId && item.occurrence_date === sessionDay))
  if (!otherDays && Number.isFinite(target)) visible.sort((a, b) => distance(a) - distance(b))
  const suggested = !otherDays && visible.length && distance(visible[0]) <= 15 * 60_000 ? visible[0].id : null
  const selected = visible.find(recording => recording.id === recordingId)
  const byDate = new Map<string, { recording: MeetingRecording; time: string }[]>()
  for (const recording of visible) {
    const started = new Date(recording.recording_started_at)
    const date = isoDate(started)
    const group = byDate.get(date) ?? []
    group.push({ recording, time: recordingClock.format(started) })
    byDate.set(date, group)
  }

  const load = React.useCallback(async (start: number, signal?: AbortSignal) => {
    if (!start) {
      setRecordings([])
      setRecordingId("")
      setOffset(0)
      setHasMore(true)
    }
    setLoading(true)
    setError("")
    try {
      const items: MeetingRecording[] = await recordingJson(await apiFetch(
        `/meeting-recordings?${linked ? "linked_only" : "unlinked_only"}=true&recording_day=${sessionDay}&other_days=${otherDays}&offset=${start}&limit=${pageSize}`, { cache: "no-store", signal },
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
  }, [apiFetch, linked, otherDays, sessionDay])

  React.useEffect(() => {
    if (!sessionDay) return
    const controller = new AbortController()
    void Promise.resolve().then(() => { if (!controller.signal.aborted) void load(0, controller.signal) })
    return () => controller.abort()
  }, [load, sessionDay])

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!selected || !session.ready || !session.detail || saving || loading) return
    if (!confirmRecordingLink(selected, session.detail, sessionDay, english)) return
    setSaving(true)
    setError("")
    try {
      const response = await apiFetch(`/meeting-recordings/${selected.id}?only_if_unlinked=${!linked}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ meeting_id: meetingId, ...linkExpectation(selected), ...session.registration }),
      })
      if (response.status === 409) {
        setRecordingId("")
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
          <DialogDescription>{meetingTitle} · {dmy(sessionDay)} {occurrence?.time}</DialogDescription>
        </DialogHeader>
        <RecordingSessionFields session={session} idPrefix="link-existing-recording" disabled={saving || (loading && !!sessionDay)}
          setDay={value => { setDay(value); setRecordingId("") }} english={english} showNotePage={session.detail?.kind === "EXTERNAL"} />
        {session.ready && <fieldset className="min-w-0 space-y-2" disabled={saving || loading}>
          <legend className="mb-2 text-sm font-medium">{t("Zgjidh regjistrimin")}</legend>
          <div className="space-y-1.5 text-sm">
            <label className="flex items-center gap-2"><input type="checkbox" checked={linked}
              onChange={event => setLinked(event.target.checked)} />{t("Regjistrime të lidhura me takime të tjera")}</label>
            <label className="flex items-center gap-2"><input type="checkbox" checked={otherDays}
              onChange={event => setOtherDays(event.target.checked)} />{t("Shfaq regjistrimet e datave të tjera")}</label>
          </div>
          {!!visible.length && <div className="max-h-[min(18rem,38dvh)] overflow-y-auto overscroll-contain rounded-md border">
            {Array.from(byDate, ([date, group]) => <div key={date} role="group" aria-label={dmy(date)}>
              <div className="sticky top-0 border-b bg-muted px-3 py-1.5 text-xs font-semibold tabular-nums">
                <time dateTime={date}>{dmy(date)}</time>
              </div>
              <div className="space-y-1 p-1.5">
                {group.map(({ recording, time }) => <label key={recording.id}
                  className="flex cursor-pointer items-start gap-2 rounded-md border border-transparent px-2 py-1.5 text-sm hover:bg-muted/50 has-[:checked]:border-primary/50 has-[:checked]:bg-primary/5">
                  <input type="radio" name="meeting-recording" value={recording.id} checked={recordingId === recording.id}
                    onChange={() => setRecordingId(recording.id)}
                    className="mt-0.5 size-3.5 shrink-0 accent-primary" />
                  <time dateTime={recording.recording_started_at} className="shrink-0 font-medium tabular-nums">{time}</time>
                  <span className="min-w-0 flex-1">
                    <span className="block break-words font-medium">{recording.title}
                      {suggested === recording.id && <span className="ml-2 text-xs text-emerald-700">{t("E sugjeruar")}</span>}
                    </span>
                    {linked && <span className="block break-words text-xs">{recording.meeting_title} · {dmy(recording.occurrence_date)}</span>}
                    <span className="block break-words text-xs text-muted-foreground">
                      {recordingKindLabel(recording.mime_type, english, recording.capture_source_type)}
                      {recording.duration_seconds != null && ` · ${recordingTime(recording.duration_seconds)}`}
                      {recording.recorded_by_name && ` · ${recording.recorded_by_name}`}
                    </span>
                  </span>
                </label>)}
              </div>
            </div>)}
          </div>}
          {loading && <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p>}
          {!loading && !error && !visible.length && <p className="text-sm text-muted-foreground">{t("Nuk ka regjistrime për këtë zgjedhje.")}</p>}
          {!loading && hasMore && <Button type="button" variant="outline" size="sm" disabled={saving}
            onClick={() => void load(offset)}>{t(offset ? "Ngarko më shumë" : "Provo përsëri")}</Button>}
        </fieldset>}
        {error && <p role="alert" className="text-sm text-destructive">{t(error)}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" disabled={saving} onClick={onClose}>{t("Anulo")}</Button>
          <Button type="submit" disabled={!selected || !session.ready || saving || loading}>{t(saving ? "Duke ruajtur…" : "Lidh regjistrimin")}</Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}
