"use client"

import * as React from "react"
import Link from "next/link"
import { Check, ChevronDown, Link2 } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate, meetingProtocolHref, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { meetingOverviewDateTime, sortMeetingOverviewRows } from "@/lib/meeting-overview-columns"
import { recordingJson } from "@/lib/recording-outbox"
import type { MeetingRecording } from "@/lib/recording-types"
import { RecordingSessionFields, confirmRecordingLink, linkExpectation, useRecordingSession } from "./session-fields"

const meetingTypeLabel = {
  EXTERNAL: "Ekstern",
  INTERNAL: "Intern",
  TRAINING: "Trajnim",
}

function MeetingTypeBadge({ kind }: { kind: keyof typeof meetingTypeLabel }) {
  return <span className={`inline-block w-14 shrink-0 rounded bg-muted px-1 py-0.5 text-center text-xs ${kind === "EXTERNAL" ? "font-bold" : "font-normal"}`}>
    {meetingTypeLabel[kind]}
  </span>
}

/** Takimet: link a recording made without a meeting to the right meeting. */
export function RecordingMeetingLink({ recording, onLinked }: {
  recording: MeetingRecording
  onLinked: (row: MeetingRecording) => void
}) {
  const { apiFetch } = useAuth()
  const [open, setOpen] = React.useState(!recording.meeting_id)
  const [meetings, setMeetings] = React.useState<MeetingOverviewRow[] | null>(null)
  const [meetingId, setMeetingId] = React.useState(recording.meeting_id || "")
  const [day, setDay] = React.useState(recording.occurrence_date || "")
  const [showOtherDates, setShowOtherDates] = React.useState(false)
  const [clientFilter, setClientFilter] = React.useState("")
  const [listError, setListError] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const recordingDate = isoDate(new Date(recording.recording_started_at))
  const session = useRecordingSession(open ? meetingId : "", day, recordingDate)
  React.useEffect(() => {
    if (!open) return
    let active = true
    void apiFetch(`/meeting-notes/overview?recording_date=${recordingDate}`, { cache: "no-store" })
      .then(recordingJson).then((rows: MeetingOverviewRow[]) => {
        if (active) { setMeetings(rows); setListError("") }
      }).catch(() => { if (active) setListError("Lista e takimeve nuk u ngarkua.") })
    return () => { active = false }
  }, [apiFetch, open, recordingDate])

  const labelCounts = new Map<string, number>()
  const options = sortMeetingOverviewRows(meetings ?? [], recordingDate).map(({ row }) => {
    const isCurrent = row.meeting.id === recording.meeting_id
    const date = isCurrent ? recording.occurrence_date : row.recording_day?.date ?? row.last_session
    const dateTime = meetingOverviewDateTime(row, date)
    const status = row.recording_day?.date === date ? row.recording_day?.status : null
    const statusLabel = status === "held" ? "Mbajtur" : status === "canceled" ? "Anuluar" : status === "planned" ? "Planifikuar"
      : row.recording_day?.date && row.recording_day.date === date ? "Pa status" : ""
    const label = `${row.meeting.title} — ${dateTime === "—" ? date ? dmy(date) : "Pa datë" : dateTime} · ${meetingTypeLabel[row.kind]}${statusLabel ? ` · ${statusLabel}` : ""}`
    labelCounts.set(label, (labelCounts.get(label) ?? 0) + 1)
    const client = row.meeting.client_name || "Pa klient"
    const clientKey = row.meeting.client_id || `name:${row.meeting.client_name ?? ""}`
    return { id: row.meeting.id, title: row.meeting.title, kind: row.kind, client, clientKey,
      label, date, dateTime, status, statusLabel, sameDay: row.recording_day?.date === date && !!row.recording_day }
  })
  const clients = [...new Map(options.map(item => [item.clientKey, item.client])).entries()]
    .sort((a, b) => a[1].localeCompare(b[1], "sq"))
  const current = options.find(item => item.id === recording.meeting_id)
  const filtered = options.filter(item => !clientFilter || item.clientKey === clientFilter)
  const sameDay = filtered.filter(item => item.sameDay)
    .sort((a, b) => a.dateTime.localeCompare(b.dateTime) || a.label.localeCompare(b.label, "sq"))
  const otherDays = filtered.filter(item => !item.sameDay && item.id !== recording.meeting_id)
  const otherSelected = otherDays.some(item => item.id === meetingId)
  const meetingTitle = recording.meeting_title || current?.title || "Hap takimin"
  const meetingHref = recording.meeting_id
    ? meetingProtocolHref(recording.meeting_id, recording.meeting_note_page_id, recording.occurrence_date) : "/meetings"
  const currentDateTime = current?.dateTime && current.dateTime !== "—" ? current.dateTime : dmy(recording.occurrence_date)

  function selectMeeting(id: string) {
    setMeetingId(id)
    setDay((id === recording.meeting_id ? recording.occurrence_date : options.find(item => item.id === id && item.sameDay)?.date) || "")
  }

  const link = async () => {
    if (!meetingId) return
    if (!session.detail || !session.ready || !confirmRecordingLink(recording, session.detail, session.day)) return
    setSaving(true)
    try {
      onLinked(await recordingJson(await apiFetch(`/meeting-recordings/${recording.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({
          meeting_id: meetingId, ...linkExpectation(recording), ...session.registration,
        }),
      })))
      toast.success("Regjistrimi u lidh me takimin.")
    } catch (e) { toast.error(e instanceof Error ? e.message : String(e)) }
    finally { setSaving(false) }
  }
  return <section aria-label="Lidhja me takimin" className="max-w-4xl overflow-hidden rounded-lg border text-sm">
    <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
      <div className="flex min-w-0 items-center gap-2">
        <span className={`grid size-7 shrink-0 place-items-center rounded-full ${recording.meeting_id
          ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300" : "bg-muted text-muted-foreground"}`}>
          {recording.meeting_id ? <Check aria-hidden="true" className="size-4" /> : <Link2 aria-hidden="true" className="size-4" />}
        </span>
        <div className="min-w-0">
          {recording.meeting_id ? <>
            <div className="text-xs text-muted-foreground">Lidhja aktuale</div>
            <div className="flex flex-wrap items-baseline gap-x-2">
              <Link href={meetingHref} className="font-semibold underline underline-offset-2">{meetingTitle}</Link>
              <span className="text-xs tabular-nums text-muted-foreground">{currentDateTime}</span>
              {current && <span className="text-xs text-muted-foreground">{current.client}</span>}
            </div>
          </> : <p className="font-medium">Pa takim të lidhur</p>}
        </div>
      </div>
      <Button type="button" size="sm" variant="outline" aria-expanded={open} aria-controls="link-meeting-panel"
        disabled={saving} onClick={() => setOpen(!open)}>
        {open ? "Mbyll" : recording.meeting_id ? "Ndrysho lidhjen" : "Lidh me një takim"}
        <ChevronDown aria-hidden="true" className={open ? "size-4 rotate-180" : "size-4"} />
      </Button>
    </div>
    <div id="link-meeting-panel" hidden={!open} className="border-t bg-muted/20 px-3 py-2.5">
      {open && <div className="grid gap-3 lg:grid-cols-[minmax(0,1fr)_minmax(0,21rem)]">
        <div className="min-w-0 space-y-1.5">
          {listError && <p role="alert" className="text-destructive">{listError}</p>}
          {!meetings && !listError && <p role="status" className="text-muted-foreground">Duke ngarkuar takimet…</p>}
          {!!clients.length && <label className="mb-2 flex items-center gap-2 text-xs font-medium">
            Klienti
            <select className="h-8 min-w-0 flex-1 rounded-md border bg-background px-2" value={clientFilter} disabled={saving}
              onChange={event => {
                const value = event.target.value
                setClientFilter(value)
                if (value && options.find(item => item.id === meetingId)?.clientKey !== value) selectMeeting("")
                if (value) setShowOtherDates(!options.some(item => item.clientKey === value && item.sameDay))
              }}>
              <option value="">Të gjithë klientët</option>
              {clients.map(([key, label]) => <option key={key} value={key}>{label}</option>)}
            </select>
          </label>}
          {meetings && <fieldset className="min-w-0 space-y-1" disabled={saving}>
            <legend className="mb-1.5 text-xs font-semibold">Takimet më {dmy(recordingDate)}</legend>
            {!sameDay.length && <p className="text-muted-foreground">Nuk ka takime për këtë datë.</p>}
            {sameDay.map(item => <label key={item.id}
              className={`flex min-h-8 items-center gap-2 rounded-md border px-2 py-1 has-[:checked]:border-primary/50 has-[:checked]:bg-primary/5
                ${item.status === "canceled" && item.id !== recording.meeting_id ? "text-muted-foreground" : "cursor-pointer bg-background"}`}>
              <input type="radio" name="recording-meeting" checked={meetingId === item.id}
                disabled={item.status === "canceled" && item.id !== recording.meeting_id}
                onChange={() => selectMeeting(item.id)} className="size-3.5 shrink-0 accent-primary" />
              <span className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-2">
                <span className="min-w-0 break-words text-xs font-medium">{item.title}</span>
                <span className="whitespace-nowrap text-xs tabular-nums text-muted-foreground">
                  {item.dateTime.split(" · ")[1] || "—"}
                  {!clientFilter && ` · ${item.client}`}{labelCounts.get(item.label) === 1 ? "" : ` · ${item.id.slice(0, 8)}`}
                </span>
              </span>
              <span className="grid shrink-0 grid-cols-[3.5rem_4.25rem] gap-1 text-center text-xs">
                <MeetingTypeBadge kind={item.kind} />
                <span className={`rounded px-1 py-0.5 font-medium ${item.status === "held"
                  ? "bg-emerald-100 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-300" : "bg-muted text-muted-foreground"}`}>
                  {item.statusLabel}
                </span>
              </span>
            </label>)}
          </fieldset>}
          {recording.meeting_id && !sameDay.some(item => item.id === recording.meeting_id) && meetingId !== recording.meeting_id &&
            <Button type="button" size="sm" variant="outline" disabled={saving} onClick={() => selectMeeting(recording.meeting_id!)}>
              Përdor lidhjen aktuale
            </Button>}
          {!!otherDays.length && <details open={showOtherDates}
            onToggle={event => setShowOtherDates(event.currentTarget.open)} className="rounded-md border bg-background px-2 py-1.5">
            <summary className="cursor-pointer text-xs font-medium">Takime në data të tjera</summary>
            <Select value={otherSelected ? meetingId : ""} disabled={saving} onValueChange={selectMeeting}>
              <SelectTrigger aria-label="Takime në data të tjera" size="sm"
                className="mt-1.5 w-full bg-background px-2 text-xs *:data-[slot=select-value]:min-w-0">
                <SelectValue placeholder="Zgjidh takimin…" />
              </SelectTrigger>
              <SelectContent position="popper" align="start" className="max-h-72 w-(--radix-select-trigger-width)">
                {otherDays.map(item => <SelectItem key={item.id} value={item.id} textValue={item.label}
                  className="text-xs [&>span:last-child]:min-w-0 [&>span:last-child]:w-full">
                  <span className="flex min-w-0 flex-1 items-center justify-between gap-2">
                    <span className="min-w-0 truncate" title={item.title}>
                      {item.title}{labelCounts.get(item.label) === 1 ? "" : ` · ${item.id.slice(0, 8)}`}
                    </span>
                    <span className="shrink-0 whitespace-nowrap text-muted-foreground">{item.dateTime === "—" ? item.date ? dmy(item.date) : "Pa datë" : item.dateTime}</span>
                    <MeetingTypeBadge kind={item.kind} />
                  </span>
                </SelectItem>)}
              </SelectContent>
            </Select>
          </details>}
        </div>
        <div className="grid content-start gap-2 border-t pt-2 sm:grid-cols-2 [&>p]:col-span-full lg:border-l lg:border-t-0 lg:pl-3 lg:pt-0">
          {meetingId && <RecordingSessionFields session={session} idPrefix="link-recording" disabled={saving} setDay={setDay}
            allowOtherDate showNotePage={session.detail?.kind === "EXTERNAL"} />}
          <Button type="button" size="sm" className="col-span-full justify-self-end"
            disabled={!meetingId || !session.ready || saving} onClick={() => void link()}>
            {saving ? "Duke ruajtur…" : "Ruaj lidhjen"}
          </Button>
        </div>
      </div>}
    </div>
  </section>
}
