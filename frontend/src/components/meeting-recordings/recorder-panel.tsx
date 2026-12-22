"use client"

import * as React from "react"
import Link from "next/link"
import { ChevronDown, Mic, MicOff, Monitor, Pause, Play, Square, Upload, Video } from "lucide-react"
import { useAuth } from "@/lib/auth"
import type { Department, Meeting, Project } from "@/lib/types"
import { dmy, isoDate, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { recordingJson } from "@/lib/recording-outbox"
import { RecordingProjectOptions } from "./project-options"
import { RecordingMeetingOptions } from "./meeting-options"
import { recordingSize, recordingTime } from "@/lib/recording-types"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Command, CommandInput, CommandItem, CommandList } from "@/components/ui/command"
import { useRecorder } from "./recorder-provider"
import { RecordingSessionFields, useRecordingSession } from "./session-fields"
import { VideoUploadControls } from "./video-upload-controls"

export function RecorderPanel({ onUploadSaved }: { onUploadSaved: (id: string) => void }) {
  const recorder = useRecorder()
  const { apiFetch } = useAuth()
  const [customTitle, setCustomTitle] = React.useState<string | null>(null)
  const [uploadTitle, setUploadTitle] = React.useState("")
  const [upload, setUpload] = React.useState(false)
  const [now, setNow] = React.useState(() => new Date())
  const today = isoDate(now)
  const [todayRows, setTodayRows] = React.useState<MeetingOverviewRow[]>([])
  const [description, setDescription] = React.useState("")
  const [projectId, setProjectId] = React.useState("")
  const [projects, setProjects] = React.useState<Project[]>([])
  const [departments, setDepartments] = React.useState<Department[]>([])
  const [projectError, setProjectError] = React.useState("")
  const [meetingId, setMeetingId] = React.useState("")
  const [sessionDay, setSessionDay] = React.useState("")
  const [clientFilter, setClientFilter] = React.useState<string | null>(null)
  const [clients, setClients] = React.useState<{ id: string; name: string }[]>([])
  const session = useRecordingSession(meetingId, sessionDay)
  const [meetings, setMeetings] = React.useState<Meeting[]>([])
  const selectedMeeting = session.detail?.meeting ?? meetings.find(item => item.id === meetingId)
  const title = customTitle ?? selectedMeeting?.title.slice(0, 200) ?? (upload && uploadTitle ? uploadTitle : "Regjistrim i ri")
  const [meetingError, setMeetingError] = React.useState("")
  const [meetingSearch, setMeetingSearch] = React.useState("")
  const [meetingOpen, setMeetingOpen] = React.useState(false)
  const meetingPickerRef = React.useRef<HTMLDivElement>(null)
  const meetingTriggerRef = React.useRef<HTMLButtonElement>(null)
  React.useEffect(() => {
    if (!meetingOpen) return
    const closeOutside = (event: PointerEvent) => {
      if (!meetingPickerRef.current?.contains(event.target as Node)) setMeetingOpen(false)
    }
    document.addEventListener("pointerdown", closeOutside)
    return () => document.removeEventListener("pointerdown", closeOutside)
  }, [meetingOpen])
  const [devices, setDevices] = React.useState<MediaDeviceInfo[]>([])
  const [device, setDevice] = React.useState("default")
  const [source, setSource] = React.useState("monitor")
  const [mode, setMode] = React.useState<"screen" | "audio">("screen")
  const [isIPhone, setIsIPhone] = React.useState(false)
  const [screenAvailable, setScreenAvailable] = React.useState(true)
  const [consent, setConsent] = React.useState(true)
  const [uploadConsent, setUploadConsent] = React.useState(false)
  const [uploadActive, setUploadActive] = React.useState(false)
  React.useEffect(() => {
    const params = new URLSearchParams(window.location.search)
    const timer = window.setTimeout(() => {
      const supported = typeof navigator.mediaDevices?.getDisplayMedia === "function"
      const iPhone = /iPhone|iPod/i.test(navigator.userAgent)
      setIsIPhone(iPhone)
      setScreenAvailable(supported)
      if (iPhone || !supported || navigator.maxTouchPoints > 0 && window.matchMedia("(pointer: coarse)").matches) setMode("audio")
      if (params.get("project_id")) setProjectId(params.get("project_id")!)
      if (params.get("meeting_id")) setMeetingId(params.get("meeting_id")!)
      if (params.get("date")) setSessionDay(params.get("date")!)
      if (params.get("upload") === "1") setUpload(true)
      if (!params.get("meeting_id") && params.get("title")) setCustomTitle(params.get("title")!.slice(0, 200))
    }, 0)
    void navigator.mediaDevices?.enumerateDevices().then(all => setDevices(all.filter(d => d.kind === "audioinput"))).catch(() => {})
    return () => window.clearTimeout(timer)
  }, [])
  React.useEffect(() => {
    if (recorder.state === "prepared") void navigator.mediaDevices.enumerateDevices().then(all => setDevices(all.filter(d => d.kind === "audioinput"))).catch(() => {})
  }, [recorder.state])
  React.useEffect(() => {
    let active = true
    void apiFetch(`/meeting-notes/overview?recording_date=${today}`, { cache: "no-store" }).then(recordingJson)
      .then((rows: MeetingOverviewRow[]) => {
        if (active) setTodayRows(rows.filter(row => row.recording_day?.date === today))
      }).catch(() => { if (active) setTodayRows([]) })
    return () => { active = false }
  }, [apiFetch, today])
  React.useEffect(() => {
    let active = true
    void apiFetch("/meetings?include_all_departments=true").then(recordingJson).then((all: Meeting[]) => {
      if (active) { setMeetings(all); setMeetingError("") }
    }).catch(() => { if (active) setMeetingError("Takimet nuk u ngarkuan. Rifreskoni faqen.") })
    return () => { active = false }
  }, [apiFetch])
  React.useEffect(() => {
    let active = true
    void apiFetch("/meeting-notes/clients").then(recordingJson)
      .then((items: { id: string; name: string }[]) => { if (active) setClients(items) })
      .catch(() => {})
    return () => { active = false }
  }, [apiFetch])
  React.useEffect(() => {
    let active = true
    void Promise.all([
      apiFetch("/projects").then(recordingJson) as Promise<Project[]>,
      apiFetch("/departments").then(recordingJson) as Promise<Department[]>,
    ]).then(([items, departments]) => {
      if (active) { setProjects(items); setDepartments(departments); setProjectError("") }
    }).catch(() => { if (active) setProjectError("Projektet nuk u ngarkuan. Rifreskoni faqen.") })
    return () => { active = false }
  }, [apiFetch])
  const active = ["recording", "paused", "stopping"].includes(recorder.state)
  const audioCapture = recorder.info.source === "microphone"
  const microphoneOn = recorder.inputs.microphone === "on"
  const captureLocked = active || recorder.busy || recorder.saving || recorder.state === "selecting" || !!recorder.manifest
  const locked = captureLocked || uploadActive
  const percent = recorder.manifest?.bytes ? Math.floor(recorder.manifest.uploadedBytes / recorder.manifest.bytes * 100) : 0
  const normalizeSearch = (value: string) => value.normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLocaleLowerCase().trim()
  const searchTerms = normalizeSearch(meetingSearch).split(/\s+/).filter(Boolean)
  const departmentNames = new Map(departments.map(department => [department.id, `${department.name} ${department.code}`]))
  const clientId = clientFilter ?? session.detail?.meeting.client_id ?? ""
  const todayById = new Map(todayRows.map(row => [row.meeting.id, row.recording_day]))
  const filteredMeetings = meetings.map(meeting => {
    if (!todayById.has(meeting.id) || !meeting.starts_at) return meeting
    const start = new Date(meeting.starts_at)
    start.setFullYear(now.getFullYear(), now.getMonth(), now.getDate())
    return { ...meeting, starts_at: start.toISOString() }
  }).filter(meeting => {
    if (clientId && meeting.client_id !== clientId) return false
    const date = meeting.starts_at ? new Date(meeting.starts_at) : null
    const validDate = date && Number.isFinite(date.getTime())
    const searchable = normalizeSearch([
      meeting.title, departmentNames.get(meeting.department_id) || "Pa departament",
      validDate ? date.toLocaleDateString("en-GB").replaceAll("/", ".") : "Pa datë",
      validDate ? date.toLocaleDateString("en-GB") : "",
      validDate ? date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit", hourCycle: "h23" }) : "",
    ].join(" "))
    return searchTerms.every(term => searchable.includes(term))
  })
  const canPrepare = !active && recorder.state !== "prepared"
  const [confirmedSession, setConfirmedSession] = React.useState("")
  const sessionKey = `${meetingId}:${session.day}`
  const pastSession = Boolean(session.detail && session.day && session.day < session.detail.today)
  const validSession = session.ready && (!pastSession || confirmedSession === sessionKey)
  const prepareDisabled = !consent || !title.trim() || locked || !recorder.available || !validSession
  const prepare = (captureSource: string) => { void recorder.prepare(device === "none" ? false : device === "default" ? "" : device, captureSource, { title: title.trim(), meetingId, description, projectId, session: session.registration }) }
  const selectMeeting = (id: string) => {
    if (id !== meetingId) setSessionDay("")
    if (id) setClientFilter(null)
    setMeetingId(id)
    setMeetingOpen(false)
    meetingTriggerRef.current?.focus()
  }
  return <Card>
    <CardHeader>
      <CardTitle className="flex items-center gap-2"><Video className="size-5" aria-hidden="true" /> Regjistrim i ri</CardTitle>
      <div role="group" aria-label="Burimi i regjistrimit" className="flex flex-wrap gap-2">
        <Button type="button" variant={upload ? "outline" : "default"} aria-pressed={!upload}
          disabled={uploadActive} onClick={() => setUpload(false)}><Video aria-hidden="true" />Regjistro në PrimeFlow</Button>
        <Button type="button" variant={upload ? "default" : "outline"} aria-pressed={upload}
          disabled={captureLocked || recorder.state === "prepared"} onClick={() => setUpload(true)}><Upload aria-hidden="true" />Ngarko video</Button>
      </div>
    </CardHeader>
    <CardContent className="space-y-4">
      <div className="grid gap-4 md:grid-cols-2">
        <div className="space-y-2"><Label htmlFor="recording-title">Titulli</Label><Input id="recording-title" maxLength={200} value={title} disabled={locked} onChange={e => setCustomTitle(e.target.value)} /></div>
        <div className="space-y-2"><Label htmlFor="recording-client">Klienti i takimit</Label>
          <select id="recording-client" value={clientId} disabled={locked} className="h-9 w-full rounded-md border bg-background px-3 text-sm"
            onChange={e => { setClientFilter(e.target.value); if (e.target.value && session.detail?.meeting.client_id !== e.target.value) selectMeeting("") }}>
            <option value="">Të gjithë klientët</option>
            {clients.map(client => <option key={client.id} value={client.id}>{client.name}</option>)}
          </select>
        </div>
        <div className="min-w-0 space-y-2"><Label htmlFor="recording-meeting">Takimi (opsional)</Label>
          <div ref={meetingPickerRef} className="relative" onBlur={event => {
            if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setMeetingOpen(false)
          }} onKeyDown={event => {
            if (event.key === "Escape") { event.preventDefault(); event.stopPropagation(); setMeetingOpen(false); meetingTriggerRef.current?.focus() }
          }}>
            <Button ref={meetingTriggerRef} id="recording-meeting" type="button" variant="outline" className="w-full min-w-0 justify-between font-normal" disabled={locked} aria-expanded={meetingOpen && !locked} aria-controls={meetingOpen ? "recording-meeting-picker" : undefined} onClick={() => { setNow(new Date()); setMeetingSearch(""); setMeetingOpen(open => !open) }} onKeyDown={event => {
              if (event.key === "ArrowDown") { event.preventDefault(); setNow(new Date()); setMeetingSearch(""); setMeetingOpen(true) }
            }}><span className="truncate">{session.detail?.meeting.title || meetings.find(meeting => meeting.id === meetingId)?.title || "Pa takim të lidhur"}</span><ChevronDown className="size-4 shrink-0 opacity-50" /></Button>
            {meetingOpen && !locked && <div id="recording-meeting-picker" className="absolute top-full right-0 left-0 z-[120] mt-1 overflow-hidden rounded-md border bg-popover text-popover-foreground shadow-md">
              <Command shouldFilter={false}>
                <CommandInput autoFocus aria-label="Kërko takime" placeholder="Kërko me titull, departament, datë ose orë…" value={meetingSearch} onValueChange={setMeetingSearch} />
                <div aria-hidden="true" className="grid grid-cols-[minmax(0,1fr)_6rem_3.5rem] gap-3 border-b px-3 py-2 text-xs font-semibold text-muted-foreground"><span>Takimi</span><span className="text-right">Data</span><span className="text-right">Ora</span></div>
                <CommandList className="max-h-72" aria-label="Takimet">
                  <CommandItem value="none" onSelect={() => selectMeeting("")}>Pa takim të lidhur</CommandItem>
                  <RecordingMeetingOptions meetings={filteredMeetings} todayById={todayById} now={now} departments={departments} onSelect={selectMeeting} />
                  {!filteredMeetings.length && <p role="status" className="px-2 py-4 text-center text-sm text-muted-foreground">Nuk u gjet asnjë takim.</p>}
                </CommandList>
              </Command>
            </div>}
          </div>
          {meetingError && <p role="alert" className="text-sm text-destructive">{meetingError}</p>}</div>
        {meetingId && <RecordingSessionFields session={session} idPrefix="recording-session" disabled={locked} setDay={setSessionDay} allowOtherDate={upload} />}
        {pastSession && session.ready && <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={confirmedSession === sessionKey} disabled={locked}
            onChange={event => setConfirmedSession(event.target.checked ? sessionKey : "")} />
          {upload ? "Konfirmoj lidhjen e videos me seancën e" : "Konfirmoj lidhjen e regjistrimit të sotëm me seancën e"} {dmy(session.day)}.
        </label>}
        <div className="space-y-2"><Label htmlFor="recording-project">Projekti (opsional)</Label><select id="recording-project" className="h-9 w-full rounded-md border bg-background px-3 text-sm" value={projectId} disabled={locked} onChange={e => setProjectId(e.target.value)}>
          <option value="">Pa projekt të lidhur</option><RecordingProjectOptions projects={projects} departments={departments} />
        </select>{projectError && <p role="alert" className="text-sm text-destructive">{projectError}</p>}</div>
        {!upload && <>
        {!isIPhone && <div className="space-y-2"><Label htmlFor="recording-mode">Lloji i regjistrimit</Label><select id="recording-mode" className="h-9 w-full rounded-md border bg-background px-3 text-sm" disabled={locked || recorder.state === "prepared"} value={mode} onChange={e => {
          const next = e.target.value === "audio" ? "audio" : "screen"
          setMode(next)
          if (next === "audio" && device === "none") setDevice("default")
        }}>
          <option value="screen" disabled={!screenAvailable}>Ekran</option>
          <option value="audio">Vetëm audio</option>
        </select></div>}
        {mode === "screen" && <div className="space-y-2"><Label htmlFor="recording-source">Burimi</Label><select id="recording-source" className="h-9 w-full rounded-md border bg-background px-3 text-sm" disabled={locked || recorder.state === "prepared"} value={source} onChange={e => setSource(e.target.value)}>
          <option value="monitor">Ekrani i plotë — gjithçka në ekranin e zgjedhur, edhe kur ndërron programe</option>
          <option value="window">Dritare — vetëm dritarja e zgjedhur, p.sh. Teams ose Word</option>
          <option value="browser">Skedë e shfletuesit — vetëm tab-i i zgjedhur në Chrome/Edge</option>
        </select></div>}
        <div className="space-y-2"><Label htmlFor="recording-microphone">Mikrofoni</Label><select id="recording-microphone" className="h-9 w-full rounded-md border bg-background px-3 text-sm" disabled={locked || recorder.state === "prepared"} value={device} onChange={e => setDevice(e.target.value)}>
          <option value="default">Mikrofoni i parazgjedhur — përdor mikrofonin e zgjedhur automatikisht</option>
          {mode === "screen" && <option value="none">Pa mikrofon — nuk regjistron zërin nga mikrofoni</option>}
          {devices.filter(d => d.deviceId && d.deviceId !== "default").map((d, i) => <option key={d.deviceId} value={d.deviceId}>{d.label || `Mikrofoni ${i + 1}`} — regjistron zërin nga kjo pajisje</option>)}
        </select></div>
        </>}
      </div>
      <details className="text-sm">
        <summary className="w-fit cursor-pointer text-muted-foreground">Përshkrimi (opsional)</summary>
        <div className="mt-2"><Label htmlFor="recording-description" className="sr-only">Përshkrimi (opsional)</Label><Input id="recording-description" maxLength={2000} value={description} disabled={locked} onChange={e => setDescription(e.target.value)} /></div>
      </details>
      {upload ? <>
        <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={uploadConsent} disabled={locked} onChange={e => setUploadConsent(e.target.checked)} />
          <span>Kam autorizim për ta ngarkuar dhe ndarë këtë video në PrimeFlow.</span>
        </label>
        <VideoUploadControls fields={{ title: title.trim(), description: description.trim() || null,
          meeting_id: meetingId || null, project_id: projectId || null, ...session.registration }}
          canUpload={uploadConsent && !locked && validSession && !!title.trim()}
          onChoose={setUploadTitle}
          onActiveChange={setUploadActive} onSaved={onUploadSaved} />
      </> : <>
      <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={consent} disabled={locked} onChange={e => setConsent(e.target.checked)} />
        <span>Konfirmoj se kam njoftuar pjesëmarrësit dhe kam autorizim për regjistrimin.</span>
      </label>
      {mode === "audio" && (canPrepare || audioCapture) && <p className="text-sm text-muted-foreground">Mikrofoni regjistron bisedën në sallë. Mbajeni këtë faqe hapur dhe ekranin të zhbllokuar gjatë regjistrimit.</p>}
      {recorder.state === "prepared" && <p role="status" className="text-sm font-semibold">
        {recorder.busy ? "Po përgatitet ruajtja lokale. Regjistrimi ende nuk ka nisur." : "Regjistrimi ende nuk ka nisur."}
      </p>}
      {recorder.state === "prepared" && !audioCapture && !recorder.info.system && <div role="alert" className="rounded-md border border-amber-400 bg-amber-50 p-4 text-sm text-amber-950 dark:bg-amber-950 dark:text-amber-100">
        <p className="font-semibold">Audio e sistemit nuk është e disponueshme për këtë burim. Zërat e pjesëmarrësve të tjerë mund të mos regjistrohen.</p>
        <p className="mt-1">Mund të anuloni, të ndryshoni burimin ose të vazhdoni shprehimisht me hyrjet e disponueshme.</p>
      </div>}
      {(active || recorder.state === "prepared" || recorder.state === "stopped") && <div className="flex flex-wrap items-center gap-4 rounded-md bg-muted p-3 text-sm">
        <span className="font-mono text-xl tabular-nums" aria-label="Koha e regjistrimit">{recordingTime(recorder.seconds)}</span>
        <span>Burimi: {audioCapture ? "Vetëm audio" : recorder.info.source}</span>
        <span role="status" className={`inline-flex items-center gap-1.5 rounded-md px-2.5 py-1 font-semibold ${microphoneOn ? "bg-green-100 text-green-900 dark:bg-green-950 dark:text-green-200" : "bg-red-100 text-red-900 dark:bg-red-950 dark:text-red-200"}`}>
          {microphoneOn ? <Mic className="size-4" aria-hidden="true" /> : <MicOff className="size-4" aria-hidden="true" />}
          Mikrofoni {microphoneOn ? "ON" : "OFF"}
          {recorder.inputs.microphone === "unavailable" && " · i padisponueshëm"}
        </span>
        {!audioCapture && <span><Monitor className="mr-1 inline size-4" /> Audio sistemi: {recorder.inputs.system === "on" ? "aktive" : recorder.inputs.system === "muted" ? "e heshtur" : "e padisponueshme"}</span>}
      </div>}
      <div className="flex flex-wrap gap-2">
        {!audioCapture && ["recording", "paused"].includes(recorder.state) && <Button variant="outline" disabled={recorder.selectingScreen} onClick={() => void recorder.shareScreen()}><Monitor className="mr-2 size-4" />Ndaj ekranin përsëri</Button>}
        {canPrepare && <Button disabled={prepareDisabled} onClick={() => prepare(mode === "audio" ? "microphone" : source)}>{mode === "audio" ? <><Mic className="mr-2 size-4" />Nis regjistrimin audio</> : <><Monitor className="mr-2 size-4" />Zgjidh ekranin</>}</Button>}
        {recorder.state === "prepared" && <>
          <Button disabled={!consent || !title.trim() || recorder.busy || !validSession} onClick={() => void recorder.start(title.trim(), meetingId, description, projectId, session.registration)}><Play className="mr-2 size-4" />{recorder.info.system || audioCapture ? "Fillo regjistrimin" : "Vazhdo pa audio sistemi"}</Button>
          {!audioCapture && <Button variant="outline" disabled={recorder.busy} onClick={() => { recorder.cancel(); prepare(source) }}>Ndrysho burimin</Button>}
          <Button variant="outline" disabled={recorder.busy} onClick={recorder.cancel}>Anulo</Button>
        </>}
        {recorder.state === "recording" && <Button variant="outline" onClick={recorder.pause}><Pause className="mr-2 size-4" /> Pauzë</Button>}
        {recorder.state === "paused" && <Button variant="outline" onClick={recorder.resume}><Play className="mr-2 size-4" /> Vazhdo</Button>}
        {active && <>
          <Button variant="destructive" disabled={recorder.state === "stopping"} onClick={recorder.stop}><Square className="mr-2 size-4" /> Ndalo</Button>
          <Button variant="outline" disabled={!recorder.info.microphone || recorder.state === "stopping"} onClick={() => recorder.toggle("microphone")}>Ndrysho gjendjen e mikrofonit</Button>
          {!audioCapture && <Button variant="outline" disabled={!recorder.info.system} onClick={() => recorder.toggle("system")}>Audio sistemi On/Off</Button>}
        </>}
      </div>
      {isIPhone && canPrepare && <div className="space-y-2">
        <Button variant="outline" disabled={prepareDisabled || !screenAvailable} onClick={() => prepare(source)}><Monitor className="mr-2 size-4" />Ekran</Button>
        {!screenAvailable && <p className="text-sm text-muted-foreground">Ky shfletues nuk mbështet ndarjen e ekranit.</p>}
      </div>}
      {recorder.manifest && <div className="space-y-2 text-sm" role="status">
        <p>Ngarkuar: {recordingSize(recorder.manifest.uploadedBytes)} / {recordingSize(recorder.manifest.bytes)} ({percent}%) · {recorder.manifest.acknowledged}/{recorder.manifest.count} fragmente</p>
        <progress className="w-full" aria-label="Progresi i ngarkimit" max={100} value={percent} />
        <p>{recorder.uploadWaiting
          ? recorder.state === "recording" ? "Regjistrimi vazhdon. Ngarkimi do të riprovohet automatikisht." : "Ngarkimi do të riprovohet automatikisht."
          : recorder.saving ? "Duke përfunduar dhe verifikuar regjistrimin në server…"
            : active ? "Fragmentet ruhen në pajisje derisa serveri të konfirmojë ngarkimin."
              : "Nuk është konfirmuar ende si i ruajtur."}</p>
        {!recorder.saving && <Button variant="outline" onClick={() => void recorder.retry()}>Riprovo ngarkimin</Button>}
        {!active && !recorder.saving && <Button variant="ghost" onClick={() => { if (window.confirm("Mbyll sesionin dhe hiq fragmentet lokale të pangarkuara?")) void recorder.discard(recorder.manifest!.id) }}>Braktis sesionin</Button>}
      </div>}
      {recorder.uploadError && <p role="alert" className="text-sm text-destructive">{recorder.uploadError}</p>}
      {recorder.error && <div role="alert" className="rounded-md border border-destructive p-3 text-sm text-destructive">{recorder.error}<p className="mt-1">{mode === "audio" ? "Nëse leja e mikrofonit u refuzua, lejojeni mikrofonin në shfletues dhe provoni përsëri." : "Nëse leja e mikrofonit u refuzua, zgjidhni “Pa mikrofon” ose ndryshoni lejet e shfletuesit. Nëse ekrani u refuzua, klikoni sërish Zgjidh ekranin."}</p></div>}
      {recorder.savedPartial && recorder.interruption && <p className="text-sm text-amber-700 dark:text-amber-300">{recorder.interruption}</p>}
      {recorder.savedId && recorder.needsMeetingLink && <p role="alert" className="text-sm">Regjistrimi u ruajt pa takim. Hape për të zgjedhur seancën.</p>}
      {recorder.savedId && <p role="status" className={`text-sm font-semibold ${recorder.savedPartial ? "text-amber-700 dark:text-amber-300" : "text-green-700 dark:text-green-300"}`}>{recorder.savedPartial ? "Serveri ruajti pjesën e disponueshme." : "Serveri konfirmoi ruajtjen."} <Link className="underline" href={`/meeting-recordings/${recorder.savedId}`}>Hap regjistrimin</Link></p>}
      {recorder.recoveries.map(m => <div key={m.id} className="space-y-2 rounded-md border p-3 text-sm">
        <p className="font-semibold">Rikuperim: {m.title}</p>
        <p>{m.fatal || (m.stopped ? "Regjistrimi u ndal; ngarkimi mbeti i papërfunduar." : "Shfletuesi u ndërpre. Mund të rikuperohet vetëm pjesa e ruajtur lokalisht; sekondat e fundit mund të mungojnë.")}</p>
        <p>{m.acknowledged}/{m.count} fragmente të konfirmuara</p>
        <Button size="sm" variant="outline" disabled={recorder.saving || active || !m.count || !!m.fatal} onClick={() => {
          if (m.stopped || window.confirm("Konfirmoni ruajtjen vetëm të pjesës së disponueshme të regjistrimit të ndërprerë?")) void recorder.retry(m.id, !m.stopped)
        }}>{m.stopped ? "Riprovo ngarkimin" : "Rikupero pjesën e disponueshme"}</Button>
        <Button size="sm" variant="ghost" disabled={recorder.saving || active} onClick={() => { if (window.confirm("Hiq fragmentet lokale dhe braktis sesionin?")) void recorder.discard(m.id) }}>Braktis</Button>
      </div>)}
      {(active || recorder.state === "prepared" || recorder.manifest) && <p className="text-xs text-muted-foreground">Mos e rifreskoni ose mbyllni këtë skedë deri në ruajtjen e regjistrimit.</p>}
      </>}
    </CardContent>
  </Card>
}
