"use client"

import { meetingTranslator } from "@/lib/meeting-notes-language"

import * as React from "react"
import Link from "next/link"
import { ArrowRight, Check, Search } from "lucide-react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { dmy, isoDate, KIND_LABEL, readError, userInitials, userName, type MeetingKind, type MeetingNotePage, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { isIncludedOverviewMeeting, isOptionalOverviewMeeting } from "@/lib/meeting-notes-overview"
import { hasOutlookBlockCategory } from "@/lib/meeting-tone"
import { MeetingBlockBadge } from "@/components/meeting-block-badge"
import { meetingClientLabel } from "@/lib/meeting-client-label"
import { occurrenceDateTime, isRecurringOverviewMeeting, meetingOverviewDateTime, sortMeetingOverviewRows } from "@/lib/meeting-overview-columns"
import { RECORDING_STATUS, recordingKindLabel } from "@/lib/recording-types"
import { useUsersMap } from "@/components/meeting-notes/use-lookups"
import { LinkRecordingDialog } from "@/components/meeting-recordings/link-recording-dialog"
import type { MeetingClientSelection } from "@/components/meeting-notes/client-picker"
import { StatusLegend } from "@/components/meeting-notes/status-legend"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

type Tab = "ALL" | MeetingKind
const TABS: [Tab, string][] = [["ALL", "Të gjitha"], ["EXTERNAL", "Eksterne"], ["INTERNAL", "Interne"], ["TRAINING", "Trajnime"]]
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
  const [tab, setTab] = React.useState<Tab>("ALL")
  const [query, setQuery] = React.useState("")
  const [clientFilter, setClientFilter] = React.useState("")
  const [editor, setEditor] = React.useState<{ kind: "client" | "page"; meetingId: string } | null>(null)
  const [linkMeeting, setLinkMeeting] = React.useState<MeetingOverviewRow | null>(null)
  const [clientOptions, setClientOptions] = React.useState<{ id: string; name: string }[]>([])
  const [clientOptionsError, setClientOptionsError] = React.useState("")
  const [newClientName, setNewClientName] = React.useState("")
  const [savingRows, setSavingRows] = React.useState<Set<string>>(new Set())
  const [newPageTitle, setNewPageTitle] = React.useState("")
  const [savingEdit, setSavingEdit] = React.useState(false)
  const [editError, setEditError] = React.useState("")
  const editorTrigger = React.useRef<HTMLElement | null>(null)
  const t = meetingTranslator(tab === "EXTERNAL")
  const today = isoDate(new Date())

  const loadClients = React.useCallback(async (signal?: AbortSignal) => {
    try {
      const response = await apiFetch("/meeting-notes/clients", { cache: "no-store", signal })
      if (!response.ok) throw new Error()
      const clients = await response.json() as { id: string; name: string }[]
      if (!signal?.aborted) { setClientOptions(clients); setClientOptionsError("") }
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
    void apiFetch("/meeting-notes/overview?include_recordings=true", { cache: "no-store" }).then(async (response) => {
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
    return () => { active = false }
  }, [apiFetch])

  const search = query.trim().toLocaleLowerCase("sq")
  const includedRows = rows.filter((row) => isIncludedOverviewMeeting(row.meeting))
  const scopedRows = includedRows.filter((row) => !isOptionalOverviewMeeting(row.meeting))
  const pagesById = new Map(pages.map((page) => [page.id, page]))
  const clientEntries = [...includedRows.map((row) => row.meeting), ...pages]
  const clients = [...new Map(clientEntries.filter((row) => row.client_id && row.client_name)
    .map((row) => [row.client_id!, row.client_name!] as const)).entries()]
    .sort((a, b) => meetingClientLabel(a[1]).localeCompare(meetingClientLabel(b[1]), "sq") || a[1].localeCompare(b[1], "sq"))
  const dropdownClients = [...new Map([...clients, ...clientOptions.map(({ id, name }) => [id, name] as const)]).entries()]
    .sort((a, b) => meetingClientLabel(a[1]).localeCompare(meetingClientLabel(b[1]), "sq") || a[1].localeCompare(b[1], "sq"))
  const clientRows = clientFilter ? scopedRows.filter((row) => row.meeting.client_id === clientFilter) : scopedRows
  const visible = clientRows.filter((row) => {
    if (tab !== "ALL" && row.kind !== tab) return false
    if (!search) return true
    const client = row.meeting.client_name || ""
    const pageTitle = pagesById.get(row.note_page_id ?? "")?.title ?? ""
    return `${row.meeting.title} ${client} ${meetingClientLabel(client)} ${pageTitle}`.toLocaleLowerCase("sq").includes(search)
  })
  const ordered = sortMeetingOverviewRows(visible, today)
  const count = (key: Tab) => clientRows.filter((row) => key === "ALL" || row.kind === key).length
  const visiblePages = pages.filter((page) => (!clientFilter || page.client_id === clientFilter)
    && (!search || `${page.title} ${page.client_name ?? ""}`.toLocaleLowerCase("sq").includes(search)))
  const editingRow = rows.find((row) => row.meeting.id === editor?.meetingId)
  const canSaveEdit = Boolean((editor?.kind === "client" ? newClientName : newPageTitle).trim())

  const openEditor = (row: MeetingOverviewRow, kind: "client" | "page", trigger: HTMLElement) => {
    editorTrigger.current = trigger
    setNewClientName("")
    setNewPageTitle("")
    setEditError("")
    setEditor({ kind, meetingId: row.meeting.id })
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
    if (!editor || !editingRow || savingEdit || !canSaveEdit) return
    setSavingEdit(true)
    setEditError("")
    try {
      if (editor.kind === "client") {
        await saveClient(editor.meetingId, { id: null, name: newClientName })
      } else {
        await savePage(editingRow, { title: newPageTitle.trim() })
      }
      setEditor(null)
    } catch (error) { setEditError(error instanceof Error ? error.message : String(error)) }
    finally { setSavingEdit(false) }
  }

  return <div className="w-full min-w-0 space-y-4">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">{t("Protokolli i takimeve")}</h1>
      <Button asChild><Link href="/meeting-scheduler">{t("+ Takim i ri")}</Link></Button>
    </div>

    <div className="flex flex-wrap items-center gap-3">
      <div role="tablist" aria-label={t("Lloji i takimit")} className="grid w-96 max-w-full shrink-0 grid-cols-4 gap-0.5 rounded-xl bg-muted p-[3px]">
        {TABS.map(([key, label]) => <button key={key} type="button" role="tab" aria-selected={tab === key} onClick={() => setTab(key)}
          className={`h-[30px] rounded-[9px] px-2 text-sm font-medium whitespace-nowrap ${tab === key ? "bg-white text-foreground shadow-sm" : "text-neutral-600"}`}>
          {t(label)} <span className="text-muted-foreground">{count(key)}</span>
        </button>)}
      </div>
      <label className="flex h-9 min-w-[240px] items-center gap-2 rounded-md border px-3">
        <Search className="size-4 text-muted-foreground" aria-hidden="true" />
        <input type="search" aria-label={t("Kërko takim, klient ose faqe")} placeholder={t("Kërko takim, klient ose faqe…")} value={query} onChange={(e) => setQuery(e.target.value)} className="min-w-0 flex-1 bg-transparent text-sm outline-none" />
      </label>
    </div>

    <div className="flex flex-wrap items-center gap-3">
    <label className="flex items-center gap-2 text-sm">
      {t("Klienti")}
      <select aria-label={t("Filtro sipas klientit")} title={clients.find(([id]) => id === clientFilter)?.[1] || t("Të gjithë klientët")} value={clientFilter} onChange={(event) => setClientFilter(event.target.value)} className="h-9 min-w-52 rounded-md border bg-background px-3">
        <option value="">{t("Të gjithë klientët")}</option>
        {clients.map(([id, name]) => <option key={id} value={id} title={name}>{meetingClientLabel(name)}</option>)}
      </select>
    </label>
    </div>

    {pagesError && <p role="alert" className="text-sm text-destructive">{pagesError}</p>}
    {clientOptionsError && <p role="alert" className="text-sm text-destructive">{t(clientOptionsError)}</p>}
    {!!visiblePages.length && <section aria-label={tab === "EXTERNAL" ? "Shared notes pages" : "Faqet e shënimeve"}>
      <h2 className="mb-2 text-sm font-semibold">{tab === "EXTERNAL" ? "Shared notes pages" : "Faqet e shënimeve"}</h2>
      <ul className="flex flex-wrap gap-2">
        {visiblePages.map((page) => <li key={page.id}>
          <Link href={`/meetings/pages/${page.id}`} className="inline-flex items-center gap-2 rounded-md border px-3 py-1.5 text-sm hover:bg-muted">
            {page.client_name && <span className="text-muted-foreground">{meetingClientLabel(page.client_name)}</span>}
            <span className="font-medium">{page.title}</span>
          </Link>
        </li>)}
      </ul>
    </section>}

    {error && <p role="alert" className="text-sm text-destructive">{t(error)}</p>}
    {loading ? <p role="status" className="text-sm text-muted-foreground">{t("Duke ngarkuar…")}</p> : <div className="overflow-x-auto rounded-md border-2 border-slate-700 bg-white">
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
          const clientPages = pages.filter((page) => page.client_id === (row.meeting.client_id ?? null))
          const savingRow = savingRows.has(row.meeting.id)
          const isToday = row.next_session === today
          const participants = [...new Set(row.meeting.participant_ids || [])]
          const startsSection = section !== "upcoming" && ordered[index - 1]?.section !== section
          return <React.Fragment key={row.meeting.id}>
          {startsSection && <tr>
            <td colSpan={11} className="border border-slate-600 bg-slate-100 px-2 py-2 font-semibold">
              {t(section === "past" ? "Takimet e kaluara" : "Takimet pa datë")}
            </td>
          </tr>}
          <tr className={isToday ? "bg-slate-50" : undefined}>
            <td className={`${td} font-bold text-muted-foreground`}>{index + 1}</td>
            <td className={td}>
              <MeetingBlockBadge show={hasOutlookBlockCategory(row.meeting.calendar_categories)} />
              <Link href={`/meetings/${row.meeting.id}`} className="font-semibold underline underline-offset-[3px]">{row.meeting.title}</Link>
              <div className="mt-0.5 text-xs text-muted-foreground">{frequency(row)}</div>
            </td>
            <td className={`${td} whitespace-nowrap tabular-nums`}>{meetingOverviewDateTime(row)}</td>
            <td className={td}><div className="grid max-w-[15rem] grid-cols-[minmax(0,1fr)_auto] items-start gap-1.5">
              <div className="min-w-0 self-center">
                <MeetingRecordings recordings={row.recordings} english={tab === "EXTERNAL"} />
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
            <td className={`${td} text-center tabular-nums`}><Link href={`/meetings/${row.meeting.id}`} aria-label={`${t("SHËNIME TË HAPURA")}: ${row.counts.open_notes}`} className="underline underline-offset-2">{row.counts.open_notes}</Link></td>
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
    </div>}
    <StatusLegend withNotes={false} english={tab === "EXTERNAL"} />
    {linkMeeting && <LinkRecordingDialog meetingId={linkMeeting.meeting.id} meetingTitle={linkMeeting.meeting.title}
      occurrence={occurrenceDateTime(linkMeeting)} english={tab === "EXTERNAL"}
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
        {editor && editingRow && <form className="space-y-4" onSubmit={(event) => void saveEdit(event)}>
          <DialogHeader>
            <DialogTitle>{t(editor.kind === "client" ? "+ Shto klient të ri" : "+ Krijo faqe")}</DialogTitle>
            <DialogDescription>{editingRow.meeting.title}{editor.kind === "page" && ` · ${editingRow.meeting.client_name || t("Pa klient")}`}</DialogDescription>
          </DialogHeader>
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
