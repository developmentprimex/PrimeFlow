"use client"

import { meetingTranslator } from "@/lib/meeting-notes-language"

import * as React from "react"
import Link from "next/link"
import { ArrowRight, Check, ChevronDown, Search } from "lucide-react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate, KIND_LABEL, linkMeetingsToPage, meetingProtocolHref, readError, userInitials, userName, type MeetingNotePage, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { isIncludedOverviewMeeting, isOptionalOverviewMeeting } from "@/lib/meeting-notes-overview"
import { hasOutlookBlockCategory } from "@/lib/meeting-tone"
import { MeetingBlockBadge } from "@/components/meeting-block-badge"
import { meetingClientLabel } from "@/lib/meeting-client-label"
import { suggestMeetingPages } from "@/lib/meeting-page-suggestions"
import { occurrenceDateTime, isRecurringOverviewMeeting, meetingOverviewDateTime, sortMeetingOverviewRows } from "@/lib/meeting-overview-columns"
import { RECORDING_STATUS, recordingKindLabel } from "@/lib/recording-types"
import { useUsersMap } from "@/components/meeting-notes/use-lookups"
import { LinkRecordingDialog } from "@/components/meeting-recordings/link-recording-dialog"
import type { MeetingClientSelection } from "@/components/meeting-notes/client-picker"
import { StatusLegend } from "@/components/meeting-notes/status-legend"
import { PageMeetingPicker } from "@/components/meeting-notes/page-meeting-picker"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

const UNLINKED = "unlinked"
const NO_CLIENT = "no-client"
const th = "border border-slate-600 bg-white px-2 h-10 text-left align-bottom font-medium"
const td = "border border-slate-600 px-2 py-2.5 align-bottom"

function frequency(row: MeetingOverviewRow) {
  const type = (row.meeting.recurrence_type || "").toLowerCase()
  if (type === "weekly") return "Weekly"
  if (type === "monthly") return "Monthly"
  if (type === "yearly") return "Yearly"
  return row.kind === "EXTERNAL" ? "One-off" : "Njëherë"
}

function CountChip({ value, color, alwaysColored = false }: { value: number; color: string; alwaysColored?: boolean }) {
  return <span className={`inline-flex h-[26px] min-w-[34px] items-center justify-center border border-slate-600 text-[13px] font-bold ${value > 0 || alwaysColored ? color : "bg-white text-neutral-400"}`}>{value}</span>
}

function MeetingRecordings({ recordings, english }: {
  recordings: MeetingOverviewRow["recordings"]
  english: boolean
}) {
  const t = meetingTranslator(english)
  if (!recordings) return <span className="text-muted-foreground">—</span>
  if (!recordings.length) return <span className="text-xs text-muted-foreground">{t("Pa regjistrim")}</span>

  const links = recordings.map(recording => {
    const time = new Date(recording.recording_started_at).toLocaleTimeString("en-GB", {
      hour: "2-digit", minute: "2-digit", hourCycle: "h23",
    })
    return <div key={recording.id}>
      <Link href={`/meeting-recordings/${recording.id}`} title={recording.title}
        className="flex items-center gap-1.5 font-semibold text-emerald-800 underline underline-offset-2">
        <Check aria-hidden="true" className="size-4 shrink-0" />
        <span className="min-w-0 truncate">{recording.title}</span>
      </Link>
      <div className="ml-[22px] text-xs text-muted-foreground">
        <span className="whitespace-nowrap">
          {dmy(recording.occurrence_date)} · {recordingKindLabel(recording.mime_type, english, recording.capture_source_type)} · <time title={t("Ora e nisjes")} dateTime={recording.recording_started_at}>{time}</time>
        </span>
        {recording.status !== "READY" && <div>{t(RECORDING_STATUS[recording.status] ?? recording.status)}</div>}
      </div>
    </div>
  })

  if (links.length === 1) return links[0]
  return <details>
    <summary className="cursor-pointer text-xs font-semibold text-emerald-800">{recordings.length} {t("regjistrime")}</summary>
    <div className="mt-2 space-y-2">{links}</div>
  </details>
}

export default function MeetingsPage() {
  const { apiFetch } = useAuth()
  const users = useUsersMap()
  const [rows, setRows] = React.useState<MeetingOverviewRow[]>([])
  const [pages, setPages] = React.useState<MeetingNotePage[]>([])
  const [pagesError, setPagesError] = React.useState("")
  const [loading, setLoading] = React.useState(true)
  const [error, setError] = React.useState("")
  const [query, setQuery] = React.useState("")
  const [clientFilter, setClientFilter] = React.useState("")
  const [pageFilter, setPageFilter] = React.useState("")
  const [expanded, setExpanded] = React.useState<Set<string>>(new Set())
  const [pagesLoading, setPagesLoading] = React.useState(true)
  const [editor, setEditor] = React.useState<{ kind: "client" | "page"; meetingId?: string } | null>(null)
  const [linkMeeting, setLinkMeeting] = React.useState<MeetingOverviewRow | null>(null)
  const [clientOptions, setClientOptions] = React.useState<{ id: string; name: string }[]>([])
  const [clientOptionsError, setClientOptionsError] = React.useState("")
  const [clientsReady, setClientsReady] = React.useState(false)
  const [automaticLinkError, setAutomaticLinkError] = React.useState(false)
  const attemptedAutomaticLinks = React.useRef(new Set<string>())
  const [newClientName, setNewClientName] = React.useState("")
  const [savingRows, setSavingRows] = React.useState<Set<string>>(new Set())
  const [newPageTitle, setNewPageTitle] = React.useState("")
  const [newPageClientId, setNewPageClientId] = React.useState("")
  const [savingEdit, setSavingEdit] = React.useState(false)
  const [editError, setEditError] = React.useState("")
  const editorTrigger = React.useRef<HTMLElement | null>(null)
  const t = meetingTranslator(false)
  const today = isoDate(new Date())

  const loadClients = React.useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await apiFetch("/meeting-notes/clients", { cache: "no-store", signal })
      if (!response.ok) throw new Error()
      const clients = await response.json() as { id: string; name: string }[]
      if (!signal?.aborted) { setClientOptions(clients); setClientOptionsError(""); setClientsReady(true) }
    } catch {
      if (!signal?.aborted) setClientOptionsError("Lista e klientëve nuk u ngarkua. Provo ta hapësh sërish zgjedhjen.")
    }
  }, [apiFetch])

  React.useEffect(() => {
    const controller = new AbortController()
    void Promise.resolve().then(() => loadClients(controller.signal))
    return () => controller.abort()
  }, [loadClients])

  React.useEffect(() => {
    let active = true
    void apiFetch("/meeting-notes/overview?include_recordings=true&include_linked=true", { cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Takimet nuk u ngarkuan."))
      const data = (await response.json()) as MeetingOverviewRow[]
      if (active) { setRows(data); setError("") }
    }).catch((e) => { if (active) setError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (active) setLoading(false) })
    void apiFetch("/meeting-notes/pages", { cache: "no-store" }).then(async (response) => {
      if (!response.ok) throw new Error(await readError(response, "Faqet e shënimeve nuk u ngarkuan."))
      const data = await response.json() as MeetingNotePage[]
      if (active) setPages(data)
    }).catch((e) => { if (active) setPagesError(e instanceof Error ? e.message : String(e)) })
      .finally(() => { if (active) setPagesLoading(false) })
    return () => { active = false }
  }, [apiFetch])

  const search = query.trim().toLocaleLowerCase("sq")
  const includedRows = React.useMemo(() => rows.filter((row) => isIncludedOverviewMeeting(row.meeting)), [rows])
  const scopedRows = includedRows.filter((row) => row.note_page_id || !isOptionalOverviewMeeting(row.meeting))
  const pagesById = React.useMemo(() => new Map(pages.map(page => [page.id, page])), [pages])
  const clients = React.useMemo(() => {
    const entries = [...includedRows.map(row => row.meeting), ...pages]
    return [...new Map(entries.filter(row => row.client_id && row.client_name)
      .map(row => [row.client_id!, row.client_name!] as const)).entries()]
      .sort((a, b) => meetingClientLabel(a[1]).localeCompare(meetingClientLabel(b[1]), "sq") || a[1].localeCompare(b[1], "sq"))
  }, [includedRows, pages])
  const dropdownClients = React.useMemo(() =>
    [...new Map([...clients, ...clientOptions.map(({ id, name }) => [id, name] as const)]).entries()]
      .sort((a, b) => meetingClientLabel(a[1]).localeCompare(meetingClientLabel(b[1]), "sq") || a[1].localeCompare(b[1], "sq")),
  [clients, clientOptions])
  const { suggestions: suggestedPages, automatic } = React.useMemo(() =>
    suggestMeetingPages(includedRows, pages, dropdownClients), [includedRows, pages, dropdownClients])
  const applyPageLinks = React.useCallback((page: MeetingNotePage, ids: string[]) => {
    const linked = new Set(ids)
    setRows(current => current.map(row => linked.has(row.meeting.id) ? {
      ...row, note_page_id: page.id, note_page_manually_set: true,
      meeting: !row.meeting.client_id && page.client_id
        ? { ...row.meeting, client_id: page.client_id, client_name: page.client_name } : row.meeting,
    } : row))
  }, [])

  React.useEffect(() => {
    if (loading || pagesLoading || !clientsReady || pagesError || error) return
    const attempted = attemptedAutomaticLinks.current
    const pending = includedRows.flatMap(row => {
      const page = pagesById.get(automatic.get(row.meeting.id) ?? "")
      if (!page || attempted.has(row.meeting.id)) return []
      attempted.add(row.meeting.id)
      return [{ row, page }]
    })
    if (!pending.length) return
    const destinations = new Set(pending.map(item => item.page.id))
    void Promise.allSettled(pending.map(async ({ row, page }) => {
      const ids = await linkMeetingsToPage(apiFetch, page.id, [{
        meeting_id: row.meeting.id, expected_page_id: null,
        ...(page.client_id && !row.meeting.client_id ? { assign_page_client: true } : {}),
      }], true)
      applyPageLinks(page, ids)
      if (destinations.size === 1) setExpanded(current => new Set(current).add(page.id))
    })).then(results => {
      if (results.some(result => result.status === "rejected")) setAutomaticLinkError(true)
    })
  }, [apiFetch, applyPageLinks, automatic, clientsReady, error, includedRows, loading, pagesById, pagesError, pagesLoading])
  const matchesClient = (id: string | null | undefined) => !clientFilter || (id || NO_CLIENT) === clientFilter
  const filteredPages = pages.filter((page) => matchesClient(page.client_id))
  const groups = new Map<string, { page: MeetingNotePage | null; clientName: string | null; meetings: MeetingOverviewRow[] }>()
  for (const page of filteredPages) {
    if (!pageFilter || page.id === pageFilter) groups.set(page.id, { page, clientName: page.client_name, meetings: [] })
  }
  for (const row of scopedRows) {
    if (!matchesClient(row.meeting.client_id)) continue
    if (row.note_page_id && pagesById.has(row.note_page_id)) {
      groups.get(row.note_page_id)?.meetings.push(row)
    } else if (!pageFilter || pageFilter === UNLINKED) {
      const key = `${UNLINKED}:${row.meeting.client_id || NO_CLIENT}`
      const group = groups.get(key)
      if (group) group.meetings.push(row)
      else groups.set(key, { page: null, clientName: row.meeting.client_id ? row.meeting.client_name ?? null : null, meetings: [row] })
    }
  }
  const visibleGroups = [...groups].map(([key, group]) => {
    const label = meetingClientLabel(group.clientName || "")
    const title = group.page?.title ?? t("Pa faqe të përbashkët")
    const matchesGroup = `${title} ${group.clientName ?? ""} ${label}`.toLocaleLowerCase("sq").includes(search)
    const matches = matchesGroup ? group.meetings : group.meetings.filter(row => row.meeting.title.toLocaleLowerCase("sq").includes(search))
    return { key, ...group, label, title, matches, visible: matchesGroup || matches.length > 0 }
  }).filter(group => group.visible).sort((a, b) =>
    Number(!a.label) - Number(!b.label) || a.label.localeCompare(b.label, "sq")
    || Number(!a.page) - Number(!b.page) || a.title.localeCompare(b.title, "sq"))
  const editingRow = rows.find((row) => row.meeting.id === editor?.meetingId)
  const canSaveEdit = Boolean((editor?.kind === "client" ? newClientName : newPageTitle).trim())

  const openEditor = (row: MeetingOverviewRow | null, kind: "client" | "page", trigger: HTMLElement) => {
    editorTrigger.current = trigger
    setNewClientName("")
    setNewPageTitle("")
    setNewPageClientId(clientFilter === NO_CLIENT ? "" : clientFilter)
    setEditError("")
    setEditor({ kind, meetingId: row?.meeting.id })
  }

  const saveClient = async (meetingId: string, selection: MeetingClientSelection | null) => {
    const response = await apiFetch(`/meeting-notes/meetings/${meetingId}/client`, {
      method: "PATCH", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ client_id: selection?.id ?? null, client_name: selection?.name.trim() || null }),
    })
    if (!response.ok) throw new Error(await readError(response, t("Klienti nuk u ruajt.")))
    const { client_id, client_name } = await response.json() as { client_id: string | null; client_name: string | null }
    setRows((current) => current.map((row) => row.meeting.id === meetingId
      ? { ...row, meeting: { ...row.meeting, client_id, client_name } } : row))
    if (client_id && client_name) setClientOptions((current) => current.some((client) => client.id === client_id)
      ? current : [...current, { id: client_id, name: client_name }])
    toast.success(t("Klienti u ruajt."))
  }

  const savePage = async (row: MeetingOverviewRow, selection: { title: string } | { page_id: string | null }) => {
    const response = await apiFetch(`/meeting-notes/meetings/${row.meeting.id}/page`, {
      method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify(selection),
    })
    if (!response.ok) throw new Error(await readError(response, t("Ndryshimi nuk u ruajt.")))
    const saved = await response.json() as MeetingNotePage | null
    setRows((current) => current.map((item) => item.meeting.id === row.meeting.id
      ? { ...item, note_page_id: saved?.id ?? null } : item))
    if (saved) setPages((current) => current.some((page) => page.id === saved.id) ? current : [
      ...current, { ...saved, client_name: row.meeting.client_name ?? null },
    ])
    toast.success(t(saved ? "Faqja u lidh." : "Faqja u shkëput."))
  }

  const saveRow = async (meetingId: string, save: () => Promise<void>) => {
    setSavingRows((current) => new Set(current).add(meetingId))
    try { await save() }
    catch (error) { toast.error(t(error instanceof Error ? error.message : String(error))) }
    finally {
      setSavingRows((current) => {
        const next = new Set(current)
        next.delete(meetingId)
        return next
      })
    }
  }

  const changeClient = (row: MeetingOverviewRow, event: React.ChangeEvent<HTMLSelectElement>) => {
    const value = event.currentTarget.value
    if (value === "new") return openEditor(row, "client", event.currentTarget)
    const option = dropdownClients.find(([id]) => id === value)
    if (value && !option) return
    void saveRow(row.meeting.id, () => saveClient(row.meeting.id, option ? { id: option[0], name: option[1] } : null))
  }

  const changePage = (row: MeetingOverviewRow, event: React.ChangeEvent<HTMLSelectElement>) => {
    const value = event.currentTarget.value
    if (value === "new") return openEditor(row, "page", event.currentTarget)
    void saveRow(row.meeting.id, () => savePage(row, { page_id: value || null }))
  }

  const saveEdit = async (event: React.FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    if (!editor || (editor.meetingId && !editingRow) || savingEdit || !canSaveEdit) return
    setSavingEdit(true)
    setEditError("")
    try {
      if (editingRow && editor.kind === "client") {
        await saveClient(editingRow.meeting.id, { id: null, name: newClientName })
      } else if (editingRow) {
        await savePage(editingRow, { title: newPageTitle.trim() })
      } else if (editor.kind === "client") {
        const response = await apiFetch("/meeting-notes/clients", {
          method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ name: newClientName.trim() }),
        })
        if (!response.ok) throw new Error(await readError(response, "Klienti nuk u ruajt."))
        const client = await response.json() as { id: string; name: string }
        setClientOptions(current => current.some(item => item.id === client.id) ? current : [...current, client])
        setClientFilter(client.id)
        setPageFilter("")
        setQuery("")
        toast.success("Klienti u ruajt.")
      } else {
        const response = await apiFetch("/meeting-notes/pages", {
          method: "POST", headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ title: newPageTitle.trim(), client_id: newPageClientId || null }),
        })
        if (!response.ok) throw new Error(await readError(response, "Faqja nuk u ruajt."))
        const page = await response.json() as MeetingNotePage
        setPages(current => [...current, page])
        setClientFilter(page.client_id || NO_CLIENT)
        setPageFilter(page.id)
        setQuery("")
        toast.success("Faqja u krijua.")
      }
      setEditor(null)
    } catch (error) { setEditError(error instanceof Error ? error.message : String(error)) }
    finally { setSavingEdit(false) }
  }

  const renderMeetingRows = (visible: MeetingOverviewRow[]) => {
    const ordered = sortMeetingOverviewRows(visible, today, "chronological")
    return <div className="mt-2 overflow-x-auto rounded-md border border-slate-600 bg-white">
      <table className="w-full min-w-[1480px] border-collapse text-sm">
        <thead><tr>
          <th className={`${th} w-10`}>{t("NR")}</th><th className={th}>{t("TAKIMI")}</th>
          <th className={`${th} w-44`}>{t("DATA / ORA")}</th>
          <th className={`${th} w-60 min-w-56`}>{t("REGJISTRIMI")}</th>
          <th className={`${th} w-40`}>{t("PJESËMARRËSIT")}</th>
          <th className={`${th} w-28`}>{t("SHËNIME TË HAPURA")}</th>
          <th className={`${th} w-20`}>{t("LLOJI")}</th>
          <th className={`${th} w-28`}>{t("KLIENTI")}</th><th className={`${th} w-40`}>{t("FAQJA E SHËNIMEVE")}</th>
          <th className={`${th} w-32`}>{t("E RADHËS")}</th><th className={`${th} w-[210px]`}>{t("DETYRAT")}</th>
        </tr></thead>
        <tbody>{ordered.map(({ row, section }, index) => {
          const client = row.meeting.client_name
          const linkedPage = pagesById.get(row.note_page_id ?? "")
          const protocolHref = meetingProtocolHref(row.meeting.id, row.note_page_id)
          const clientPages = pages.filter((page) => page.client_id === (row.meeting.client_id ?? null))
          const savingRow = savingRows.has(row.meeting.id)
          const isToday = row.next_session === today
          const participants = [...new Set(row.meeting.participant_ids || [])]
          const startsSection = section === "undated" && ordered[index - 1]?.section !== section
          return <React.Fragment key={row.meeting.id}>
          {startsSection && <tr>
            <td colSpan={11} className="border border-slate-600 bg-slate-100 px-2 py-2 font-semibold">
              {t("Takimet pa datë")}
            </td>
          </tr>}
          <tr className={isToday ? "bg-slate-50" : undefined}>
            <td className={`${td} font-bold text-muted-foreground`}>{index + 1}</td>
            <td className={td}>
              <MeetingBlockBadge show={hasOutlookBlockCategory(row.meeting.calendar_categories)} />
              <Link href={protocolHref} className="font-semibold underline underline-offset-[3px]">{row.meeting.title}</Link>
              <div className="mt-0.5 text-xs text-muted-foreground">{frequency(row)}</div>
            </td>
            <td className={`${td} whitespace-nowrap tabular-nums`}>{meetingOverviewDateTime(row)}</td>
            <td className={td}><div className="grid max-w-[15rem] grid-cols-[minmax(0,1fr)_auto] items-start gap-1.5">
              <div className="min-w-0 self-center">
                <MeetingRecordings recordings={row.recordings} english={row.kind === "EXTERNAL"} />
              </div>
              <Button type="button" size="icon-sm" variant="ghost" onClick={() => setLinkMeeting(row)}
                aria-label={`${t("Lidh regjistrim")} · ${row.meeting.title} · ${meetingOverviewDateTime(row)}`}
                title={t("Lidh regjistrim")} className="size-6 text-slate-600 focus-visible:ring-2 focus-visible:ring-slate-500">
                <ArrowRight aria-hidden="true" className="size-4" />
              </Button>
            </div></td>
            <td className={td}>{row.meeting.all_participants || participants.length ? <span title={participants.map((id) => userName(users, id)).join(", ")}>
              {row.meeting.all_participants ? "ALL" : participants.map((id) => userInitials(users, id)).join(", ")}
            </span> : <span className="text-neutral-400">—</span>}</td>
            <td className={`${td} text-center tabular-nums`}><Link href={protocolHref} aria-label={`${t("SHËNIME TË HAPURA")}: ${row.counts.open_notes}`} className="underline underline-offset-2">{row.counts.open_notes}</Link></td>
            <td className={td}>{KIND_LABEL[row.kind]}</td>
            <td className={td}>
              <select aria-label={`${t("Klienti")} · ${row.meeting.title}`} value={row.meeting.client_id ?? (client ? "legacy" : "")}
                title={row.note_page_id ? t("Shkëpute takimin nga faqja e shënimeve para se të ndryshosh klientin.") : client || t("Zgjidh klientin")}
                disabled={!!row.note_page_id || savingRow}
                className="h-8 w-full rounded-md border bg-background px-1 text-xs disabled:opacity-80"
                onFocus={() => { if (clientOptionsError) void loadClients() }}
                onChange={(event) => void changeClient(row, event)}>
                <option value="">{t("Pa klient")}</option>
                {client && !row.meeting.client_id && <option value="legacy" disabled>{meetingClientLabel(client)}</option>}
                {dropdownClients.map(([id, name]) => <option key={id} value={id} title={name}>{meetingClientLabel(name)}</option>)}
                <option value="new">{t("+ Shto klient të ri")}</option>
              </select>
            </td>
            <td className={td}><div className="grid gap-0.5">
              <select aria-label={`${t("Faqja e përbashkët e shënimeve")} · ${row.meeting.title}`}
                title={linkedPage?.title || t("Faqja e përbashkët e shënimeve")} value={row.note_page_id ?? ""}
                className="h-8 w-full rounded-md border bg-background px-1 text-xs disabled:opacity-80" disabled={savingRow}
                onChange={(event) => changePage(row, event)}>
                <option value="">{t("Pa faqe të përbashkët")}</option>
                {row.note_page_id && !clientPages.some((page) => page.id === row.note_page_id)
                  && <option value={row.note_page_id} disabled>{linkedPage?.title ?? t("Faqja e lidhur")}</option>}
                {clientPages.map((page) => <option key={page.id} value={page.id}>{page.title}</option>)}
                <option value="new">{t("+ Krijo faqe")}</option>
              </select>
              {row.note_page_id && <Link href={`/meetings/pages/${row.note_page_id}`} className="justify-self-start text-xs underline underline-offset-2">{t("Hap faqen")}</Link>}
            </div></td>
            <td className={`${td} font-semibold tabular-nums`}>{isRecurringOverviewMeeting(row) ? isToday ? row.kind === "EXTERNAL" ? "Today" : "Sot" : dmy(row.next_session) : <span className="font-normal text-neutral-400">—</span>}</td>
            <td className="border border-slate-600 p-2 align-bottom"><div className="flex gap-1">
              <span title="TODO"><CountChip value={row.counts.TODO} color="bg-pink-200" /></span>
              <span title="IN PROGRESS"><CountChip value={row.counts.IN_PROGRESS} color="bg-yellow-200" /></span>
              <span title={row.kind === "EXTERNAL" ? "WAITING" : "WFE / WFC INT"}><CountChip value={row.counts.WAITING} color="bg-[#E2C15B] text-[#4F3A00]" /></span>
              <span title="DONE"><CountChip value={row.counts.DONE} color="bg-green-200" alwaysColored /></span>
            </div></td>
          </tr>
          </React.Fragment>
        })}</tbody>
      </table>
      {!visible.length && <p className="p-4 text-center text-sm text-muted-foreground">{t("Nuk ka takime për këtë filtër.")}</p>}
    </div>
  }

  const renderMeetingPicker = (page: MeetingNotePage, below = false) =>
    <PageMeetingPicker page={page} today={today} rows={includedRows} pagesById={pagesById} suggestedPages={suggestedPages}
      triggerLabel={below ? "Lidh takime të tjera" : undefined} onLinked={(ids) => {
        applyPageLinks(page, ids)
        setQuery("")
        setExpanded(current => new Set(current).add(page.id))
      }} />

  return <div className="w-full min-w-0 space-y-4">
    <div className="flex flex-wrap items-center gap-4">
      <h1 className="text-2xl font-semibold">Protokolli i takimeve</h1>
      <div className="flex flex-wrap gap-2">
        <Button type="button" variant="outline" onClick={event => openEditor(null, "client", event.currentTarget)}>+ Klient</Button>
        <Button type="button" variant="outline" onClick={event => openEditor(null, "page", event.currentTarget)}>+ Faqe</Button>
        <Button asChild><Link href="/meeting-scheduler">+ Takim i ri</Link></Button>
      </div>
    </div>
    <div className="flex flex-wrap items-end gap-3">
      <label className="grid gap-1 text-xs font-medium">
        Klienti
        <select aria-label="Filtro sipas klientit" value={clientFilter} onChange={(event) => {
          setClientFilter(event.target.value)
          setPageFilter("")
        }} className="h-9 min-w-40 rounded-md border bg-background px-3 text-sm">
          <option value="">Të gjithë klientët</option>
          {dropdownClients.map(([id, name]) => <option key={id} value={id} title={name}>{meetingClientLabel(name)}</option>)}
          <option value={NO_CLIENT}>Pa klient</option>
        </select>
      </label>
      <label className="grid min-w-0 gap-1 text-xs font-medium">
        Faqja e protokollit
        <select aria-label="Filtro sipas faqes" value={pageFilter} onChange={(event) => setPageFilter(event.target.value)}
          className="h-9 w-72 max-w-full rounded-md border bg-background px-3 text-sm">
          <option value="">Të gjitha faqet</option>
          {filteredPages.map((page) => <option key={page.id} value={page.id}>
            {!clientFilter && page.client_name ? `${meetingClientLabel(page.client_name)} · ` : ""}{page.title}
          </option>)}
          <option value={UNLINKED}>Pa faqe të përbashkët</option>
        </select>
      </label>
      <label className="flex h-9 min-w-60 items-center gap-2 rounded-md border px-3">
        <Search className="size-4 text-muted-foreground" aria-hidden="true" />
        <input type="search" aria-label="Kërko takim, klient ose faqe" placeholder="Kërko takim, klient ose faqe…"
          value={query} onChange={(event) => setQuery(event.target.value)} className="min-w-0 flex-1 bg-transparent text-sm outline-none" />
      </label>
    </div>
    {pagesError && <p role="alert" className="text-sm text-destructive">{pagesError}</p>}
    {clientOptionsError && <p role="alert" className="text-sm text-destructive">{clientOptionsError}</p>}
    {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    {automaticLinkError && <p role="status" className="text-sm text-muted-foreground">
      Disa përputhje automatike nuk u ruajtën. Mund t’i lidhësh te “Zgjidh takimet”.
    </p>}
    {loading || pagesLoading ? <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>
      : !pagesError && <div className="rounded-md border">
        <table className="w-full table-fixed border-collapse text-sm">
          <thead className="bg-muted/50 text-left">
            <tr><th scope="col" className="w-[18%] px-3 py-2">Klienti</th>
              <th scope="col" className="w-[42%] px-3 py-2">Faqja e protokollit</th>
              <th scope="col" className="px-3 py-2">Takimet</th></tr>
          </thead>
          <tbody>
            {visibleGroups.map(({ key, page, label, clientName, title, meetings, matches }) => <React.Fragment key={key}>
              <tr className="border-t align-top">
              <td title={clientName ?? undefined} className="break-words px-3 py-3 font-medium">{label || "Pa klient"}</td>
              <td className="break-words px-3 py-3">
                {page ? <Link href={`/meetings/pages/${page.id}`} className="font-semibold underline underline-offset-4">{title}</Link>
                  : <span className="text-muted-foreground">{title}</span>}
              </td>
              <td className="px-3 py-2">
                <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                  {matches.length ? <Button type="button" size="sm" variant="ghost" aria-expanded={expanded.has(key)}
                    onClick={() => setExpanded(current => {
                      const next = new Set(current)
                      if (next.has(key)) next.delete(key)
                      else next.add(key)
                      return next
                    })}>
                    {matches.length === meetings.length ? meetings.length : `${matches.length} / ${meetings.length}`} takime
                    <ChevronDown aria-hidden="true" className={expanded.has(key) ? "rotate-180" : ""} />
                  </Button> : <span className="py-1.5 text-muted-foreground">{meetings.length} takime</span>}
                  {page && renderMeetingPicker(page)}
                </div>
              </td>
              </tr>
              {expanded.has(key) && matches.length > 0 && <tr><td colSpan={3} className="bg-muted/20 px-3 pb-3">
                <ul className="divide-y rounded-md border bg-background">
                  {sortMeetingOverviewRows(matches, today, "chronological").map(({ row }) => <li key={row.meeting.id}
                    className="grid min-w-0 gap-1 px-3 py-2 text-sm sm:grid-cols-[9rem_minmax(0,1fr)_minmax(0,18rem)] sm:items-center sm:gap-3">
                    <span className="tabular-nums">{meetingOverviewDateTime(row)}</span>
                    <Link href={meetingProtocolHref(row.meeting.id, row.note_page_id)} className="break-words underline underline-offset-2">{row.meeting.title}</Link>
                    <div className="min-w-0"><MeetingRecordings recordings={row.recordings} english={row.kind === "EXTERNAL"} /></div>
                  </li>)}
                </ul>
                <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
                  {page && renderMeetingPicker(page, true)}
                </div>
                <details className="mt-2">
                  <summary className="cursor-pointer text-sm text-muted-foreground">Cilësimet e takimeve</summary>
                  {renderMeetingRows(matches)}
                  <div className="mt-2"><StatusLegend withNotes={false} english={false} /></div>
                </details>
              </td></tr>}
            </React.Fragment>)}
          </tbody>
        </table>
        {!visibleGroups.length && <p className="p-4 text-center text-sm text-muted-foreground">Nuk ka faqe ose takime për këtë filtër.</p>}
      </div>}
    {linkMeeting && <LinkRecordingDialog meetingId={linkMeeting.meeting.id} meetingTitle={linkMeeting.meeting.title}
      occurrence={occurrenceDateTime(linkMeeting)} english={linkMeeting.kind === "EXTERNAL"}
      onClose={() => setLinkMeeting(null)} onLinked={recording => {
        const occurrenceDate = recording.occurrence_date ?? isoDate(new Date(recording.recording_started_at))
        setRows(current => current.map(row => row.meeting.id === recording.meeting_id
          ? { ...row, recordings: [
            { ...recording, occurrence_date: occurrenceDate },
            ...(row.recordings ?? []).filter(item => item.id !== recording.id),
          ].sort((a, b) => b.occurrence_date.localeCompare(a.occurrence_date)
            || Date.parse(b.recording_started_at) - Date.parse(a.recording_started_at) || a.id.localeCompare(b.id)) }
          : row.recordings?.some(item => item.id === recording.id)
            ? { ...row, recordings: row.recordings.filter(item => item.id !== recording.id) } : row))
        setLinkMeeting(null)
        toast.success(t("Regjistrimi u lidh me takimin."))
      }} />}
    <Dialog open={!!editor} onOpenChange={(open) => { if (!open && !savingEdit) setEditor(null) }}>
      <DialogContent onCloseAutoFocus={(event) => {
        event.preventDefault()
        editorTrigger.current?.focus()
      }}>
        {editor && (!editor.meetingId || editingRow) && <form className="space-y-4" onSubmit={(event) => void saveEdit(event)}>
          <DialogHeader>
            <DialogTitle>{t(editor.kind === "client" ? "+ Shto klient të ri" : "+ Krijo faqe")}</DialogTitle>
            <DialogDescription>{editingRow ? `${editingRow.meeting.title}${editor.kind === "page" ? ` · ${editingRow.meeting.client_name || t("Pa klient")}` : ""}`
              : editor.kind === "client" ? "Klienti shfaqet në filtrin e protokollit." : "Takimet mund t’i lidhësh pasi të krijosh faqen."}</DialogDescription>
          </DialogHeader>
          {editor.kind === "page" && !editingRow && <label className="grid gap-1 text-sm font-medium">
            Klienti i faqes
            <select aria-label="Klienti i faqes" value={newPageClientId} disabled={savingEdit} onChange={event => setNewPageClientId(event.target.value)}
              className="h-9 rounded-md border bg-background px-3">
              <option value="">Pa klient</option>
              {dropdownClients.map(([id, name]) => <option key={id} value={id}>{meetingClientLabel(name)}</option>)}
            </select>
          </label>}
          {editor.kind === "client" ? <Input aria-label={t("Emri i klientit të ri")} placeholder={t("Emri i klientit të ri")}
            maxLength={200} value={newClientName} disabled={savingEdit} onChange={(event) => setNewClientName(event.target.value)} />
            : <Input aria-label={t("Emri i faqes")} placeholder={t("Emri i faqes")} maxLength={200}
              value={newPageTitle} disabled={savingEdit} onChange={(event) => setNewPageTitle(event.target.value)} />}
          {editError && <p role="alert" className="text-sm text-destructive">{t(editError)}</p>}
          <DialogFooter>
            <Button type="button" variant="outline" disabled={savingEdit} onClick={() => setEditor(null)}>{t("Anulo")}</Button>
            <Button type="submit" disabled={savingEdit || !canSaveEdit}>{t(savingEdit ? "Duke ruajtur…" : "Ruaj")}</Button>
          </DialogFooter>
        </form>}
      </DialogContent>
    </Dialog>
  </div>
}
