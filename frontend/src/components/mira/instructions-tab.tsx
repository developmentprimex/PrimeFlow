"use client"

import * as React from "react"
import { History, Lightbulb, Pencil, Play, Plus, RotateCcw, Trash2, X } from "lucide-react"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { meetingDisplayDate, meetingDisplayTitle, type MeetingGroup } from "@/components/mira/notetaker-tab"
import { useAuth } from "@/lib/auth"
import { json } from "@/lib/mira"
import { cn } from "@/lib/utils"

type Summary = {
  key: string; title: string; description: string; used_in: string; can_preview: boolean; words: boolean
  changed: boolean; updated_at: string | null; updated_by: string | null
}
type Version = { id: string; text: string | null; rules: string[]; note: string | null; by: string | null; at: string }
type Detail = Summary & {
  default: string; text: string | null; rules: string[]; guard: string; max_text: number; history: Version[]
}
type PreviewMeeting = {
  id: string; source: "discord"; title: string; group: MeetingGroup; recorder: string | null; has_custom_title: boolean; started_at: string
}
type Preview =
  | { kind: "text"; result: string }
  | { kind: "sections"; result: Record<string, (string | { text: string; owner: string | null; due: string | null })[]> }
  | { kind: "points"; result: { action: string; kind: string | null; title: string; description: string; said: string; assignee: string }[] }
  | { kind: "comments"; result: { speaker: string; reference: string; comment: string; signal: string }[] }

const endpoint = "/mira-prompts"
const stamp = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Budapest", day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit", hourCycle: "h23",
})
const sectionLabels: Record<string, string> = {
  discussion: "Çfarë u diskutua", decisions: "Vendimet", actions: "Detyrat", open_points: "Çështje të hapura", follow_up: "Për takimin tjetër",
}
const actionLabels: Record<string, string> = { add: "Pikë e re", change: "Ndryshim", close: "Mbyllet", mention: "Përmendet" }

function when(value: string | null) {
  return value ? stamp.format(new Date(value)).replace(",", "") : ""
}

function sameList(a: string[], b: string[]) {
  return a.length === b.length && a.every((value, index) => value === b[index])
}

function PreviewResult({ preview }: { preview: Preview }) {
  if (preview.kind === "text") return <div className="whitespace-pre-wrap text-sm leading-6">{preview.result}</div>
  if (preview.kind === "sections") return <div className="space-y-3 text-sm">
    {Object.entries(preview.result).filter(([, items]) => items.length).map(([section, items]) => <div key={section}>
      <p className="font-semibold">{sectionLabels[section] ?? section}</p>
      <ul className="mt-1 list-disc space-y-0.5 pl-5">{items.map((item, index) => <li key={index}>
        {typeof item === "string" ? item : `${item.owner ? `${item.owner}: ` : ""}${item.text}${item.due ? ` (${item.due})` : ""}`}
      </li>)}</ul>
    </div>)}
  </div>
  if (preview.kind === "points") return preview.result.length ? <ul className="space-y-2 text-sm">
    {preview.result.map((point, index) => <li key={index} className="rounded-md border p-2">
      <p><span className="mr-2 rounded bg-muted px-1.5 py-0.5 text-xs">{actionLabels[point.action] ?? point.action}</span>
        <span className="font-medium">{point.assignee ? `${point.assignee}: ` : ""}{point.title}</span></p>
      {point.description && <p className="mt-1 text-muted-foreground">{point.description}</p>}
    </li>)}
  </ul> : <p className="text-sm text-muted-foreground">Mira nuk nxori asnjë pikë nga ky takim.</p>
  return preview.result.length ? <ul className="space-y-2 text-sm">
    {preview.result.map((item, index) => <li key={index} className="rounded-md border p-2">
      <p className="font-medium">{item.speaker}</p>
      <p>{item.comment}</p>
      <p className="mt-1 text-xs text-muted-foreground">„{item.reference}“</p>
    </li>)}
  </ul> : <p className="text-sm text-muted-foreground">Mira nuk gjeti komente për detyra në këtë takim.</p>
}

function Editor({ detail, onSaved }: { detail: Detail; onSaved: (next: Detail) => void }) {
  const { apiFetch } = useAuth()
  const original = detail.text ?? detail.default
  const [rules, setRules] = React.useState<string[]>(detail.rules)
  const [newRule, setNewRule] = React.useState("")
  const [text, setText] = React.useState(original)
  const [showText, setShowText] = React.useState(detail.text !== null)
  const [note, setNote] = React.useState("")
  const [busy, setBusy] = React.useState(false)
  const [meetings, setMeetings] = React.useState<PreviewMeeting[] | null>(null)
  const [meetingId, setMeetingId] = React.useState("")
  const [preview, setPreview] = React.useState<Preview | null>(null)
  const [previewing, setPreviewing] = React.useState(false)
  const draftText = text.trim() === detail.default.trim() ? null : text
  const dirty = !sameList(rules, detail.rules) || (draftText ?? null) !== (detail.text ?? null)
  const ruleLabel = detail.words ? "fjalë ose emër" : "rregull"

  function addRule() {
    const value = newRule.trim()
    if (!value) return
    if (detail.words) setRules((current) => [...current, ...value.split(",").map((part) => part.trim()).filter(Boolean)])
    else setRules((current) => [...current, value])
    setNewRule("")
  }

  async function send(path: string, init: RequestInit, message: string) {
    setBusy(true)
    try {
      const next = await json<Detail>(await apiFetch(`${endpoint}/${detail.key}${path}`, init))
      onSaved(next)
      toast.success(message)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Ruajtja dështoi.")
    } finally {
      setBusy(false)
    }
  }

  function save() {
    void send("", { method: "PUT", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ text: draftText, rules, note: note.trim() || null }) },
    "U ruajt. Mira e përdor nga takimi i ardhshëm.")
  }

  async function loadMeetings() {
    if (meetings) return
    try {
      const body = await json<{ items: PreviewMeeting[] }>(await apiFetch(`${endpoint}/preview-meetings`))
      setMeetings(body.items)
      setMeetingId(body.items[0]?.id ?? "")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Takimet nuk u ngarkuan.")
    }
  }

  async function runPreview() {
    if (!meetingId) return
    setPreviewing(true)
    setPreview(null)
    try {
      setPreview(await json<Preview>(await apiFetch(`${endpoint}/${detail.key}/preview`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ text: draftText, rules, meeting_id: meetingId }),
      })))
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Provimi dështoi.")
    } finally {
      setPreviewing(false)
    }
  }

  return <div className="space-y-6">
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="text-lg font-semibold">{detail.title}</h2>
        <span className={cn("rounded-full px-2 py-0.5 text-xs", detail.changed
          ? "bg-blue-100 text-blue-900 dark:bg-blue-950 dark:text-blue-200" : "bg-muted text-muted-foreground")}>
          {detail.changed ? "E ndryshuar" : "Origjinali"}
        </span>
      </div>
      <p className="mt-1 text-sm text-muted-foreground">{detail.description}</p>
      <p className="mt-1 text-xs text-muted-foreground">Përdoret te: {detail.used_in}</p>
    </div>

    <section className="rounded-lg border p-4">
      <h3 className="font-medium">{detail.words ? "Fjalë dhe emra që Mira duhet t'i njohë" : "Rregullat tuaja"}</h3>
      <p className="mt-1 text-sm text-muted-foreground">
        {detail.words
          ? "Shkruaj emrat e klientëve, projekteve ose kolegëve që Mira i shkruan gabim. Mund të shkruash disa, të ndarë me presje."
          : "Shkruaj me fjalë të thjeshta çfarë duhet të bëjë Mira ndryshe. Çdo rregull në një rresht."}
      </p>
      {rules.length > 0 && <ol className="mt-3 space-y-2">
        {rules.map((rule, index) => <li key={index} className="flex items-start gap-2">
          <span className="mt-2 w-5 shrink-0 text-right text-xs text-muted-foreground">{index + 1}.</span>
          <Input value={rule} aria-label={`Rregulli ${index + 1}`}
            onChange={(event) => setRules((current) => current.map((value, at) => at === index ? event.target.value : value))} />
          <Button type="button" variant="ghost" size="icon" aria-label="Fshije"
            onClick={() => setRules((current) => current.filter((_, at) => at !== index))}><Trash2 className="size-4" /></Button>
        </li>)}
      </ol>}
      <div className="mt-3 flex gap-2">
        <Input value={newRule} onChange={(event) => setNewRule(event.target.value)}
          onKeyDown={(event) => { if (event.key === "Enter") { event.preventDefault(); addRule() } }}
          placeholder={detail.words ? "p.sh. STD, Lipo, Homeface" : "p.sh. Te detyrat shkruaj gjithmonë emrin e klientit"} />
        <Button type="button" variant="outline" onClick={addRule} disabled={!newRule.trim()}>
          <Plus className="size-4" /> Shto {ruleLabel}
        </Button>
      </div>
      {!detail.words && <p className="mt-3 flex items-start gap-1.5 text-xs text-muted-foreground">
        <Lightbulb aria-hidden className="mt-0.5 size-3.5 shrink-0" />
        Shkruaj si t&apos;i thoshe një kolegu: „Mos e shkruaj si detyrë kur dikush vetëm pyet“, „Te përmbledhja përmend gjithmonë afatin“.
      </p>}
    </section>

    <section className="rounded-lg border p-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="font-medium">Teksti i plotë i udhëzimit</h3>
          <p className="mt-1 text-sm text-muted-foreground">Për ndryshime më të mëdha. Zakonisht mjaftojnë rregullat më lart.</p>
        </div>
        {!showText && <Button type="button" variant="outline" size="sm" onClick={() => setShowText(true)}>
          <Pencil className="size-4" /> Shfaq dhe ndrysho</Button>}
      </div>
      {showText && <>
        <Textarea className="mt-3 min-h-72 font-mono text-[13px] leading-5" value={text} maxLength={detail.max_text}
          onChange={(event) => setText(event.target.value)} aria-label="Teksti i plotë i udhëzimit" />
        <div className="mt-2 flex flex-wrap items-center justify-between gap-2 text-xs text-muted-foreground">
          <span>{text.length} / {detail.max_text} shkronja</span>
          <div className="flex gap-2">
            {text !== detail.default && <Button type="button" variant="ghost" size="sm" onClick={() => setText(detail.default)}>
              <RotateCcw className="size-4" /> Vendos tekstin origjinal</Button>}
            <Button type="button" variant="ghost" size="sm" onClick={() => { setText(original); setShowText(false) }}>
              <X className="size-4" /> Mbyll</Button>
          </div>
        </div>
        {detail.guard && <p className="mt-2 text-xs text-muted-foreground">
          Mira shton vetë në fund rregullat e sigurisë, edhe nëse i fshin nga teksti.</p>}
      </>}
    </section>

    {detail.can_preview && <section className="rounded-lg border p-4">
      <h3 className="font-medium">Provo para se ta ruash</h3>
      <p className="mt-1 text-sm text-muted-foreground">
        Zgjidh një takim të kaluar dhe shiko si do ta shkruante Mira me ndryshimet e tua. Asgjë nuk ruhet dhe takimi nuk ndryshon.
      </p>
      <div className="mt-3 flex flex-wrap gap-2">
        <select className="h-9 min-w-64 flex-1 rounded-md border bg-background px-2 text-sm" value={meetingId}
          onFocus={() => void loadMeetings()} onMouseDown={() => void loadMeetings()}
          onChange={(event) => setMeetingId(event.target.value)} aria-label="Takimi për provë">
          {!meetings && <option value="">Zgjidh takimin…</option>}
          {meetings?.map((meeting) => <option key={meeting.id} value={meeting.id}>
            {meetingDisplayTitle(meeting)} · {meetingDisplayDate(meeting.started_at)}</option>)}
        </select>
        <Button type="button" variant="outline" disabled={!meetingId || previewing} onClick={() => void runPreview()}>
          <Play className="size-4" /> {previewing ? "Mira po shkruan… (deri në 1–2 min)" : "Provo"}
        </Button>
      </div>
      {preview && <div className="mt-4 rounded-md bg-muted/40 p-3"><PreviewResult preview={preview} /></div>}
    </section>}

    <div className="sticky bottom-0 -mx-1 flex flex-wrap items-center gap-2 border-t bg-background px-1 py-3">
      <Input className="max-w-sm flex-1" value={note} maxLength={300} onChange={(event) => setNote(event.target.value)}
        placeholder="Çfarë ndryshove? (opsionale)" aria-label="Shënim për ndryshimin" />
      <Button type="button" disabled={!dirty || busy} onClick={save}>Ruaj ndryshimet</Button>
      {dirty && <Button type="button" variant="ghost" disabled={busy}
        onClick={() => { setRules(detail.rules); setText(original); setNote("") }}>Anulo</Button>}
      {detail.changed && !dirty && <Button type="button" variant="ghost" disabled={busy}
        onClick={() => { if (window.confirm("Ta kthej këtë pjesë te udhëzimi origjinal? Ndryshimet ruhen te historiku.")) void send("/reset", { method: "POST" }, "U kthye te origjinali.") }}>
        <RotateCcw className="size-4" /> Kthe te origjinali</Button>}
    </div>

    {detail.history.length > 0 && <section>
      <h3 className="flex items-center gap-1.5 font-medium"><History className="size-4" /> Historiku</h3>
      <ul className="mt-2 divide-y rounded-lg border text-sm">
        {detail.history.map((version, index) => <li key={version.id} className="flex flex-wrap items-center justify-between gap-2 px-3 py-2">
          <div>
            <p>{when(version.at)} · {version.by ?? "—"}{index === 0 && <span className="ml-2 text-xs text-muted-foreground">(në përdorim)</span>}</p>
            <p className="text-xs text-muted-foreground">
              {version.note ?? (version.text === null && version.rules.length === 0 ? "Origjinali"
                : `${version.rules.length} ${detail.words ? "fjalë" : "rregulla"}${version.text !== null ? " · tekst i ndryshuar" : ""}`)}
            </p>
          </div>
          {index > 0 && <Button type="button" variant="ghost" size="sm" disabled={busy}
            onClick={() => void send(`/restore/${version.id}`, { method: "POST" }, "Versioni u rikthye.")}>
            <RotateCcw className="size-4" /> Rikthe</Button>}
        </li>)}
      </ul>
    </section>}
  </div>
}

export function InstructionsTab({ canManage }: { canManage: boolean }) {
  const { apiFetch } = useAuth()
  const [items, setItems] = React.useState<Summary[] | null>(null)
  const [selected, setSelected] = React.useState("")
  const [detail, setDetail] = React.useState<Detail | null>(null)
  const [error, setError] = React.useState("")

  React.useEffect(() => {
    if (!canManage) return
    let active = true
    void (async () => {
      try {
        const body = await json<{ items: Summary[] }>(await apiFetch(endpoint))
        if (!active) return
        setItems(body.items)
        setSelected((current) => current || body.items[0]?.key || "")
      } catch (error) {
        if (active) setError(error instanceof Error ? error.message : "Udhëzimet nuk u ngarkuan.")
      }
    })()
    return () => { active = false }
  }, [apiFetch, canManage])

  React.useEffect(() => {
    if (!selected) return
    let active = true
    void (async () => {
      try {
        const body = await json<Detail>(await apiFetch(`${endpoint}/${selected}`))
        if (active) setDetail(body)
      } catch (error) {
        if (active) toast.error(error instanceof Error ? error.message : "Udhëzimi nuk u hap.")
      }
    })()
    return () => { active = false }
  }, [apiFetch, selected])

  function saved(next: Detail) {
    setDetail(next)
    setItems((current) => current?.map((item) => item.key === next.key ? {
      ...item, changed: next.changed, updated_at: next.history[0]?.at ?? null, updated_by: next.history[0]?.by ?? null,
    } : item) ?? null)
  }

  if (!canManage) return <p className="mt-6 text-sm text-muted-foreground">Udhëzimet e Mira-s i ndryshojnë vetëm adminët dhe menaxherët.</p>
  if (error) return <p role="alert" className="mt-6 text-sm">{error}</p>
  if (!items) return <p role="status" className="mt-6 text-sm text-muted-foreground">Po ngarkohen udhëzimet…</p>

  return <div className="mt-5 space-y-4">
    <div className="rounded-lg border bg-muted/30 p-4 text-sm">
      <p className="font-medium">Si funksionon</p>
      <p className="mt-1 text-muted-foreground">
        Kur Mira shkruan gabim një përmbledhje ose nxjerr gabim detyrat, zgjidh pjesën përkatëse, shto një rregull me fjalë të thjeshta,
        provoje te një takim i kaluar dhe ruaje. Mira e përdor nga takimi i ardhshëm. Çdo ndryshim ruhet te historiku dhe mund të kthehet me një klik.
      </p>
    </div>
    <div className="grid gap-6 lg:grid-cols-[300px_1fr]">
      <nav aria-label="Pjesët e Mira-s" className="space-y-1.5">
        {items.map((item) => <button key={item.key} type="button" onClick={() => { setDetail(null); setSelected(item.key) }}
          aria-current={selected === item.key}
          className={cn("w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-muted/50",
            selected === item.key && "border-foreground bg-muted/40")}>
          <span className="flex items-center justify-between gap-2">
            <span className="text-sm font-medium">{item.title}</span>
            {item.changed && <span className="size-2 shrink-0 rounded-full bg-blue-600" title="E ndryshuar" />}
          </span>
          <span className="mt-0.5 block text-xs text-muted-foreground">
            {item.changed ? `Ndryshuar ${item.updated_by ? `nga ${item.updated_by} ` : ""}· ${when(item.updated_at)}` : "Origjinali"}
          </span>
        </button>)}
      </nav>
      <div>
        {detail && detail.key === selected
          ? <Editor key={`${detail.key}:${detail.history[0]?.id ?? "default"}`} detail={detail} onSaved={saved} />
          : <p role="status" className="text-sm text-muted-foreground">Po hapet…</p>}
      </div>
    </div>
  </div>
}
