"use client"

import { FormEvent, useEffect, useState } from "react"
import Link from "next/link"

import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { json, transcriptTime } from "@/lib/mira"

const endpoint = "/mira/private-meetings"
const sections = {
  summary: "Përmbledhja",
  notes: "Shënimet",
  transcript: "Transkripti",
}
const summaryLabels: Record<string, string> = {
  discussion: "U diskutua",
  decisions: "U vendos",
  actions: "U kërkua të bëhet",
  open_points: "Mbeti e hapur",
  follow_up: "Për takimin tjetër",
}
const meetingTime = new Intl.DateTimeFormat("sq-AL", {
  dateStyle: "medium", timeStyle: "short", timeZone: "Europe/Belgrade",
})

type Section = keyof typeof sections
type Meeting = { id: string; title: string; started_at: string; partial: boolean }
type Item = {
  item_id: string
  title?: string
  speaker?: string
  start_ms?: number
  original: string | Record<string, string[]> | null
  private_text: string | null
  version: number
}
type Page<T> = { items: T[]; next_offset: number | null }

function originalText(original: Item["original"]) {
  if (typeof original === "string" || original === null) return original ?? ""
  return Object.entries(original).map(([key, entries]) =>
    [summaryLabels[key] ?? key, ...entries.map((entry) => `• ${entry}`)].join("\n"),
  ).join("\n\n")
}

function PrivateItem({ item, path, refresh }: { item: Item; path: string; refresh: () => void }) {
  const { apiFetch } = useAuth()
  const [draft, setDraft] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const original = originalText(item.original)
  const displayed = item.private_text ?? original

  async function save(text: string | null) {
    setBusy(true)
    setError("")
    try {
      await json(await apiFetch(path, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ item_id: item.item_id, text, expected_version: item.version }),
      }))
      refresh()
    } catch (error) {
      setError(error instanceof Error ? error.message : "Ruajtja dështoi.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <article className="space-y-3 rounded-lg border p-4">
      {item.title && <h3 className="font-medium">{item.title}</h3>}
      {item.start_ms !== undefined && <h3 className="font-medium">{transcriptTime(item.start_ms)} · {item.speaker}</h3>}
      {draft !== null ? (
        <form className="space-y-2" onSubmit={(event) => { event.preventDefault(); void save(draft) }}>
          <Textarea aria-label="Teksti privat" rows={6} maxLength={200_000}
            value={draft} onChange={(event) => setDraft(event.target.value)} disabled={busy} />
          <div className="flex flex-wrap gap-2">
            <Button type="submit" size="sm" disabled={busy}>Ruaj privatisht</Button>
            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={() => setDraft(null)}>Anulo</Button>
          </div>
        </form>
      ) : (
        <>
          <p className="whitespace-pre-wrap break-words text-sm">{displayed || "Nuk ka tekst."}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" disabled={busy} onClick={() => setDraft(displayed)}>Redakto</Button>
            {item.private_text !== null &&
              <Button variant="outline" size="sm" disabled={busy} onClick={() => void save(null)}>Rikthe origjinalin</Button>}
          </div>
        </>
      )}
      {item.private_text !== null && <details className="text-sm">
        <summary className="cursor-pointer">Shih origjinalin</summary>
        <p className="mt-2 whitespace-pre-wrap break-words">{original || "Nuk ka tekst."}</p>
      </details>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
    </article>
  )
}

function PrivateSection({ meeting, section }: { meeting: Meeting; section: Section }) {
  const { apiFetch } = useAuth()
  const [offset, setOffset] = useState(0)
  const [reload, setReload] = useState(0)
  const [page, setPage] = useState<Page<Item> | null>(null)
  const [error, setError] = useState("")
  const path = `${endpoint}/${meeting.id}/${section}`

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      try {
        const result = await json<Page<Item>>(await apiFetch(`${path}?offset=${offset}`, { signal: controller.signal }))
        if (!controller.signal.aborted) setPage(result)
      } catch (error) {
        if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "Takimi nuk u hap.")
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, offset, path, reload])

  function loadPage(next: number) {
    setPage(null)
    setError("")
    if (next === offset) setReload((value) => value + 1)
    else setOffset(next)
  }

  if (error) return <div className="space-y-2">
    <p role="alert">{error}</p>
    <Button variant="outline" onClick={() => loadPage(offset)}>Provo përsëri</Button>
  </div>
  if (!page) return <p role="status">Po ngarkohet…</p>
  return <div className="space-y-3">
    {page.items.length === 0 && <p>Nuk ka tekst për këtë takim.</p>}
    {page.items.map((item) =>
      <PrivateItem key={item.item_id} item={item} path={path} refresh={() => loadPage(offset)} />)}
    <div className="flex gap-2">
      {offset > 0 && <Button variant="outline" onClick={() => loadPage(Math.max(0, offset - 25))}>Para</Button>}
      {page.next_offset !== null && <Button variant="outline" onClick={() => loadPage(page.next_offset!)}>Tjetër</Button>}
    </div>
  </div>
}

function PrivateMeetings() {
  const { apiFetch } = useAuth()
  const [title, setTitle] = useState("")
  const [day, setDay] = useState("")
  const [filter, setFilter] = useState({ title: "", day: "", offset: 0 })
  const [page, setPage] = useState<Page<Meeting> | null>(null)
  const [error, setError] = useState("")
  const [meeting, setMeeting] = useState<Meeting | null>(null)
  const [section, setSection] = useState<Section>("summary")

  useEffect(() => {
    const controller = new AbortController()
    const params = new URLSearchParams({ query: filter.title, offset: String(filter.offset) })
    if (filter.day) params.set("day", filter.day)
    async function load() {
      try {
        const result = await json<Page<Meeting>>(await apiFetch(`${endpoint}?${params}`, { signal: controller.signal }))
        if (!controller.signal.aborted) setPage(result)
      } catch (error) {
        if (!controller.signal.aborted) setError(error instanceof Error ? error.message : "Takimet nuk u ngarkuan.")
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, filter])

  function loadPage(next: typeof filter) {
    setPage(null)
    setError("")
    setFilter(next)
  }

  function search(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    loadPage({ title: title.trim(), day, offset: 0 })
  }

  if (meeting) return <div className="space-y-4">
    <Button variant="outline" onClick={() => setMeeting(null)}>Kthehu te takimet</Button>
    <div>
      <h2 className="text-lg font-semibold">{meeting.title}</h2>
      <p className="text-sm text-muted-foreground">{meetingTime.format(new Date(meeting.started_at))}</p>
      {meeting.partial && <p className="text-sm">Regjistrimi ose transkripti është i pjesshëm.</p>}
    </div>
    <nav aria-label="Seksionet e takimit" className="flex flex-wrap gap-2">
      {(Object.keys(sections) as Section[]).map((key) => (
        <Button key={key} variant={section === key ? "default" : "outline"} aria-pressed={section === key}
          onClick={() => setSection(key)}>{sections[key]}</Button>
      ))}
    </nav>
    <PrivateSection key={`${meeting.id}:${section}`} meeting={meeting} section={section} />
  </div>

  return <div className="space-y-4">
    <form className="flex flex-wrap items-end gap-3" onSubmit={search}>
      <label className="space-y-1 text-sm">Titulli
        <Input value={title} maxLength={200} onChange={(event) => setTitle(event.target.value)} />
      </label>
      <label className="space-y-1 text-sm">Data
        <Input type="date" value={day} onChange={(event) => setDay(event.target.value)} />
      </label>
      <Button type="submit">Kërko</Button>
    </form>
    {error && <p role="alert">{error}</p>}
    {!page && !error && <p role="status">Po ngarkohen takimet…</p>}
    {page?.items.length === 0 && <p>Nuk u gjetën takime.</p>}
    {page && <ul className="divide-y rounded-lg border">
      {page.items.map((item) => (
        <li key={item.id}>
          <button type="button" className="flex w-full flex-wrap justify-between gap-2 px-4 py-3 text-left hover:bg-muted"
            onClick={() => { setSection("summary"); setMeeting(item) }}>
            <span className="font-medium">{item.title}</span>
            <span className="text-sm text-muted-foreground">{meetingTime.format(new Date(item.started_at))}</span>
          </button>
        </li>
      ))}
    </ul>}
    <div className="flex gap-2">
      {filter.offset > 0 && <Button variant="outline"
        onClick={() => loadPage({ ...filter, offset: Math.max(0, filter.offset - 20) })}>Para</Button>}
      {page?.next_offset != null && <Button variant="outline"
        onClick={() => loadPage({ ...filter, offset: page.next_offset! })}>Tjetër</Button>}
    </div>
  </div>
}

export default function MiraPrivateMeetingsPage() {
  const { user, loading } = useAuth()
  const signIn = "/login?next=%2Fmira%2Fshenime-private"
  return <main className="mx-auto max-w-4xl space-y-6 px-4 py-8">
    <div className="flex flex-wrap items-center justify-between gap-3">
      <h1 className="text-2xl font-semibold">Shënimet private të takimeve në Mira</h1>
      {user && <Button asChild variant="outline"><Link href="/meetings">Protokolli i takimeve</Link></Button>}
    </div>
    {loading ? <p role="status">Po kontrollohet llogaria…</p> :
      !user ? <Link className="underline" href={signIn}>Hyr në PrimeFlow</Link> :
      user.username !== "diellza.veliu" ? <p role="alert">Kjo pamje hapet me llogarinë PrimeFlow të Diellza Veliut.</p> :
      <PrivateMeetings key={user.id} />}
  </main>
}
