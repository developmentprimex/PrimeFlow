"use client"

import { meetingTranslator } from "@/lib/meeting-notes-language"
import { hasOutlookBlockCategory } from "@/lib/meeting-tone"
import { MeetingBlockBadge } from "@/components/meeting-block-badge"

import * as React from "react"
import Link from "next/link"
import { recordingKindLabel } from "@/lib/recording-types"
import { useRouter, useSearchParams } from "next/navigation"
import { ChevronDown, ChevronLeft, ChevronRight, Mic, Upload } from "lucide-react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import {
  clock, dmy, isNoteDone, matchesMeetingPointStatus, meetingProtocolHref, readError, STATUS_STYLE,
  type MeetingDetail, type MeetingNote, type MeetingNotePage, type MeetingNotePageDetail, type MeetingNoteTaskStatus, type MeetingPointStatusFilter,
} from "@/lib/meeting-notes"
import { MeetingNoteSession, NotesTable } from "@/components/meeting-notes/notes-table"
import { PointStatusFilter } from "@/components/meeting-notes/point-status-filter"
import { SessionSummaryPanel, TranscriptAnswer, useSessionSummary } from "@/components/meeting-notes/session-summary"
import { BzReviewPanel } from "@/components/meeting-notes/bz-review"
import { LinkPointsDialog } from "@/components/meeting-notes/link-points-dialog"
import { NoteTaskActions, useMeetingNoteTasks } from "@/components/meeting-notes/note-task-actions"
import { noteWasDiscussed, SharedNoteOrigin } from "@/components/meeting-notes/shared-page"
import { MeetingClientPicker, type MeetingClientSelection } from "@/components/meeting-notes/client-picker"
import { TakIntRecording } from "@/components/meeting-notes/tak-int-recording"
import { RelatedRecordingStatus } from "@/components/meeting-recordings/related-recording-status"
import { MeetingNoteForm } from "./meeting-note-form"
import { StatusLegend } from "@/components/meeting-notes/status-legend"
import { useUsersMap } from "@/components/meeting-notes/use-lookups"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"

export function MeetingSessionDetail({ id, protocol }: {
  id: string
  protocol?: { pageId: string; day: string; title: string }
}) {
  const router = useRouter()
  const searchParams = useSearchParams()
  const requestedDate = protocol?.day ?? searchParams.get("date")
  const { apiFetch } = useAuth()
  const users = useUsersMap()
  const [loadedDetail, setLoadedDetail] = React.useState<MeetingDetail | null>(null)
  const detail = loadedDetail?.meeting.id === id ? loadedDetail : null
  const english = detail?.kind === "EXTERNAL"
  const t = meetingTranslator(english)
  const dates = detail?.sessions.map((item) => item.date) ?? []
  const session = detail ? protocol?.day ?? (requestedDate && dates.includes(requestedDate) ? requestedDate
    : dates.filter((day) => day <= detail.today).at(-1) || dates[0] || detail.today) : null
  const [notes, setNotes] = React.useState<MeetingNote[]>([])
  const [sharedPage, setSharedPage] = React.useState<MeetingNotePageDetail | null>(null)
  const sessionOnly = searchParams.get("notes") === "session"
  const [newPageTitle, setNewPageTitle] = React.useState<string | null>(null)
  const [savingPage, setSavingPage] = React.useState(false)
  const [error, setError] = React.useState("")
  const [loadedNotesScope, setLoadedNotesScope] = React.useState("")
  const [pointStatus, setPointStatus] = React.useState<MeetingPointStatusFilter | null>(null)
  const [filterMeeting, setFilterMeeting] = React.useState("")
  const [filterDay, setFilterDay] = React.useState("")
  const [selected, setSelected] = React.useState<Set<string>>(new Set())
  const [linkSelection, setLinkSelection] = React.useState<{ scope: string; notes: MeetingNote[] } | null>(null)
  const [bulkBusy, setBulkBusy] = React.useState(false)
  const [clientDraft, setClientDraft] = React.useState<MeetingClientSelection | null | undefined>(undefined)
  const [savingClient, setSavingClient] = React.useState(false)
  const savingClientRef = React.useRef(false)
  const notesRequest = React.useRef(0)
  const currentSession = detail?.sessions.find((item) => item.date === session)
  const sessionPageId = currentSession?.note_page_id
  const pageId = protocol?.pageId ?? (sessionPageId === undefined ? detail?.note_page_id : sessionPageId)
  const view = searchParams.get("view")
  const protocolId = protocol || view === "session" || view === "bz-me" ? null
    : requestedDate === session ? pageId : detail?.note_page_id ?? pageId
  const summaryRevision = `${pageId ?? ""}:${JSON.stringify([
    currentSession?.recordings.map(item => [item.id, item.status]),
    notes.map(note => [note.id, note.content, note.reference, note.is_closed, note.manual_status]),
  ])}`
  const summary = useSessionSummary(id, english && !protocolId ? session : null, summaryRevision)
  const [bzRevision, setBzRevision] = React.useState(0)
  const refreshBz = () => setBzRevision((version) => version + 1)
  const noteTasks = useMeetingNoteTasks(id, detail?.can_review_bz && !protocolId ? session : null,
    `${bzRevision}:${summaryRevision}:${notes.map((note) => note.ga_note_id || "").join(",")}`, refreshBz)
  const notesScope = `${id}:${pageId ?? ""}:${session ?? ""}`
  const loadingNotes = loadedNotesScope !== notesScope
  const noteContext = pageId && session ? { page_id: pageId, meeting_id: id, occurrence_date: session } : undefined
  const contextFor = (note: MeetingNote) => {
    if (!protocol || !sharedPage) return noteContext
    const matching = filterDay ? sharedPage.linked_sessions?.filter(item =>
      item.date === filterDay && (!filterMeeting || item.meeting_id === filterMeeting)) : []
    if (matching?.length === 1 && noteWasDiscussed(sharedPage, note, matching[0].meeting_id, filterDay)) {
      return { page_id: protocol.pageId, meeting_id: matching[0].meeting_id, occurrence_date: filterDay }
    }
    const origin = sharedPage.linked_sessions?.find(item => item.meeting_id === note.meeting_id && item.date === note.occurrence_date)
    return origin ? { page_id: protocol.pageId, meeting_id: origin.meeting_id, occurrence_date: origin.date } : undefined
  }
  const recordingHref = (recordingId: string, seconds?: number) => {
    const params = new URLSearchParams({ fromMeeting: id })
    if (session) params.set("fromSession", session)
    if (sessionOnly) params.set("notes", "session")
    if (seconds !== undefined) params.set("t", String(seconds))
    return `/meeting-recordings/${recordingId}?${params}`
  }

  const loadDetail = React.useCallback(async () => {
    const response = await apiFetch(`/meeting-notes/meetings/${id}`, { cache: "no-store" })
    if (!response.ok) throw new Error(await readError(response, t("Takimi nuk u ngarkua.")))
    const data = (await response.json()) as MeetingDetail
    setLoadedDetail(data)
  }, [apiFetch, id, setLoadedDetail, t])

  const loadNotes = React.useCallback(async (day: string, notesPageId: string | null | undefined, quiet = false) => {
    const request = ++notesRequest.current
    try {
      const path = notesPageId ? `/meeting-notes/pages/${notesPageId}?meeting_id=${id}&session=${day}` : `/meeting-notes/meetings/${id}/notes?session=${day}&scope=session`
      const response = await apiFetch(path, { cache: "no-store" })
      if (!response.ok) throw new Error(await readError(response, t("Shënimet nuk u ngarkuan.")))
      const data = await response.json()
      if (request !== notesRequest.current) return
      const page = notesPageId ? data as MeetingNotePageDetail : null
      setSharedPage(page)
      setNotes(page ? page.notes : data as MeetingNote[])
      if (!quiet) setSelected(new Set())
      setError("")
    } catch (e) {
      if (request !== notesRequest.current) return
      setError(e instanceof Error ? e.message : String(e))
      if (!quiet) { setNotes([]); setSharedPage(null); setSelected(new Set()) }
    } finally {
      if (request === notesRequest.current) setLoadedNotesScope(`${id}:${notesPageId ?? ""}:${day}`)
    }
  }, [apiFetch, id, setError, setSelected, t])

  React.useEffect(() => {
    void Promise.resolve().then(loadDetail).catch((e) => setError(e instanceof Error ? e.message : String(e)))
  }, [loadDetail])
  React.useEffect(() => {
    if (protocolId) {
      const hash = window.location.hash
      router.replace(meetingProtocolHref(id, protocolId, requestedDate) + (/^#(?:note-[\da-f-]+|meeting-new-note)$/i.test(hash) ? hash : ""))
    } else if (session) {
      void Promise.resolve().then(() => loadNotes(session, pageId))
    }
  }, [id, protocolId, requestedDate, router, session, pageId, loadNotes])
  React.useEffect(() => {
    const anchor = window.location.hash.slice(1)
    if (anchor === "shared-notes-page" && detail) document.getElementById(anchor)?.scrollIntoView({ block: "nearest" })
    if (!loadingNotes && (anchor === "meeting-new-note" || anchor.startsWith("note-"))) {
      document.getElementById(anchor)?.scrollIntoView({ block: anchor === "meeting-new-note" ? "start" : "nearest" })
    }
  }, [detail, loadingNotes])

  const changeSession = (meetingId: string, day: string) => {
    if (protocol) {
      setFilterDay("")
      setFilterMeeting("")
      setSelected(new Set())
      router.replace(meetingProtocolHref(meetingId, protocol.pageId, day), { scroll: false })
      return
    }
    if (meetingId !== id) {
      router.push(`/meetings/${meetingId}?view=session&date=${day}&notes=session`)
      return
    }
    const url = new URL(window.location.href)
    url.searchParams.set("date", day)
    if (pageId && detail && day < detail.today) url.searchParams.set("notes", "session")
    else url.searchParams.delete("notes")
    url.hash = ""
    window.history.replaceState(null, "", url)
    setSelected(new Set())
  }

  const replaceNote = (note: MeetingNote) => setNotes((current) => current.map((item) => item.id === note.id ? note : item))
  const refreshHistory = () => { if (pageId && session) void loadNotes(session, pageId, true) }
  const removeNote = (noteId: string) => {
    setNotes((current) => current.filter((item) => item.id !== noteId))
    setSelected((current) => { const next = new Set(current); next.delete(noteId); return next })
  }

  const sendSelected = async (merge: boolean) => {
    const ids = pxSelection.map((note) => note.id)
    if (!ids.length) return
    setBulkBusy(true)
    try {
      const response = await apiFetch("/meeting-notes/send-to-px", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ note_ids: ids, merge }) })
      if (!response.ok) throw new Error(await readError(response, t("Shënimet nuk u dërguan në PX Notes.")))
      const updated = (await response.json()) as MeetingNote[]
      const byId = new Map(updated.map((note) => [note.id, note]))
      setNotes((current) => current.map((note) => byId.get(note.id) || note))
      setSelected(new Set())
      toast.success(merge ? t("U krijua 1 shënim në PX Notes. Krijo detyrën atje.") : english ? `${updated.length} notes sent to PX Notes.` : `${updated.length} shënime u dërguan në PX Notes.`)
    } catch (e) { toast.error(e instanceof Error ? e.message : String(e)) }
    finally { setBulkBusy(false) }
  }

  const closeSelected = async () => {
    setBulkBusy(true)
    try {
      for (const note of selectedNotes) {
        const noteId = note.id
        const response = await apiFetch(`/meeting-notes/${noteId}`, { method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ is_closed: true, session_context: contextFor(note) }) })
        if (response.ok) replaceNote((await response.json()) as MeetingNote)
        else toast.error(await readError(response, t("Ndryshimi nuk u ruajt.")))
      }
      setSelected(new Set())
    } catch (e) { toast.error(e instanceof Error ? e.message : String(e)) }
    finally { setBulkBusy(false); refreshHistory() }
  }

  const savePage = async (selection: { page_id: string | null } | { title: string }) => {
    setSavingPage(true)
    try {
      const response = await apiFetch(`/meeting-notes/meetings/${id}/page`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(selection),
      })
      if (!response.ok) throw new Error(await readError(response, t("Ndryshimi nuk u ruajt.")))
      const page = await response.json() as MeetingNotePage | null
      setLoadedDetail((current) => current && ({ ...current, note_page_id: page?.id ?? null,
        note_pages: page && !current.note_pages?.some((item) => item.id === page.id) ? [...(current.note_pages ?? []), page] : current.note_pages,
      }))
      if (protocol && page?.id !== protocol.pageId) {
        router.replace(meetingProtocolHref(id, page?.id, session))
      }
      setNewPageTitle(null)
      const url = new URL(window.location.href)
      url.searchParams.delete("notes")
      window.history.replaceState(null, "", url)
    } catch (e) { toast.error(e instanceof Error ? e.message : String(e)) }
    finally { setSavingPage(false) }
  }

  const saveClient = async (selectedClient: MeetingClientSelection | null) => {
    if (!detail || savingClientRef.current) return
    if (selectedClient && !selectedClient.name.trim()) {
      toast.error(t("Shkruaj emrin e klientit të ri."))
      return
    }
    savingClientRef.current = true
    setSavingClient(true)
    try {
      const response = await apiFetch(`/meeting-notes/meetings/${id}/client`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ client_id: selectedClient?.id || null, client_name: selectedClient?.name.trim() || null }),
      })
      if (!response.ok) throw new Error(await readError(response, t("Klienti nuk u ruajt.")))
      const saved = await response.json() as { client_id: string | null; client_name: string | null }
      setLoadedDetail((current) => current ? { ...current, meeting: { ...current.meeting, client_id: saved.client_id, client_name: saved.client_name } } : current)
      setClientDraft(undefined)
      toast.success(t("Klienti u ruajt."))
      await loadDetail()
    } catch (e) {
      if (!selectedClient || selectedClient.id) setClientDraft(undefined)
      toast.error(e instanceof Error ? e.message : String(e))
    }
    finally { savingClientRef.current = false; setSavingClient(false) }
  }

  const changeClient = (selection: MeetingClientSelection | null) => {
    setClientDraft(selection)
    if (!selection || selection.id) void saveClient(selection)
  }

  if (error && !detail) return <p role="alert" className="text-sm text-destructive">{error}</p>
  if (!detail || protocolId) return <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p>

  const currentPage = sharedPage?.id === pageId ? sharedPage : null
  const activePointStatus = pointStatus ?? (pageId ? "all" : "open")
  const filterSessions = currentPage?.linked_sessions?.filter(item => !filterMeeting || item.meeting_id === filterMeeting) ?? []
  const sessionNotes = notes.filter((note) => {
    if (!currentPage || !session) return true
    if (protocol) {
      const matches = (meeting: string | null, day: string) =>
        (!filterMeeting || meeting === filterMeeting) && (!filterDay || day === filterDay)
      return matches(note.meeting_id, note.occurrence_date)
        || currentPage.history[note.id]?.some(change => matches(change.meeting_id, change.occurrence_date))
    }
    const discussed = noteWasDiscussed(currentPage, note, id, session)
    if (sessionOnly) return discussed
    return discussed || (note.occurrence_date <= session && !isNoteDone(note))
  })
  const visibleNotes = sessionNotes.filter((note) => matchesMeetingPointStatus(note, activePointStatus))
  const statusCounts = (["TODO", "IN_PROGRESS", "WAITING_CLIENT", "DONE"] as MeetingNoteTaskStatus[]).map((status) => ({
    status, count: notes.filter((note) => note.manual_status === status).length,
  }))
  const client = detail.meeting.client_name
  const savedClient = client ? { id: detail.meeting.client_id || null, name: client } : null
  const selectedClient = clientDraft === undefined ? savedClient : clientDraft
  const canceled = detail.sessions.filter((s) => s.status === "canceled")
  const selectedNotes = visibleNotes.filter(note => selected.has(note.id))
  const selectableCount = selectedNotes.length
  const pxSelection = selectedNotes.filter(note => !note.ga_note_id)
  const mixedSelection = new Set(pxSelection.map(note => note.meeting_id)).size > 1
  const pageTitle = detail.note_pages?.find((page) => page.id === pageId)?.title
  const sessionOptions = protocol ? currentPage?.linked_sessions ?? [] : [
    ...(dates.length ? dates : [detail.today]).map((date) => ({ meeting_id: id, title: detail.meeting.title, date })),
    ...(loadingNotes ? [] : currentPage?.linked_sessions ?? []).filter((item) => item.meeting_id !== id),
  ].sort((a, b) => a.date.localeCompare(b.date) || a.title.localeCompare(b.title) || a.meeting_id.localeCompare(b.meeting_id))
  const sessionIndex = sessionOptions.findIndex((item) => item.meeting_id === id && item.date === session)
  const previousSession = sessionOptions[sessionIndex - 1]
  const nextSession = sessionOptions[sessionIndex + 1]
  const sessionDetails = new Map(detail.sessions.map((item) => [item.date, item]))
  const recordings = [
    ...(currentSession ? [currentSession] : []),
    ...detail.sessions.filter((item) => item.date !== session).sort((a, b) => b.date.localeCompare(a.date)),
  ].flatMap(({ date, recordings }) => recordings.map((recording) => ({ date, recording })))

  return <div className="min-w-0 w-full space-y-2">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div className="min-w-0 space-y-2">
        <Link href="/meetings" className="text-xs text-muted-foreground">{t("← Protokolli i takimeve")}</Link>
        <div className="flex flex-wrap items-end gap-x-4 gap-y-2">
          <h1 className="pb-1 text-xl font-semibold leading-tight">
            <MeetingBlockBadge show={hasOutlookBlockCategory(
              detail.meeting.meeting_type === "internal"
                ? detail.related_external_meeting?.calendar_categories
                : detail.meeting.calendar_categories
            )} />
            {protocol?.title ?? detail.meeting.title}
          </h1>
          <div className="flex min-w-0 flex-wrap items-end gap-2">
            <div aria-busy={savingClient} className="w-56 max-w-full [&_select]:h-8 [&_select]:text-xs [&_input]:h-8 [&_input]:text-xs">
              <MeetingClientPicker english={english} id="meeting-client" value={selectedClient} onChange={changeClient} onCommit={(selection) => void saveClient(selection)} disabled={savingClient} />
            </div>
            <section id="shared-notes-page" className="flex min-w-0 scroll-mt-6 flex-wrap items-end gap-2">
              <label className="grid w-56 max-w-full gap-1 text-xs font-medium">
                {english ? "Shared notes page" : "Faqja e përbashkët e shënimeve"}
                <select className="h-8 w-full rounded-md border bg-background px-2 text-xs" value={detail.note_page_id ?? ""}
                  disabled={savingPage || savingClient} onChange={(event) => void savePage({ page_id: event.target.value || null })}>
                  <option value="">{english ? "No shared page" : "Pa faqe të përbashkët"}</option>
                  {(detail.note_pages ?? []).map((page) => <option value={page.id} key={page.id}>{page.title}</option>)}
                </select>
              </label>
              {newPageTitle === null ? <Button type="button" size="sm" variant="outline" disabled={savingPage || savingClient}
                onClick={() => setNewPageTitle(detail.meeting.title)}>{english ? "Create page" : "Krijo faqe"}</Button>
                : <form className="flex min-w-0 flex-wrap gap-2" onSubmit={(event) => { event.preventDefault(); void savePage({ title: newPageTitle.trim() }) }}>
                  <Input aria-label={english ? "Page name" : "Emri i faqes"} maxLength={200} className="h-8 w-56 max-w-full" value={newPageTitle}
                    onChange={(event) => setNewPageTitle(event.target.value)} disabled={savingPage || savingClient} />
                  <Button size="sm" disabled={savingPage || savingClient || !newPageTitle.trim()}>{t("Ruaj")}</Button>
                  <Button type="button" size="sm" variant="ghost" disabled={savingPage} onClick={() => setNewPageTitle(null)}>{t("Anulo")}</Button>
                </form>}
              {pageId && !protocol && <Button asChild size="sm" variant="link"><Link href={`/meetings/pages/${pageId}`}>{english ? "Open shared page" : "Hap faqen e përbashkët"}</Link></Button>}
              {english && sessionPageId !== undefined && sessionPageId !== detail.note_page_id &&
                <span className="pb-2 text-xs text-muted-foreground">Session notes page · {pageTitle || "No shared page"}</span>}
            </section>
          </div>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        {detail.meeting.project_id && <Button asChild size="sm" variant="outline"><Link href={`/meetings/client/${detail.meeting.project_id}`}>{t("Historia e projektit")}</Link></Button>}
      </div>
    </div>

    {error && <p role="alert" className="text-sm text-destructive">{t(error)}</p>}

    <div className="flex flex-wrap items-center gap-2">
      <div className="flex min-w-0 items-center gap-1" role="group" aria-label={t("Seancat")}>
        <Button type="button" size="icon-sm" variant="outline" disabled={!previousSession}
          aria-label={english ? "Previous session" : "Seanca e mëparshme"}
          onClick={() => changeSession(previousSession.meeting_id, previousSession.date)}>
          <ChevronLeft aria-hidden="true" />
        </Button>
        <select aria-label={english ? "Session date" : "Data e seancës"}
          className="h-8 min-w-0 max-w-56 rounded-md border bg-background px-2 text-xs font-medium"
          value={sessionIndex} onChange={(event) => {
            const item = sessionOptions[event.target.selectedIndex]
            if (item) changeSession(item.meeting_id, item.date)
          }}>
          {sessionOptions.map((item, index) => {
            const ownSession = item.meeting_id === id ? sessionDetails.get(item.date) : undefined
            return <option key={`${item.meeting_id}:${item.date}`} value={index}>
              {dmy(item.date)}{protocol || item.meeting_id !== id ? ` · ${item.title}` : ""}
              {ownSession?.is_today ? (english ? " · Today" : " · Sot") : ""}
              {ownSession?.status === "canceled" ? ` · ${t("Anuluar")}` : ""}
            </option>
          })}
        </select>
        <Button type="button" size="icon-sm" variant="outline" disabled={!nextSession}
          aria-label={english ? "Next session" : "Seanca e radhës"}
          onClick={() => changeSession(nextSession.meeting_id, nextSession.date)}>
          <ChevronRight aria-hidden="true" />
        </Button>
      </div>
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button type="button" size="sm" variant="outline">
            {english ? "Recordings" : "Regjistrimet"} ({recordings.length}) <ChevronDown aria-hidden="true" />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" className="w-72 max-w-(--radix-dropdown-menu-content-available-width)">
          {recordings.length ? recordings.map(({ date, recording }) =>
            <DropdownMenuItem key={recording.id} asChild>
              <Link href={recordingHref(recording.id)} className="flex-col items-start gap-0.5">
                <span className="w-full truncate font-medium">{recording.title}</span>
                <span className="text-xs text-muted-foreground">
                  {dmy(date)} · {recordingKindLabel(recording.mime_type, english, recording.capture_source_type)}
                  {recording.duration_seconds !== null ? ` · ${clock(recording.duration_seconds)}` : ""}
                </span>
              </Link>
            </DropdownMenuItem>)
            : <DropdownMenuItem disabled>{english ? "No recordings yet" : "Ende pa regjistrime"}</DropdownMenuItem>}
        </DropdownMenuContent>
      </DropdownMenu>
      {(english || !currentSession?.recordings.length) && <Button asChild size="sm" variant={currentSession?.recordings.length ? "outline" : "default"}>
        <Link href={`/meeting-recordings?meeting_id=${id}${session ? `&date=${session}` : ""}`}><Mic aria-hidden="true" />{t("Nis regjistrimin")}</Link>
      </Button>}
      {session && session <= detail.today && currentSession?.status !== "canceled" && <Button asChild size="sm" variant="outline">
        <Link href={`/meeting-recordings?upload=1&meeting_id=${id}&date=${session}`}><Upload aria-hidden="true" />{english ? "Upload video" : "Ngarko video"}</Link>
      </Button>}
      {canceled.length > 0 && <span className="text-xs text-muted-foreground">{t("Seancat e anuluara: shënimet e hapura kalojnë vetë te seanca e radhës.")}</span>}
    </div>

    <RelatedRecordingStatus meetingId={detail.meeting.id} english={english ?? false}
      onSaved={() => void loadDetail().catch((e) => setError(e instanceof Error ? e.message : String(e)))} />

    {detail.meeting.meeting_type === "internal" && session && (
      <TakIntRecording key={`${id}:${session}`} detail={detail} day={session} onLinkChanged={loadDetail} />
    )}
    {english && session && <SessionSummaryPanel summary={summary} meetingId={id}
      day={session} notes={notes} recordingHref={recordingHref}>
      {detail.can_review_bz && <BzReviewPanel key={`${id}:${session}`} meetingId={id}
        day={session} initiallyOpen={searchParams.get("view") === "bz-me"} revision={bzRevision} onChanged={refreshBz} />}
    </SessionSummaryPanel>}

    {session && <MeetingNoteForm english={english} disabled={savingPage || loadingNotes || Boolean(protocol && sessionIndex < 0)}
      targets={[{ meeting_id: id, date: session, title: detail.meeting.title }]}
      onAdded={note => {
        setNotes(current => [note, ...current])
        setPointStatus("all")
        setFilterMeeting("")
        setFilterDay("")
      }} />}

    {linkSelection?.scope === notesScope && session && <LinkPointsDialog meetingId={id} day={session} notes={linkSelection.notes}
      english={english} onClose={() => setLinkSelection(null)} onLinked={() => {
        setLinkSelection(null)
        setSelected(new Set())
        refreshBz()
        toast.success(english ? "Points linked to the task." : "Pikat u lidhën me detyrën.")
      }} />}

    {pageId && sessionOnly && session && session < detail.today && <p className="text-xs text-muted-foreground">
      {english ? "Items discussed in this session. Answer and status fields show their current values."
        : "Pikat e trajtuara në këtë seancë. Përgjigjet dhe statuset shfaqin vlerat aktuale."}
    </p>}
    <div className="flex flex-wrap items-end gap-2">
      {protocol && currentPage && <>
        {currentPage.meetings.length > 1 && <label className="grid gap-1 text-xs font-medium">{english ? "Meeting" : "Takimi"}
          <select className="h-9 rounded-md border bg-background px-2 text-sm" value={filterMeeting}
            onChange={event => { setFilterMeeting(event.target.value); setFilterDay(""); setSelected(new Set()) }}>
            <option value="">{english ? "All meetings" : "Të gjitha takimet"}</option>
            {currentPage.meetings.map(item => <option key={item.id} value={item.id}>{item.title}</option>)}
          </select>
        </label>}
        <label className="grid gap-1 text-xs font-medium">{english ? "Session" : "Seanca"}
          <select className="h-9 rounded-md border bg-background px-2 text-sm" value={filterDay}
            onChange={event => { setFilterDay(event.target.value); setSelected(new Set()) }}>
            <option value="">{english ? "All sessions" : "Të gjitha seancat"}</option>
            {Array.from(new Set(filterSessions.map(item => item.date))).sort().reverse().map(day =>
              <option key={day} value={day}>{dmy(day)}</option>)}
          </select>
        </label>
      </>}
      <PointStatusFilter english={english} value={activePointStatus} onChange={(value) => {
        setPointStatus(value)
        setSelected(new Set())
      }} />
    </div>
    {loadingNotes ? <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p>
      : visibleNotes.length ? <MeetingNoteSession.Provider value={protocol ? undefined : noteContext}><NotesTable getSessionContext={contextFor} notes={visibleNotes} kind={detail.kind} users={users} selected={selected} recordingHref={recordingHref}
        renderTaskActions={detail.can_review_bz && session ? (note) => <NoteTaskActions key={`${session}:${note.id}`}
          note={note} users={users} review={noteTasks} /> : undefined}
        onToggleSelect={(noteId) => setSelected((current) => { const next = new Set(current); if (next.has(noteId)) next.delete(noteId); else next.add(noteId); return next })}
        onChanged={(note) => { replaceNote(note); refreshHistory() }} onRemoved={removeNote}
        onTasksChanged={() => { if (!pageId && session) void loadNotes(session, pageId) }}
        renderNoteContext={currentPage ? (note) => <SharedNoteOrigin page={currentPage} note={note} users={users} english={english} /> : undefined}
        renderAnswerDetails={english && summary.data?.result ? (note) => <TranscriptAnswer note={note}
          findings={summary.data?.result?.notes.find(item => item.id === note.id)?.findings ?? []}
          context={contextFor(note)} recordingHref={recordingHref} onChanged={(updated) => { replaceNote(updated); refreshHistory() }}
          onConflict={() => { if (session) void loadNotes(session, pageId, true) }} /> : undefined}
      /></MeetingNoteSession.Provider>
      : <p className="rounded-md border border-dashed p-6 text-center text-sm text-muted-foreground">
        {t(sessionNotes.length ? "Nuk ka pika që përputhen me filtrin." : "Nuk ka shënime për këtë seancë ende.")}
      </p>}
    <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
      <StatusLegend english={english} withStatuses={false} />
      <div className="flex flex-wrap gap-1" aria-label={english ? "Task totals" : "Numërimet e detyrave"}>
        {statusCounts.map(({ status, count }) => <span key={status} className={`border border-slate-600 px-1.5 py-0.5 text-xs font-bold ${status === "DONE" ? "bg-green-200 text-slate-900" : STATUS_STYLE[status].cell}`}>{english && status === "WAITING_CLIENT" ? "WAITING" : STATUS_STYLE[status].label} {count}</span>)}
      </div>
    </div>
    {selectableCount > 0 && <div role="group" aria-label={english ? "Selected notes actions" : "Veprimet për pikat e zgjedhura"}
      className="sticky bottom-3 z-40 ml-auto flex w-fit max-w-full flex-wrap items-center gap-2 rounded-lg border bg-background px-3 py-2 shadow-md">
      <span role="status" className="mr-1.5 font-semibold">{selectableCount} {english ? "selected" : "të zgjedhura"}</span>
      <Button size="sm" disabled={bulkBusy || pxSelection.length < 2 || pxSelection.length > 50 || mixedSelection}
        title={mixedSelection ? (english ? "Select notes from the same meeting" : "Zgjidh shënime nga i njëjti takim") : pxSelection.length < 2 ? t("Zgjidh të paktën 2 shënime") : undefined}
        onClick={() => void sendSelected(true)}>{t("Bashko në 1 shënim PX")}</Button>
      <Button size="sm" variant="outline" disabled={bulkBusy || !pxSelection.length || pxSelection.length > 50} onClick={() => void sendSelected(false)}>{t("Dërgo në PX veç e veç")}</Button>
      {detail.can_review_bz && session && <Button size="sm" variant="outline" disabled={bulkBusy || selectableCount > 50 || noteTasks.canEdit === false}
        onClick={() => setLinkSelection({ scope: notesScope, notes: selectedNotes })}>
        {english ? "Link to existing task" : "Lidh me detyrë ekzistuese"}
      </Button>}
      {selectableCount > 50 && <span className="text-sm text-muted-foreground">{english ? "Choose up to 50 notes per batch." : "Zgjidh deri në 50 shënime për çdo dërgim."}</span>}
      <Button size="sm" variant="outline" disabled={bulkBusy} onClick={() => void closeSelected()}>{t("Mbyll")}</Button>
      <Button size="sm" variant="ghost" className="ml-auto" onClick={() => setSelected(new Set())}>{t("Anulo")}</Button>
    </div>}
  </div>
}
