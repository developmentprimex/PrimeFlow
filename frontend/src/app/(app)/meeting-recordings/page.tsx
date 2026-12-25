"use client"

import { MeetingNoteForm } from "@/components/meeting-notes/meeting-note-form"

import * as React from "react"
import Link from "next/link"
import { ArrowUpRight, CircleX, Link2, Pencil, Trash2 } from "lucide-react"
import type { Department, Project } from "@/lib/types"
import { RecordingProjectOptions } from "@/components/meeting-recordings/project-options"
import { HistoryLinkCells } from "@/components/meeting-recordings/history-link-cells"
import { dmy, meetingProtocolHref } from "@/lib/meeting-notes"
import { RecorderPanel } from "@/components/meeting-recordings/recorder-panel"
import { RecoverRetainedButton } from "@/components/meeting-recordings/recover-retained-button"
import { useRecorder } from "@/components/meeting-recordings/recorder-provider"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { useAuth } from "@/lib/auth"
import { recordingJson } from "@/lib/recording-outbox"
import { RECORDING_STATUS, recordingKindLabel, recordingSize, recordingTime, type MeetingRecording } from "@/lib/recording-types"

export default function MeetingRecordingsPage() {
  const { apiFetch, user } = useAuth()
  const { savedId, saving, manifest, discard } = useRecorder()
  const [rows, setRows] = React.useState<MeetingRecording[]>([])
  const [error, setError] = React.useState("")
  const [offset, setOffset] = React.useState(0)
  const [savedUploadId, setSavedUploadId] = React.useState<string | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [deletingId, setDeletingId] = React.useState<string | null>(null)
  const [editingId, setEditingId] = React.useState<string | null>(null)
  const [editingLinkId, setEditingLinkId] = React.useState<string | null>(null)
  const [projects, setProjects] = React.useState<Project[]>([])
  const [departments, setDepartments] = React.useState<Department[]>([])
  const [editProjectId, setEditProjectId] = React.useState("")
  const [projectsError, setProjectsError] = React.useState("")
  const [editTitle, setEditTitle] = React.useState("")
  const [savingTitle, setSavingTitle] = React.useState(false)
  const [titleError, setTitleError] = React.useState("")
  React.useEffect(() => {
    let active = true
    void Promise.all([
      apiFetch("/projects").then(recordingJson) as Promise<Project[]>,
      apiFetch("/departments").then(recordingJson) as Promise<Department[]>,
    ]).then(([items, departments]) => {
      if (active) { setProjects(items); setDepartments(departments); setProjectsError("") }
    }).catch(() => { if (active) setProjectsError("Projektet nuk u ngarkuan. Rifreskoni faqen.") })
    return () => { active = false }
  }, [apiFetch])
  const canDelete = user?.role === "ADMIN"
  const load = React.useCallback(async () => {
    setLoading(true)
    try { setRows(await recordingJson(await apiFetch(`/meeting-recordings?offset=${offset}&limit=50`, { cache: "no-store" }))); setError("") }
    catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setLoading(false) }
  }, [apiFetch, offset])
  async function saveTitle(row: MeetingRecording) {
    const title = editTitle.trim()
    if (!title || savingTitle) return
    setSavingTitle(true)
    setTitleError("")
    try {
      const updated: MeetingRecording = await recordingJson(await apiFetch(`/meeting-recordings/${row.id}`, {
        method: "PATCH", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ title, project_id: editProjectId || null }),
      }))
      setRows(current => current.map(item => item.id === row.id ? updated : item))
      setEditingId(null)
    } catch { setTitleError("Titulli nuk u ruajt. Provoni përsëri.") }
    finally { setSavingTitle(false) }
  }
  async function removeRecording(row: MeetingRecording) {
    if (!canDelete) return
    if (!window.confirm(`Fshi përgjithmonë regjistrimin “${row.title}”, përfshirë skedarin në FILES? Fshirja nuk mund të zhbëhet.`)) return
    setDeletingId(row.id)
    try {
      const response = await apiFetch(`/meeting-recordings/${row.id}`, { method: "DELETE" })
      if (!response.ok) await recordingJson(response)
      setRows(current => current.filter(item => item.id !== row.id))
      await load()
    } catch (e) { setError(e instanceof Error ? e.message : String(e)) }
    finally { setDeletingId(null) }
  }
  React.useEffect(() => {
    const timer = window.setTimeout(() => { void load() }, 0)
    return () => window.clearTimeout(timer)
  }, [load, savedId, saving, savedUploadId])
  return <div className="w-full space-y-6">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">Regjistrimet e takimeve</h1>
      <Button asChild variant="outline"><Link href="/meetings">Protokolli i takimeve</Link></Button>
    </div>
    <RecorderPanel onUploadSaved={setSavedUploadId} />
    <Card><CardHeader className="flex flex-row items-center justify-between"><CardTitle>Historiku i regjistrimeve</CardTitle><Button variant="outline" disabled={loading} onClick={() => void load()}>Rifresko</Button></CardHeader>
      <CardContent className="space-y-4">
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <MeetingNoteForm targets={rows.flatMap(row => row.meeting_id && row.occurrence_date
          ? [{ meeting_id: row.meeting_id, title: row.meeting_title || row.title, date: row.occurrence_date }] : [])} />
        <div className="overflow-x-auto rounded-md border"><table aria-label="Historiku i regjistrimeve" className="w-full border-collapse text-left text-sm [&_th]:border-r [&_th]:px-3 [&_th]:py-3 [&_th:last-child]:border-r-0 [&_td]:border-r [&_td]:px-3 [&_td]:py-2 [&_td:last-child]:border-r-0"><thead className="bg-muted/70"><tr className="border-b"><th scope="col" className="w-14 text-center">Nr.</th><th scope="col">Titulli / projekti</th><th scope="col">Takimi / seanca</th><th scope="col">Klienti / faqja e shënimeve</th><th scope="col">Data / autori</th><th scope="col">Kohëzgjatja</th><th scope="col">Madhësia</th><th scope="col">Statusi</th><th scope="col">Veprimet</th></tr></thead>
          <tbody>{rows.map((row, index) => <tr key={row.id} className="border-b align-top last:border-b-0 even:bg-muted/20 hover:bg-muted/40">
            <td className="text-center tabular-nums text-muted-foreground">{offset + index + 1}</td>
            <td className="p-2">{editingId === row.id ? <form className="min-w-56 space-y-2" onSubmit={event => { event.preventDefault(); void saveTitle(row) }}>
              <Input aria-label="Titulli i regjistrimit" value={editTitle} onChange={event => setEditTitle(event.target.value)} maxLength={200} required autoFocus disabled={savingTitle} />
              <label className="block text-sm">Projekti<select aria-label="Projekti i regjistrimit" className="mt-1 h-9 w-full rounded-md border bg-background px-3 text-sm" value={editProjectId} disabled={savingTitle || !!projectsError} onChange={event => setEditProjectId(event.target.value)}>
                <option value="">Pa projekt të lidhur</option>{editProjectId && !projects.some(p => p.id === editProjectId) && <option value={editProjectId}>{row.project_title || editProjectId}</option>}<RecordingProjectOptions projects={projects} departments={departments} />
              </select></label>
              {projectsError && <p role="alert" className="text-sm text-destructive">{projectsError}</p>}
              <div className="flex gap-2"><Button size="sm" type="submit" disabled={savingTitle || !editTitle.trim()}>{savingTitle ? "Duke ruajtur…" : "Ruaj"}</Button><Button size="sm" type="button" variant="outline" disabled={savingTitle} onClick={() => setEditingId(null)}>Anulo</Button></div>
              {titleError && <p role="alert" className="text-sm text-destructive">{titleError}</p>}
            </form> : <Link className="font-medium underline" href={`/meeting-recordings/${row.id}`}>{row.title}</Link>}<p className="text-xs text-muted-foreground">{recordingKindLabel(row.mime_type, false, row.capture_source_type)}</p>{row.project_id && <p className="text-muted-foreground">Projekti: <Link className="underline" href={`/projects/${row.project_id}`}>{row.project_title || row.project_id}</Link></p>}</td>
            {editingLinkId === row.id ? <HistoryLinkCells recording={row}
              onCancel={() => setEditingLinkId(null)} onLinked={updated => {
                setRows(current => current.map(item => item.id === updated.id ? updated : item))
                setEditingLinkId(null)
              }} /> : <>
              <td>{row.meeting_id ? <>
                <Link className="font-medium underline underline-offset-2" href={meetingProtocolHref(row.meeting_id, row.meeting_note_page_id, row.occurrence_date)}>
                  {row.meeting_title || "Hap takimin"}
                </Link>
                {row.occurrence_date && <div className="text-xs tabular-nums text-muted-foreground">{dmy(row.occurrence_date)}</div>}
              </> : <span className="text-muted-foreground">Pa takim</span>}</td>
              <td>
                {row.meeting_client_name && <div>{row.meeting_client_name}</div>}
                {row.meeting_note_page_id && <Link className="text-xs font-medium underline underline-offset-2" href={`/meetings/pages/${row.meeting_note_page_id}`}>
                  {row.meeting_note_page_title || "Hap faqen"}
                </Link>}
                {!row.meeting_client_name && !row.meeting_note_page_id && <span className="text-muted-foreground">—</span>}
              </td>
            </>}
            <td className="p-2">{new Date(row.created_at).toLocaleString("sq-AL")}<p className="text-muted-foreground">{row.recorded_by_name}</p></td>
            <td className="p-2 tabular-nums">{row.duration_seconds == null ? "—" : recordingTime(row.duration_seconds)}</td><td className="p-2">{recordingSize(row.size_bytes)}</td>
            <td className="p-2">{row.media_available === false ? <span className="text-destructive">Skedari nuk është i arritshëm</span> : RECORDING_STATUS[row.status]}{row.is_partial && <p className="text-amber-700">Pjesë e rikuperuar</p>}{row.error_message && <p className="max-w-64 text-destructive">{row.error_message}</p>}</td>
            <td className="w-px align-middle">
              <div className="flex items-center gap-0.5 [&_button]:focus-visible:ring-2 [&_a]:focus-visible:ring-2">
                <Button asChild size="icon-sm" variant="ghost">
                  <Link href={`/meeting-recordings/${row.id}`} aria-label={`Hap regjistrimin · ${row.title}`} title="Hap regjistrimin">
                    <ArrowUpRight aria-hidden="true" />
                  </Link>
                </Button>
                <Button type="button" size="icon-sm" variant="ghost"
                  title={row.meeting_id ? "Ndrysho lidhjen" : "Lidh me takimin"}
                  aria-label={`${row.meeting_id ? "Ndrysho lidhjen" : "Lidh me takimin"} · ${row.title}`}
                  aria-pressed={editingLinkId === row.id} className={editingLinkId === row.id ? "bg-muted" : undefined}
                  disabled={Boolean(editingLinkId) || savingTitle || deletingId !== null} onClick={() => setEditingLinkId(row.id)}>
                  <Link2 aria-hidden="true" />
                </Button>
                <Button type="button" size="icon-sm" variant="ghost" title="Redakto regjistrimin" aria-label={`Redakto regjistrimin · ${row.title}`}
                  disabled={savingTitle || deletingId !== null}
                  onClick={() => { setEditingId(row.id); setEditTitle(row.title); setEditProjectId(row.project_id || ""); setTitleError("") }}>
                  <Pencil aria-hidden="true" />
                </Button>
                {canDelete && ["READY", "FAILED"].includes(row.status) && <Button type="button" size="icon-sm" variant="ghost"
                  className="text-destructive hover:text-destructive" title={deletingId === row.id ? "Duke fshirë…" : "Fshi regjistrimin"}
                  aria-label={`Fshi regjistrimin · ${row.title}`} disabled={deletingId !== null || row.id === manifest?.id}
                  onClick={() => void removeRecording(row)}><Trash2 aria-hidden="true" /></Button>}
                {row.created_by === user?.id && row.id !== manifest?.id && !["READY", "FAILED"].includes(row.status) &&
                  <Button type="button" size="icon-sm" variant="ghost" title="Braktis sesionin" aria-label={`Braktis sesionin · ${row.title}`}
                    disabled={saving} onClick={async () => {
                      if (!window.confirm("Braktis këtë sesion të papërfunduar? Mos e përdorni për një regjistrim aktiv në një pajisje tjetër.")) return
                      if (row.capture_source_type === "upload") {
                        try {
                          await recordingJson(await apiFetch(`/meeting-recordings/${row.id}/fail`, { method: "POST" }))
                        } catch (e) {
                          setError(e instanceof Error ? e.message : String(e))
                          return
                        }
                      } else await discard(row.id)
                      await load()
                    }}><CircleX aria-hidden="true" /></Button>}
              </div>
              <RecoverRetainedButton recording={row} />
            </td>
          </tr>)}</tbody>
        </table></div>
        {!rows.length && !loading && !error && <p className="py-4 text-center text-sm text-muted-foreground">Nuk ka regjistrime ende.</p>}
        {loading && <p role="status" className="text-sm">Duke ngarkuar…</p>}
        <div className="flex gap-2"><Button variant="outline" disabled={loading || offset === 0} onClick={() => setOffset(n => Math.max(0, n - 50))}>Mbrapa</Button><Button variant="outline" disabled={loading || rows.length < 50} onClick={() => setOffset(n => n + 50)}>Tjetër</Button></div>
      </CardContent>
    </Card>
  </div>
}
