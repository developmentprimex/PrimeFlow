"use client"

import * as React from "react"
import { ChevronDown, Check } from "lucide-react"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { meetingOverviewDateTime, sortMeetingOverviewRows } from "@/lib/meeting-overview-columns"
import { recordingJson } from "@/lib/recording-outbox"
import type { MeetingRecording } from "@/lib/recording-types"
import { Button } from "@/components/ui/button"
import { Command, CommandEmpty, CommandGroup, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { confirmRecordingLink, linkExpectation, useRecordingSession } from "./session-fields"

const fieldStyle = "h-8 w-full rounded-md border bg-background px-2 text-xs disabled:opacity-60"
const typeLabel = { EXTERNAL: "Ekstern", INTERNAL: "Intern", TRAINING: "Trajnim" }

function recordingMeetingClientKey(id?: string | null, name?: string | null) {
  return id || (name ? `name:${name}` : "unassigned")
}

export function HistoryLinkCells({ recording, onLinked, onCancel }: {
  recording: MeetingRecording
  onLinked: (recording: MeetingRecording) => void
  onCancel: () => void
}) {
  const { apiFetch } = useAuth()
  const [catalog, setCatalog] = React.useState<MeetingOverviewRow[] | null>(null)
  const [filter, setFilter] = React.useState<string | null>(null)
  const [draftMeetingId, setDraftMeetingId] = React.useState<string | null>(null)
  const [day, setDay] = React.useState<string | null>(null)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState("")
  const [pickerOpen, setPickerOpen] = React.useState(false)
  const [search, setSearch] = React.useState("")
  const savedMeetingId = recording.meeting_id || ""
  const savedDay = recording.occurrence_date || ""
  const savedPage = recording.meeting_note_page_id || ""
  const savedClient = recordingMeetingClientKey(recording.meeting_client_id, recording.meeting_client_name)
  const selectedClient = filter ?? (savedMeetingId ? savedClient : "")
  const meetingId = draftMeetingId ?? savedMeetingId
  const recordingDay = isoDate(new Date(recording.recording_started_at))
  React.useEffect(() => {
    const controller = new AbortController()
    void apiFetch(`/meeting-notes/overview?recording_date=${recordingDay}`, { cache: "no-store", signal: controller.signal })
      .then(recordingJson).then((items: MeetingOverviewRow[]) => {
        if (!controller.signal.aborted) setCatalog(items)
      }).catch(() => { if (!controller.signal.aborted) setError("Takimet e datës së regjistrimit nuk u ngarkuan.") })
    return () => controller.abort()
  }, [apiFetch, recordingDay])

  const clients = [...new Map((catalog ?? []).map(({ meeting }) => [
    recordingMeetingClientKey(meeting.client_id, meeting.client_name), meeting.client_name || "Pa klient",
  ] as const)).entries()].sort((left, right) => left[1].localeCompare(right[1], "sq"))
  const session = useRecordingSession(meetingId, day ?? (meetingId === savedMeetingId ? savedDay : ""), recordingDay)
  const searchTerms = search.trim().toLocaleLowerCase("sq").split(/\s+/).filter(Boolean)
  const options = sortMeetingOverviewRows((catalog ?? []).filter(({ meeting }) => !selectedClient
    || recordingMeetingClientKey(meeting.client_id, meeting.client_name) === selectedClient), recordingDay)
    .map(({ row }) => {
      const dateTime = meetingOverviewDateTime(row, row.recording_day?.date)
      const kind = typeLabel[row.kind]
      const searchable = `${row.meeting.title} ${row.meeting.client_name ?? ""} ${dateTime} ${kind} ${row.recording_day?.date ?? ""}`.toLocaleLowerCase("sq")
      return { row, dateTime, kind, searchable }
    }).filter(option => searchTerms.every(term => option.searchable.includes(term)))
  const sameDay = options.filter(({ row }) => row.recording_day?.date === recordingDay)
    .sort((a, b) => a.dateTime.localeCompare(b.dateTime) || a.row.meeting.title.localeCompare(b.row.meeting.title, "sq"))
  const otherDays = options.filter(({ row }) => row.recording_day?.date !== recordingDay)
  const selected = catalog?.find(row => row.meeting.id === meetingId)
  const sessionDate = session.day || (meetingId === savedMeetingId ? savedDay : "")
  const page = session.detail ? session.page : meetingId === savedMeetingId ? savedPage : ""
  const editablePage = Boolean(meetingId) && (session.detail?.kind ?? selected?.kind ?? "EXTERNAL") === "EXTERNAL"
  const changed = meetingId !== savedMeetingId || sessionDate !== savedDay || page !== savedPage

  function renderMeeting({ row, dateTime, kind }: typeof options[number]) {
    const id = row.meeting.id
    const isSelected = id === meetingId
    const canceled = row.recording_day?.status === "canceled"
    return <CommandItem key={id} value={id} disabled={canceled && id !== savedMeetingId}
      className="flex min-h-10 items-center gap-2 py-1.5"
      onSelect={() => {
        setDraftMeetingId(id)
        setDay(id === savedMeetingId ? null : row.recording_day?.date ?? null)
        setError("")
        setPickerOpen(false)
      }}>
      <Check aria-hidden="true" className={`size-3.5 shrink-0 ${isSelected ? "opacity-100" : "opacity-0"}`} />
      <span className="min-w-0 flex-1">
        <span className="block break-words text-sm font-medium">{row.meeting.title}</span>
        <span className="block text-xs text-muted-foreground">
          {dateTime}{row.meeting.client_name && ` · ${row.meeting.client_name}`}{canceled && " · Anuluar"}
        </span>
      </span>
      <span className={`shrink-0 rounded bg-muted px-1.5 py-0.5 text-xs ${row.kind === "EXTERNAL" ? "font-bold" : "font-normal"}`}>{kind}</span>
    </CommandItem>
  }

  async function save() {
    if (saving || !meetingId || !session.ready || !changed) return
    if (!session.detail || !session.ready || !confirmRecordingLink(recording, session.detail, session.day)) return
    setSaving(true)
    setError("")
    try {
      const updated = await recordingJson(await apiFetch(`/meeting-recordings/${recording.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ meeting_id: meetingId, ...linkExpectation(recording), ...session.registration }),
      })) as MeetingRecording
      onLinked(updated)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      setSaving(false)
    }
  }

  const clientField =
      <select aria-label={`Klienti · ${recording.title}`} className={fieldStyle} value={selectedClient} disabled={saving || !catalog}
        onChange={event => {
          const key = event.target.value
          setFilter(key)
          const currentClient = selected
            ? recordingMeetingClientKey(selected.meeting.client_id, selected.meeting.client_name)
            : meetingId === savedMeetingId ? savedClient : ""
          if (key && key !== currentClient) { setDraftMeetingId(""); setDay(null) }
        }}>
        <option value="">Të gjithë klientët</option>
        {selectedClient && !clients.some(([key]) => key === selectedClient) &&
          <option value={selectedClient}>{recording.meeting_client_name || "Pa klient"}</option>}
        {clients.map(([key, name]) => <option key={key} value={key}>{name}</option>)}
      </select>

  return <>
    <td className="w-64 min-w-48 max-w-72">
      <Dialog open={pickerOpen} onOpenChange={open => { setPickerOpen(open); if (open) setSearch("") }}>
        <DialogTrigger asChild>
          <Button type="button" variant="outline" size="sm" className="w-full justify-between px-2 text-xs"
            aria-label={`Zgjidh takimin · ${recording.title}`} disabled={saving || !catalog}>
            <span className="min-w-0 truncate">
              {meetingId ? selected?.meeting.title || recording.meeting_title || "Takimi i lidhur"
                : catalog ? "Zgjidh takimin…" : error ? "Takimet nuk u ngarkuan" : "Duke ngarkuar…"}
            </span>
            <ChevronDown aria-hidden="true" className="size-3.5" />
          </Button>
        </DialogTrigger>
        <DialogContent className="gap-2 overflow-hidden p-3 sm:max-w-lg">
          <DialogHeader className="pr-8">
            <DialogTitle>Zgjidh takimin</DialogTitle>
            <DialogDescription className="sr-only">Kërko seancën me të cilën do të lidhësh regjistrimin.</DialogDescription>
          </DialogHeader>
          <Command shouldFilter={false}>
            <CommandInput aria-label="Kërko takimin" placeholder="Kërko titullin, datën, orën ose klientin…" value={search} onValueChange={setSearch} />
            <CommandList className="max-h-[min(19rem,55dvh)]">
              <CommandEmpty>Nuk u gjet asnjë takim.</CommandEmpty>
              {!!sameDay.length && <CommandGroup heading={`Takimet më ${dmy(recordingDay)}`}>{sameDay.map(renderMeeting)}</CommandGroup>}
              {!!otherDays.length && <CommandGroup heading="Datat e tjera">{otherDays.map(renderMeeting)}</CommandGroup>}
            </CommandList>
          </Command>
        </DialogContent>
      </Dialog>
      {meetingId && <input type="date" aria-label={`Data e seancës · ${recording.title}`} max={session.detail?.today} value={sessionDate}
        className={`mt-1 ${fieldStyle}`} disabled={saving}
        onChange={event => setDay(event.target.value)} />}
    </td>
    <td className="min-w-44">
      {clientField}
      <select aria-label={`Faqja e shënimeve · ${recording.title}`} className={`mt-1 ${fieldStyle}`} value={page}
        disabled={saving || !editablePage || !session.detail} onChange={event => session.setPage(event.target.value)}>
        <option value="">Pa faqe shënimesh</option>
        {!session.detail && page && <option value={page}>{recording.meeting_note_page_title || "Faqja e lidhur"}</option>}
        {session.detail?.note_pages?.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
      </select>
      <div className="mt-1 flex gap-1">
        <Button size="sm" disabled={saving || !changed || !meetingId || !session.ready || !sessionDate}
          onClick={() => void save()}>{saving ? "Duke ruajtur…" : "Ruaj"}</Button>
        <Button size="sm" variant="ghost" disabled={saving} onClick={onCancel}>Anulo</Button>
      </div>
      {session.future && <p role="alert" className="text-destructive">Zgjidh një seancë deri më sot.</p>}
      {session.tooEarly && <p role="alert" className="text-destructive">Seanca mund të lidhet 15 minuta para fillimit.</p>}
      {session.canceled && <p role="alert" className="text-destructive">Seanca është anuluar.</p>}
      {(error || session.error) && <p role="alert" className="mt-1 text-xs text-destructive">{error || "Seanca nuk u ngarkua."}</p>}
    </td>
  </>
}
