"use client"

import { useEffect, useState } from "react"
import Link from "next/link"
import { Minus, Plus } from "lucide-react"
import { toast } from "sonner"

import { DiscordAttachmentFiles, type DiscordAttachmentFile } from "@/components/discord-reply-files"
import { ReportPxNoteActions, useResolvedReportNotes } from "@/components/report-px-note-actions"
import { EmailNoteDisclosure, emailNoteTitleKind, emailSubjectKind, splitManualEmailNote } from "@/components/note-email-preview"
import { MorningReorganization, REORGANIZATION_SECTION } from "@/components/morning-reorganization"
import type { ReorganizationReason } from "@/components/report-reorganization-reasons"
import { useConfirm } from "@/components/providers/confirm-dialog-provider"
import { TaskMarkerComment } from "@/components/task-marker-comment"
import { TaskMarkerDisplay } from "@/components/task-marker-display"
import { MeetingBlockBadge } from "@/components/meeting-block-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { PxNoteActionButton } from "@/components/px-note-action-button"
import { useAuth } from "@/lib/auth"
import { formatTimeLabel } from "@/lib/calendar-meeting-time"
import { formatDateDMY } from "@/lib/dates"
import { notifyMeetingStatusChanged, subscribeToMeetingRefresh } from "@/lib/meeting-status-sync"
import { personInitials } from "@/lib/person-initials"
import type { GaNote, NoteEmailPreview } from "@/lib/types"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import {
  internalMeetingLegendTone,
  internalMeetingRelation,
  isCalendarLinkedInternalMeeting,
  isManualInternalMeeting,
  meetingLegendTone,
  type InternalMeetingToneInput,
} from "@/lib/meeting-tone"

type M1Meeting = InternalMeetingToneInput & {
  id: string
  date: string
  type: "external" | "internal"
  time?: string
  calendarImported?: boolean
  calendarCategories?: string[]
  occurrenceStatus?: string
}

type MeetingStatus = "" | "held" | "canceled"
type NoteAction = "close" | "discuss"
type NoteUpdate = { id: string; action: NoteAction }

type FragmentoActivity = {
  date: string
  morning_date?: string | null
  window_start?: string | null
  orders: FragmentoOrderStatus[] | { status: FragmentoOrderStatus; created_at: string }[]
  claims: FragmentoIssueCategory[][] | { categories: FragmentoIssueCategory[]; created_at: string }[]
}

type FragmentoOrderStatus = keyof typeof orderStatusLabels
type FragmentoIssueCategory = keyof typeof issueLabels

type DevelopmentMeetingReport = {
  date: string
  meeting_version?: string
  fragmento?: FragmentoActivity | null
  cutoff?: string
  item_sections: Record<string, string>
  item_titles?: Record<string, string>
  hidden_item_ids?: string[]
  sections: {
    key: string
    title: string
    message: string | null
    rows: {
      id: string
      title: string
      detail: string
      from_claude?: boolean
      claude_read?: boolean
      email_heading?: string
      email_body?: string
      email_review?: { is_discussed: boolean; is_closed: boolean }
      attachments?: DiscordAttachmentFile[]
      heading?: boolean
      href?: string
      meeting_url?: string
      labels?: string[]
      task_status_labels?: string[]
      task_assignees?: string[]
      meeting?: M1Meeting
      color?: string
      border?: string
      canceled?: boolean
      marker?: string | null
      marker_by_ga?: boolean
      marker_comment?: string | null
    }[]
    discord_notes?: {
      rows: { id: string; title: string; detail: string; labels?: string[]; href?: string; attachments?: DiscordAttachmentFile[] }[]
      message: string | null
      interval?: string
    }
  }[]
}

const orderStatusLabels = { NEW: "E re", EMAILED: "Dërguar", CONFIRMED: "Konfirmuar", CANCELLED: "Anuluar" }
const issueLabels = { electrical: "Pajisje elektrike", cabinets: "Dollapë", other: "Tjetër" }
const fragmentoDateTime = new Intl.DateTimeFormat("de-DE", {
  timeZone: "Europe/Berlin",
  day: "2-digit",
  month: "2-digit",
  year: "numeric",
  hour: "2-digit",
  minute: "2-digit",
  hourCycle: "h23",
})

export function DevelopmentFragmentoRows({ activity }: { activity: FragmentoActivity }) {
  const period = activity.window_start && activity.morning_date
    ? `${formatDateDMY(activity.window_start)} 08:00 – ${formatDateDMY(activity.morning_date)} 08:00`
    : formatDateDMY(activity.date)
  const groups = [
    {
      title: "FRG · Porositë",
      column: "Statusi i porosisë",
      rows: activity.orders.map(order => typeof order === "string"
        ? { label: orderStatusLabels[order], createdAt: null }
        : { label: orderStatusLabels[order.status], createdAt: order.created_at }),
    },
    {
      title: "ASC · Reklamimet",
      column: "Kategoria e problemit",
      rows: activity.claims.map(claim => {
        const categories = Array.isArray(claim) ? claim : claim.categories
        return {
          label: categories.map(category => issueLabels[category]).join(", ") || "—",
          createdAt: Array.isArray(claim) ? null : claim.created_at,
        }
      }),
    },
  ]

  return (
    <div className="mt-2 space-y-3">
      {groups.filter(group => group.rows.length > 0).map(group => (
        <div key={group.title} className="overflow-x-auto rounded-md border border-slate-200">
          <table className="w-full text-left text-xs">
            <caption className="px-2 py-2 text-left font-medium">{group.title} · {period}</caption>
            <thead className="bg-slate-50 text-muted-foreground">
              <tr>
                <th scope="col" className="w-14 px-2 py-1.5 font-medium">Nr.</th>
                <th scope="col" className="px-2 py-1.5 font-medium">{group.column}</th>
                <th scope="col" className="px-2 py-1.5 font-medium">Data dhe ora e krijimit</th>
              </tr>
            </thead>
            <tbody>
              {group.rows.map((row, index) => (
                <tr key={index} className="border-t border-slate-200">
                  <td className="px-2 py-2">{index + 1}</td>
                  <td className="px-2 py-2">{row.label}</td>
                  <td className="whitespace-nowrap px-2 py-2">
                    {row.createdAt ? <time dateTime={row.createdAt}>{fragmentoDateTime.format(new Date(row.createdAt))}</time> : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ))}
    </div>
  )
}

export function useDevelopmentMeetingReport(slot: "M1" | "M2" | "M3", enabled: boolean) {
  const { apiFetch } = useAuth()
  const confirm = useConfirm()
  const [report, setReport] = useState<DevelopmentMeetingReport | null>(null)
  const resolvedNotes = useResolvedReportNotes()
  const [refresh, setRefresh] = useState(0)
  const [loading, setLoading] = useState(false)
  const [failed, setFailed] = useState(false)
  const [savingNote, setSavingNote] = useState<NoteUpdate | null>(null)
  const [reactingId, setReactingId] = useState<string | null>(null)

  async function discussDiscordPost(id: string) {
    if (reactingId) return
    setReactingId(id)
    try {
      const response = await apiFetch(`/departments/development/discord-notes/${id}/discussed`, { method: "PUT" })
      if (response.status !== 204) {
        const error = await response.json().catch(() => null)
        throw new Error(typeof error?.detail === "string" ? error.detail : "Discord nuk e konfirmoi reagimin.")
      }
      setReport(previous => previous && ({
        ...previous,
        sections: previous.sections.map(section => {
          const notes = section.discord_notes
          if (!notes) return section
          const rows = notes.rows.filter(row => row.id !== id)
          return { ...section, discord_notes: {
            ...notes, rows, message: notes.message || (rows.length ? null : "Nuk ka pika të hapura."),
          } }
        }),
      }))
      toast.success("Pika u shënua si e diskutuar.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Reagimi nuk u konfirmua. Provo sërish.")
    } finally {
      setReactingId(null)
    }
  }
  const [savingMeeting, setSavingMeeting] = useState<{ id: string; date: string } | null>(null)

  useEffect(() => {
    if (!enabled) return
    const controller = new AbortController()
    let running = false
    let pending = false
    let version = ""
    async function load() {
      if (running) {
        pending = true
        return
      }
      running = true
      if (!version) {
        setLoading(true)
        setFailed(false)
      }
      try {
        const response = await apiFetch(`/departments/development/${slot.toLowerCase()}?meeting_version=${encodeURIComponent(version)}`, {
          signal: controller.signal, cache: "no-store",
        })
        if (response.status === 204) return
        if (!response.ok) throw new Error(`${slot} report request failed`)
        const data: DevelopmentMeetingReport = await response.json()
        if (!controller.signal.aborted) {
          version = data.meeting_version ?? ""
          setReport(data)
          setFailed(false)
        }
      } catch {
        if (!controller.signal.aborted && !version) setFailed(true)
      } finally {
        running = false
        if (!controller.signal.aborted) {
          if (pending && document.visibilityState === "visible") {
            pending = false
            void load()
          } else {
            pending = false
            setLoading(false)
          }
        }
      }
    }
    const unsubscribe = subscribeToMeetingRefresh(load)
    void load()
    return () => {
      unsubscribe()
      controller.abort()
    }
  }, [apiFetch, enabled, refresh, slot])

  async function updateNote(id: string, action: NoteAction, isEmail = false) {
    if (savingNote) return
    setSavingNote({ id, action })
    try {
      const endpoint = isEmail ? "/departments/development/m2/email-review"
        : `/ga-notes/${id}${action === "close" ? "?only_if_unconverted=true" : ""}`
      const response = await apiFetch(endpoint, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isEmail ? { message_id: id, action }
          : action === "close" ? { status: "CLOSED" } : { is_discussed: true }),
      })
      if (!isEmail && action === "close" && response.status === 409) {
        toast.info("Ky shënim e ka tashmë një detyrë.")
      } else if (!response.ok) throw new Error("PX Note update failed")
      if (!isEmail && action === "close") resolvedNotes.resolve(id)
      setRefresh((previous) => previous + 1)
    } catch {
      const subject = isEmail ? "Emaili" : "Shënimi"
      toast.error(action === "close" ? `${subject} nuk u mbyll.` : `${subject} nuk u shënua si i diskutuar.`)
    } finally {
      setSavingNote(null)
    }
  }

  async function updateMeetingStatus(meeting: M1Meeting, title: string, status: MeetingStatus) {
    if (savingMeeting) return
    setSavingMeeting({ id: meeting.id, date: meeting.date })
    try {
      const canceled = status === "canceled"
      if (canceled) {
        const effects = meeting.type === "external"
          ? "Takimet interne të lidhura dhe detyrat e gjeneruara për këto takime fshihen, nëse ekzistojnë."
          : "Detyrat e gjeneruara nga ky takim fshihen, nëse ekzistojnë."
        const confirmed = await confirm({
          title: "Ta anulosh takimin?",
          description: `${title} · ${formatDateDMY(meeting.date)}\n\n${effects}`,
          confirmLabel: "Anulo takimin",
          cancelLabel: "Kthehu",
          variant: "destructive",
        })
        if (!confirmed) return
      }

      const response = await apiFetch(`/meetings/${meeting.id}/occurrence-status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ occurrence_date: meeting.date, status }),
      })
      if (!response.ok) throw new Error("Meeting status update failed")
      notifyMeetingStatusChanged()
      setReport((previous) => previous && {
        ...previous,
        sections: previous.sections.map((section) => ({
          ...section,
          rows: section.rows
            .filter((row) => !canceled || meeting.type !== "external" || (
              row.meeting?.preExternalMeetingId !== meeting.id && row.meeting?.pairedExternalMeetingId !== meeting.id
            ))
            .map((row) => row.meeting?.id === meeting.id && row.meeting.date === meeting.date
              ? { ...row, canceled, meeting: { ...row.meeting, occurrenceStatus: status } }
              : row),
        })),
      })
      setRefresh((previous) => previous + 1)
    } catch {
      toast.error("Statusi i takimit nuk u ruajt. Rifresko raportin dhe provo përsëri.")
    } finally {
      setSavingMeeting(null)
    }
  }

  return {
    report: report && { ...report, sections: report.sections.map(section => section.key === "notes"
      ? { ...section, rows: section.rows.filter(row => !resolvedNotes.ids.has(row.id)) } : section) },
    loading, failed, savingNote, updateNote, savingMeeting, updateMeetingStatus, refresh,
    resolveNote: resolvedNotes.resolve,
    discussDiscordPost, reactingId,
    reload: () => setRefresh((previous) => previous + 1),
  }
}

type DevelopmentReorganization = { date: string; body: string; can_edit: boolean; reorganization_reasons: ReorganizationReason[] }

export function DevelopmentMeetingReorganization({ slot, refresh, reload }: {
  slot: "M1" | "M2"
  refresh: number
  reload: () => void
}) {
  const { apiFetch } = useAuth()
  const path = `/departments/development/${slot.toLowerCase()}/reorganization`
  const [report, setReport] = useState<DevelopmentReorganization | null>(null)
  const [draft, setDraft] = useState<{ date: string; body: string } | null>(null)
  const [loading, setLoading] = useState(true)
  const [failed, setFailed] = useState(false)
  const [saving, setSaving] = useState(false)
  const body = draft && draft.date === report?.date ? draft.body : report?.body ?? ""

  useEffect(() => {
    if (saving) return
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setFailed(false)
      try {
        const response = await apiFetch(path, { cache: "no-store", signal: controller.signal })
        if (!response.ok) throw new Error("Reorganization request failed")
        const data: DevelopmentReorganization = await response.json()
        if (!controller.signal.aborted) setReport(data)
      } catch {
        if (!controller.signal.aborted) setFailed(true)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, path, refresh, saving])

  async function save() {
    if (!report?.can_edit || loading || failed || saving) return
    setSaving(true)
    try {
      const response = await apiFetch(path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ report_date: report.date, body }),
      })
      if (response.status === 409) throw new Error("Data e raportit ndryshoi. Rifresko dhe provo përsëri.")
      if (!response.ok) throw new Error("Përgjigjja e riorganizimit nuk u ruajt.")
      const saved: { body: string } = await response.json()
      setReport({ ...report, body: saved.body })
      setDraft(null)
      toast.success("Përgjigjja e riorganizimit u ruajt.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Përgjigjja e riorganizimit nuk u ruajt.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <section aria-label={REORGANIZATION_SECTION}
      className="rounded-xl border border-slate-200 bg-background p-4">
      <h3 className="text-sm font-semibold">{REORGANIZATION_SECTION}</h3>
      {failed ? (
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <p role="alert" className="text-sm text-destructive">Përgjigjja e riorganizimit nuk u ngarkua.</p>
          <Button type="button" variant="outline" size="sm" onClick={reload}>Rifresko riorganizimin</Button>
        </div>
      ) : !report ? (
        <p className="mt-2 text-sm text-muted-foreground">Po ngarkohet përgjigjja e ruajtur.</p>
      ) : null}
      <MorningReorganization body={body} reasons={report?.reorganization_reasons} showAllFollowUps showAbsenceCause={false}
        readOnly={report?.can_edit !== true} saving={saving} saveDisabled={loading || failed}
        onChange={(next) => { if (report) setDraft({ date: report.date, body: next }) }}
        onSave={() => void save()} />
    </section>
  )
}

function meetingAppearance(meeting: M1Meeting) {
  const isInternal = meeting.type === "internal"
  return {
    tone: isInternal ? internalMeetingLegendTone(meeting) : meetingLegendTone({
      meetingType: "external",
      categories: meeting.calendarCategories,
      recurrenceType: meeting.recurrence_type,
      calendarImported: meeting.calendarImported,
    }),
    time: formatTimeLabel(meeting.time),
    calendar: isInternal ? isCalendarLinkedInternalMeeting(meeting) : meeting.calendarImported,
    manual: isInternal && isManualInternalMeeting(meeting),
    relation: isInternal ? internalMeetingRelation(meeting) : undefined,
  }
}

function DevelopmentNoteEmail({ id, heading, title }: { id: string; heading: string; title: string }) {
  const { apiFetch } = useAuth()
  const [state, setState] = useState<
    { status: "idle" | "loading" | "error" } | { status: "ready"; email: Partial<NoteEmailPreview> & { body?: string } }
  >({ status: "idle" })
  const email = state.status === "ready" ? state.email : undefined

  async function loadEmail() {
    setState({ status: "loading" })
    const notePath = `/ga-notes/${id}`
    try {
      const response = await apiFetch(`${notePath}/email`, { cache: "no-store" })
      if (response.ok) {
        setState({ status: "ready", email: await response.json() })
        return
      }
      if (response.status === 404) {
        const noteResponse = await apiFetch(notePath, { cache: "no-store" })
        if (noteResponse.ok) {
          const note: GaNote = await noteResponse.json()
          const manual = splitManualEmailNote(note.content)
          setState({ status: "ready", email: note.email_preview ?? {
            summary: manual?.body ?? note.content, original_email_url: manual?.sourceUrl,
          } })
          return
        }
      }
      setState({ status: "error" })
    } catch {
      setState({ status: "error" })
    }
  }

  return (
    <EmailNoteDisclosure
      title={heading}
      kind={emailNoteTitleKind(heading) ?? emailSubjectKind(email?.subject || title.split(" · ")[1] || "")}
      sourceUrl={email?.original_email_url}
      onOpenChange={open => { if (open && state.status === "idle") void loadEmail() }}
    >
      {state.status === "idle" || state.status === "loading" ? <span role="status">Duke ngarkuar emailin…</span> : null}
      {state.status === "error" ? (
        <div role="status">
          Emaili nuk u ngarkua. <button type="button" className="font-medium underline" onClick={() => void loadEmail()}>Provo përsëri</button>
        </div>
      ) : null}
      {email ? (
        <>
          {email.subject ? <p><strong>Subjekti</strong> {email.subject}</p> : null}
          {email.sender ? <p><strong>Dërguesi</strong> {email.sender}</p> : null}
          {email.body ? <p className="mt-2">{email.body}</p> : (
            <>
              <p className="mt-2">{email.body === "" ? "Ky email nuk ka tekst." : "Teksti i plotë i emailit nuk është ruajtur."}</p>
              {email.summary ? <p className="mt-2">{email.summary}</p> : null}
            </>
          )}
        </>
      ) : null}
    </EmailNoteDisclosure>
  )
}

export function DevelopmentMeetingAnswer({
  discussDiscordPost, reactingId,
  section, canUpdateMeetingStatus, pending, savingNote, updateNote, savingMeeting, updateMeetingStatus, resolveNote,
}: {
  section: DevelopmentMeetingReport["sections"][number]
  canUpdateMeetingStatus: boolean
  pending: boolean
  savingNote: NoteUpdate | null
  updateNote: (id: string, action: NoteAction, isEmail?: boolean) => void
  savingMeeting: { id: string; date: string } | null
  updateMeetingStatus: (meeting: M1Meeting, title: string, status: MeetingStatus) => void
  resolveNote: (id: string) => void
  discussDiscordPost: (id: string) => void
  reactingId: string | null
}) {
  const emailRows = section.rows.filter((row) => row.email_heading || row.email_body !== undefined)
  const groups: { horizontal: boolean; rows: typeof section.rows }[] = []
  for (const row of section.rows) {
    if (row.email_heading || row.email_body !== undefined) continue
    const horizontal = Boolean(row.meeting)
    const previous = groups.at(-1)
    if (previous?.horizontal === horizontal) previous.rows.push(row)
    else groups.push({ horizontal, rows: [row] })
  }
  const noteNumbers = section.key === "notes" || section.key === "emails"
    ? new Map([...groups.flatMap((group) => group.rows), ...emailRows].map((row, index) => [row.id, index + 1]))
    : undefined

  const renderRows = (rows: typeof section.rows, horizontal = false, discord = false) => (
    <ul key={rows[0].id}
      className={horizontal
        ? "grid min-w-0 grid-flow-col auto-cols-[min(100%,20rem)] gap-2 overflow-x-auto p-1 print:grid-flow-row print:auto-cols-auto print:overflow-visible"
        : "space-y-2"}
      tabIndex={horizontal && rows.length > 1 ? 0 : undefined}
      aria-label={horizontal ? section.title : undefined}>
      {(horizontal ? [...rows].sort((a, b) => Number(Boolean(a.canceled)) - Number(Boolean(b.canceled))) : rows).map((row) => {
        if (row.heading) return <li key={row.id} className="pt-1 text-sm font-semibold">{row.title}</li>
        const occurrence = row.meeting
        const meeting = occurrence ? meetingAppearance(occurrence) : undefined
        const meetingStatus: MeetingStatus = row.canceled ? "canceled" : occurrence?.occurrenceStatus === "held" ? "held" : ""
        const showStatusSelect = Boolean(occurrence?.id && canUpdateMeetingStatus)
        const savingStatus = Boolean(savingMeeting && savingMeeting.id === occurrence?.id && savingMeeting.date === occurrence.date)
        const savingNoteAction = savingNote?.id === row.id ? savingNote.action : undefined
        const noteNumber = discord ? undefined : noteNumbers?.get(row.id)
        const labels = meeting ? undefined : row.labels?.filter((label) => !row.task_status_labels?.includes(label))
        const isEmailMessage = section.key === "emails" && row.email_body !== undefined
        return (
          <li key={row.id} className={`flex min-w-0 items-start gap-2 rounded-lg border px-3 py-2 text-sm ${horizontal ? "flex-col" : "flex-wrap"} ${meeting?.tone ?? ""}`}
            style={row.color ? { backgroundColor: meeting ? undefined : row.color, borderColor: row.border, color: "#0f172a" } : undefined}>
            {noteNumber !== undefined ? (
              <span className="min-w-6 shrink-0 text-right text-xs font-semibold leading-5 tabular-nums text-slate-600">{noteNumber}.</span>
            ) : null}
            <div className={horizontal ? "w-full flex-1 [overflow-wrap:anywhere]" : "min-w-0 flex-1 break-words"}>
              {occurrence && meeting && (showStatusSelect || meeting.time || meeting.calendar || meeting.manual || meetingStatus) ? (
                <div className="mb-1 flex flex-wrap items-center gap-1">
                  {showStatusSelect ? (
                    <select
                      className="h-[22px] max-w-[92px] rounded-md border border-slate-300 bg-white px-1 py-px text-[11px] font-bold text-slate-700 data-[status=held]:border-green-300 data-[status=held]:bg-green-100 data-[status=held]:text-green-800 data-[status=canceled]:border-red-300 data-[status=canceled]:bg-red-100 data-[status=canceled]:text-red-800 print:hidden"
                      data-status={meetingStatus}
                      value={meetingStatus}
                      disabled={pending || savingMeeting !== null}
                      aria-label={`Statusi i takimit: ${row.title}`}
                      aria-busy={savingStatus}
                      onChange={(event) => updateMeetingStatus(occurrence, row.title, event.currentTarget.value as MeetingStatus)}
                    >
                      <option value="" aria-label="Pa status" />
                      <option value="held">Mbajtur</option>
                      <option value="canceled">Anuluar</option>
                    </select>
                  ) : null}
                  {meeting.time ? <span className="meeting-time-chip">{meeting.time}</span> : null}
                  {meeting.calendar ? <span className="calendar-meeting-badge">CAL</span> : null}
                  {meeting.manual ? <span className="manual-meeting-badge">MANUAL</span> : null}
                  {meetingStatus ? (
                    <span className={`rounded border px-1.5 py-0.5 text-xs ${showStatusSelect ? "hidden print:inline" : ""} ${
                      meetingStatus === "held" ? "border-green-300 bg-green-100 text-green-800" : "border-red-300 bg-red-100 text-red-800"
                    }`}>
                      {meetingStatus === "held" ? "Mbajtur" : "Anuluar"}
                    </span>
                  ) : null}
                </div>
              ) : null}
              {labels?.length || row.marker ? (
                <div className="mb-1 flex flex-wrap items-center gap-1">
                  {labels?.map((label, labelIndex) => (
                    <span key={labelIndex} className="rounded border border-current/20 px-1.5 py-0.5 text-xs font-medium">
                      {label}
                    </span>
                  ))}
                  {row.marker ? (
                    <span className="rounded border border-blue-300 bg-blue-50 px-1.5 py-0.5 text-xs font-bold text-red-700">
                      <TaskMarkerDisplay value={row.marker} byGa={row.marker_by_ga} />
                    </span>
                  ) : null}
                </div>
              ) : null}
              {row.marker_comment ? <TaskMarkerComment comment={row.marker_comment} taskId={row.id} /> : null}
              <div>
                {meeting?.relation ? (
                  <span className="meeting-relation-badge" title={`${meeting.relation === "PARA" ? "Para" : "Pas"} takimit extern`}>
                    {meeting.relation}
                  </span>
                ) : null}
                {row.task_status_labels?.length ? (
                  <span className="sr-only">{row.task_status_labels.join(", ")}. </span>
                ) : null}
                {row.email_heading ? (
                  <DevelopmentNoteEmail id={row.id} heading={row.email_heading} title={row.title} />
                ) : isEmailMessage ? (
                  <EmailNoteDisclosure title={row.title} subtitle={row.detail} sourceUrl={row.href} kind={emailSubjectKind(row.title)}>
                    {row.email_body || "Ky email nuk ka tekst."}
                  </EmailNoteDisclosure>
                ) : (
                  <span className={row.canceled ? "line-through decoration-red-600 decoration-2" : undefined}>
                    <MeetingBlockBadge show={meeting?.tone === "outlook-block"} />
                    {row.href?.startsWith("http") ? (
                      <a href={row.href} target="_blank" rel="noreferrer" className="font-medium underline-offset-4 hover:underline">{row.title}</a>
                    ) : row.href ? (
                      <Link href={row.href} className="font-medium underline-offset-4 hover:underline">{row.title}</Link>
                    ) : row.title}
                  </span>
                )}
              </div>
              {row.from_claude && <div className="mt-1"><ClaudeSourceBadge
                read={row.claude_read}
                label={row.claude_read === undefined ? undefined : row.claude_read ? "Nga Claude · E lexuar" : "Nga Claude · E palexuar"}
              /></div>}
              {row.task_assignees?.length ? (
                <div className="mt-1 flex flex-wrap gap-1">
                  {row.task_assignees.map((name) => (
                    <span key={name} title={name} className="inline-flex h-6 min-w-6 items-center justify-center rounded-full border border-slate-300 bg-slate-200 px-1.5 text-[10px] font-bold leading-none text-slate-900">
                      {personInitials(name)}
                    </span>
                  ))}
                </div>
              ) : null}
              {row.detail && !isEmailMessage ? <p className="whitespace-pre-line text-xs">{row.detail}</p> : null}
              {discord && row.attachments?.length ? <DiscordAttachmentFiles files={row.attachments} /> : null}
              {row.meeting_url && !row.canceled ? (
                <a href={row.meeting_url} target="_blank" rel="noreferrer" className="text-xs font-medium underline">
                  Hap takimin
                </a>
              ) : null}
            </div>
            {discord && (
              <Button type="button" size="sm" variant="outline"
                className="ml-auto shrink-0 text-base hover:border-emerald-400 hover:bg-emerald-50 print:hidden"
                title="Shëno si të diskutuar me 👍 nga boti në Discord"
                aria-label={`Shëno si të diskutuar pikën nga ${row.title} me 👍 në Discord`}
                aria-busy={reactingId === row.id} disabled={pending || reactingId !== null}
                onClick={event => { event.stopPropagation(); discussDiscordPost(row.id) }}>
                {reactingId === row.id ? "…" : "👍"}
              </Button>
            )}
            {!discord && (section.key === "notes" || row.email_review) ? (
              <div className="ml-auto flex flex-wrap items-center justify-end gap-2" aria-busy={Boolean(savingNoteAction)}>
                {row.email_review?.is_discussed ? (
                  <Badge variant="outline" className="h-6 rounded-md border-emerald-700 bg-emerald-600 px-2 text-[10px] font-semibold text-white" aria-label="Diskutuar">YES</Badge>
                ) : (
                  <Button type="button" size="sm" variant="outline" disabled={pending || savingNote !== null}
                    className="h-6 px-2 text-[11px] border-dashed border-slate-300 bg-white text-slate-500 hover:border-emerald-300 hover:bg-emerald-50 hover:text-emerald-700 print:hidden"
                    title="Shëno si të diskutuar"
                    onClick={() => updateNote(row.id, "discuss", isEmailMessage)}>
                    YES
                  </Button>
                )}
                {row.email_review?.is_closed ? (
                  <Badge variant="outline" className="h-7 rounded-md border-emerald-200 bg-emerald-50 px-1.5 py-0 text-[10px] text-emerald-700">Closed</Badge>
                ) : (
                  <PxNoteActionButton action="close" disabled={pending || savingNote !== null}
                    className="print:hidden" onClick={() => updateNote(row.id, "close", isEmailMessage)} />
                )}
                {section.key === "notes" && <ReportPxNoteActions noteId={row.id} createOnly onChanged={() => resolveNote(row.id)} />}
              </div>
            ) : null}
          </li>
        )
      })}
    </ul>
  )
  return (
    <div className="mt-2 space-y-2">
      {groups.map(({ rows, horizontal }) => renderRows(rows, horizontal))}
      {emailRows.length ? (
        <details className="group/email rounded-lg border px-3 py-2">
          <summary className="flex cursor-pointer list-none items-center gap-2 text-sm font-medium [&::-webkit-details-marker]:hidden">
            <Plus className="size-4 group-open/email:hidden" aria-hidden="true" />
            <Minus className="hidden size-4 group-open/email:block" aria-hidden="true" />
            Email-et ({emailRows.length})
          </summary>
          <div className="mt-2">{renderRows(emailRows)}</div>
        </details>
      ) : null}
      {section.message || (!section.rows.length && !section.discord_notes) ? (
        <p className="text-sm text-muted-foreground">{section.message || "Nuk ka për sot."}</p>
      ) : null}
      {section.discord_notes ? (
        <div className="space-y-2 rounded-lg border p-3">
          <h4 className="text-sm font-semibold">Discord · #zhvillim-text</h4>
          {section.discord_notes.interval ? (
            <p className="text-xs text-muted-foreground">{section.discord_notes.interval}</p>
          ) : null}
          {section.discord_notes.rows.length ? renderRows(section.discord_notes.rows, false, true) : null}
          {section.discord_notes.message ? (
            <p className="text-sm text-muted-foreground">{section.discord_notes.message}</p>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}
