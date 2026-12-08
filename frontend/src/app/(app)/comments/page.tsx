"use client"

import * as React from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { CheckCheck, MessageCircle, RefreshCw } from "lucide-react"
import { toast } from "sonner"
import { commentDate, useMarkerComments, type MarkerComment } from "@/components/marker-comments-context"
import { Button } from "@/components/ui/button"
import { MiraCommentInbox } from "@/components/mira/comment-inbox"
import { getPlainMarkedText } from "@/lib/note-markup"
import { personInitials } from "@/lib/person-initials"
import { useAuth } from "@/lib/auth"
import { useTeamMarkerCommentsRefresh } from "@/lib/team-marker-comments-refresh"

function CommentsInbox() {
  const comments = useMarkerComments()
  const { apiFetch } = useAuth()
  const router = useRouter()
  const params = useSearchParams()
  const scope = params.get("scope") === "all" ? "all" : "mine"
  const requestedRead = params.get("read")
  const readFilter = requestedRead === "all" || requestedRead === "read" || requestedRead === "unread" ? requestedRead : "all"
  const requestedDiscussion = params.get("discussion")
  const discussionFilter = requestedDiscussion === "active" || requestedDiscussion === "discussed" ? requestedDiscussion : "all"
  const userFilter = scope === "all" ? params.get("user") || "" : ""
  const authorFilter = params.get("author") || ""
  const gaFirst = params.get("sort") === "ga-first"
  const requestedId = params.get("comment")
  const handledId = React.useRef<string | null>(null)
  const [allItems, setAllItems] = React.useState<MarkerComment[]>([])
  const [allLoading, setAllLoading] = React.useState(true)
  const [allCount, setAllCount] = React.useState<number | null>(null)
  const [allError, setAllError] = React.useState<string | null>(null)
  const lastTeamResponse = React.useRef<string | null>(null)
  const teamRevision = React.useRef(0)
  const [search, setSearch] = React.useState("")
  const [reading, setReading] = React.useState<string | null>(null)
  const [savingDiscussion, setSavingDiscussion] = React.useState<string | null>(null)
  const loadAll = React.useCallback(async (signal: AbortSignal) => {
    const revision = teamRevision.current
    try {
      const response = await apiFetch("/marker-comments?scope=all&include_done=true&include_history=true", { cache: "no-store", signal })
      if (signal.aborted || revision !== teamRevision.current) return
      if (!response?.ok) throw new Error("Komentet e ekipit nuk u ngarkuan. Provo përsëri.")
      const body = await response.text()
      if (signal.aborted || revision !== teamRevision.current) return
      if (lastTeamResponse.current !== body) {
        const data = JSON.parse(body) as { items: MarkerComment[] }
        lastTeamResponse.current = body
        setAllItems(data.items)
        setAllCount(data.items.length)
      }
      setAllError(null)
    } catch (failure) {
      if (!signal.aborted) setAllError(failure instanceof Error ? failure.message : "Komentet nuk u ngarkuan.")
    } finally {
      if (!signal.aborted) setAllLoading(false)
    }
  }, [apiFetch])
  const refreshAll = useTeamMarkerCommentsRefresh(loadAll, scope === "all" ? 5_000 : 10_000)
  const changeFilters = (nextScope: "mine" | "all", nextRead: string, nextUser = userFilter, nextAuthor = authorFilter, nextDiscussion = discussionFilter) => {
    const next = new URLSearchParams(params.toString())
    next.set("scope", nextScope)
    next.set("read", nextRead)
    if (nextDiscussion === "all") next.delete("discussion")
    else next.set("discussion", nextDiscussion)
    if (nextScope === "all" && nextUser) next.set("user", nextUser)
    else next.delete("user")
    if (nextAuthor) next.set("author", nextAuthor)
    else next.delete("author")
    next.delete("comment")
    router.replace(`/comments?${next.toString()}`, { scroll: false })
  }
  const toggleGaFirst = () => {
    const next = new URLSearchParams(params.toString())
    if (gaFirst) next.delete("sort")
    else next.set("sort", "ga-first")
    router.replace(next.size ? `/comments?${next.toString()}` : "/comments", { scroll: false })
  }
  React.useEffect(() => {
    if (!comments || !requestedId || handledId.current === requestedId) return
    const item = comments.items.find((row) => row.id === requestedId) || allItems.find((row) => row.id === requestedId)
    if (!item && (comments.loading || comments.error || allLoading || allError)) return
    handledId.current = requestedId
    if (item) comments.open(item)
    else toast.error("Ky koment nuk është më i disponueshëm.")
  }, [comments, requestedId, allItems, allLoading, allError])
  if (!comments) return null
  const changeDiscussion = async (item: MarkerComment) => {
    setSavingDiscussion(item.id)
    try {
      const response = await apiFetch(`/marker-comments/${item.id}/discussion`, {
        method: "PATCH", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ revision: item.revision, discussed: !item.discussed_at }),
      })
      if (response?.status === 409) {
        refreshAll()
        await comments.refresh()
        throw new Error("Rreshti ka ndryshuar. Kontrollo versionin e ri.")
      }
      if (!response?.ok) throw new Error("Gjendja e diskutimit nuk u ruajt.")
      const { discussed_at } = await response.json() as { discussed_at: string | null }
      teamRevision.current += 1
      setAllItems((rows) => rows.map((row) => row.task_id === item.task_id ? { ...row, discussed_at } : row))
      lastTeamResponse.current = null
      window.dispatchEvent(new Event("primex:notification"))
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Gjendja e diskutimit nuk u ruajt.")
    } finally {
      setSavingDiscussion(null)
    }
  }
  const peopleById = new Map<string, string>()
  if (scope === "all") {
    for (const item of allItems) {
      if (item.author_id && item.author_name) peopleById.set(item.author_id, item.author_name)
      for (const person of item.recipients) peopleById.set(person.user_id, person.name)
    }
  }
  const people = [...peopleById].sort(([, first], [, second]) => first.localeCompare(second, "sq"))
  const ownById = new Map(comments.items.map((item) => [item.id, item]))
  const source = scope === "all" ? allItems.map((item) => {
    const own = ownById.get(item.id)
    // Personal acknowledgement must never mark the whole group as complete.
    return own?.revision === item.revision ? { ...item, read_at: own.read_at } : item
  }) : comments.items
  const isUnread = (item: MarkerComment) => scope === "all" ? item.recipient_count > 0 && !item.all_read : !item.read_at
  const isRead = (item: MarkerComment) => scope === "all" ? item.all_read : Boolean(item.read_at)
  const authorsById = new Map(source.map((item) =>
    [item.author_id || "unknown", item.author_name || "Autor i paregjistruar"] as const
  ))
  const authors = [...authorsById].sort(([, first], [, second]) => first.localeCompare(second, "sq"))
  const byAuthor = authorFilter ? source.filter((item) => (item.author_id || "unknown") === authorFilter) : source
  const byUser = userFilter ? byAuthor.filter((item) =>
    item.author_id === userFilter || item.recipients.some((person) => person.user_id === userFilter)
  ) : byAuthor
  const filtered = readFilter === "all" ? byUser : byUser.filter((item) => readFilter === "unread" ? isUnread(item) : isRead(item))
  const loading = scope === "all" ? allLoading && !allItems.length : comments.loading
  const error = scope === "all" ? allError : comments.error
  const query = search.trim().toLocaleLowerCase()
  const gaAuthorPriority = (item: MarkerComment) => Number(gaFirst && Boolean(item.author_is_ga))
  const items = filtered.filter((item) => discussionFilter === "all" || Boolean(item.discussed_at) === (discussionFilter === "discussed"))
    .filter((item) => !query || [
      getPlainMarkedText(item.title), item.comment, ...(item.comment_history ?? []), item.author_name,
      item.symbol, item.previous_symbol, ...item.recipients.map((person) => `${person.name} ${person.initials}`),
    ].join(" ").toLocaleLowerCase().includes(query))
    .sort((first, second) =>
      gaAuthorPriority(second) - gaAuthorPriority(first)
      || Date.parse(second.comment_created_at || second.updated_at) - Date.parse(first.comment_created_at || first.updated_at)
    )
  return (
    <div className="w-full space-y-4">
      <div className="flex items-start justify-between gap-3">
        <p className="text-sm text-muted-foreground">{scope === "all" ? "Simbolet dhe komentet e të gjithë përdoruesve, pavarësisht departamentit." : "Simbolet dhe komentet që të përkasin, pavarësisht datës së detyrës."} Leximin e konfirmojnë vetëm personat përgjegjës të detyrës.</p>
        <Button variant="outline" disabled={loading} onClick={() => { void comments.refresh(); refreshAll() }}><RefreshCw className="size-4" />Ringarko</Button>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex gap-1 rounded-md border border-slate-300 bg-slate-50 p-1" role="group" aria-label="Komentet sipas personave">
          <Button size="sm" variant={scope === "mine" ? "default" : "ghost"} aria-pressed={scope === "mine"} onClick={() => changeFilters("mine", "all")}>Të miat ({comments.items.length})</Button>
          <Button size="sm" variant={scope === "all" ? "default" : "ghost"} aria-pressed={scope === "all"} onClick={() => changeFilters("all", "all")}>Të gjitha ({allCount ?? "…"})</Button>
        </div>
        <select aria-label="Gjendja e leximit" value={readFilter} onChange={(event) => changeFilters(scope, event.target.value)} className="h-9 rounded-md border bg-white px-3 text-sm">
          <option value="all">Çdo gjendje leximi</option>
          <option value="unread">Të palexuara ({byUser.filter(isUnread).length})</option>
          <option value="read">Të lexuara</option>
        </select>
        <select aria-label="Gjendja e diskutimit" value={discussionFilter} onChange={(event) => changeFilters(scope, readFilter, userFilter, authorFilter, event.target.value)} className="h-9 rounded-md border bg-white px-3 text-sm">
          <option value="all">Çdo gjendje diskutimi</option>
          <option value="active">Aktive</option>
          <option value="discussed">Diskutuar</option>
        </select>
        {scope === "all" && <select aria-label="Përdoruesi (autor ose marrës)" value={userFilter} onChange={(event) => changeFilters(scope, readFilter, event.target.value)} className="h-9 max-w-full rounded-md border bg-white px-3 text-sm">
          <option value="">Çdo përdorues</option>
          {people.map(([id, name]) => <option key={id} value={id}>{name}</option>)}
          {userFilter && !peopleById.has(userFilter) && <option value={userFilter}>Përdorues i padisponueshëm</option>}
        </select>}
        <Button type="button" variant={gaFirst ? "default" : "outline"} aria-pressed={gaFirst} onClick={toggleGaFirst}>GA së pari</Button>
        <input aria-label="Kërko komentet" placeholder="Kërko detyrën, simbolin, komentin ose personin…" value={search} onChange={(event) => setSearch(event.target.value)} className="h-9 min-w-60 flex-1 rounded-md border bg-background px-3 text-sm" />
      </div>
      {error && <p role="alert" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-700">{error}</p>}
      <div className="relative max-h-[75vh] w-full overflow-auto rounded-md border-2 border-slate-700 bg-white">
        <table className="w-full min-w-[1480px] table-fixed border-collapse text-sm">
          <caption className="sr-only">Komentet e simboleve sipas detyrës, autorit dhe gjendjes së leximit</caption>
          <colgroup>
            <col className="w-12" /><col className="w-24" /><col className="w-24" /><col /><col className="w-[22%]" />
            <col className="w-20" /><col className="w-20" /><col className="w-32" /><col className="w-36" /><col className="w-28" /><col className="w-40" />
          </colgroup>
          <thead className="sticky top-0 z-10 bg-white">
            <tr>{["NR", "AKTUALISHT", "PARA", "DETYRA", "KOMENTI", "NGA", "PËR", "SHTUAR MË", "LEXIMI", "DISK", "VEPRIMET"].map((label) =>
              <th key={label} scope="col" className="h-10 border border-slate-600 bg-white px-2 text-left align-bottom text-xs font-medium text-slate-950">
                {label === "NGA" ? (
                  <label className="my-1 block">
                    {label}
                    <select aria-label="NGA – Filtro sipas autorit" value={authorFilter} onChange={(event) => changeFilters(scope, readFilter, userFilter, event.target.value)} className="mt-0.5 block w-full rounded border border-slate-300 bg-white px-0.5 py-0.5 text-xs">
                      <option value="">Të gjithë</option>
                      {authors.map(([id, name]) => <option key={id} value={id} title={name} aria-label={name}>{id === "unknown" ? "—" : personInitials(name)}</option>)}
                      {authorFilter && !authorsById.has(authorFilter) && <option value={authorFilter}>Autor i padisponueshëm</option>}
                    </select>
                  </label>
                ) : label}
              </th>
            )}</tr>
          </thead>
          <tbody>
            {loading || !items.length ? <tr><td colSpan={11} className="border border-slate-600 p-6 text-center text-sm text-slate-600">
              {loading ? "Duke ngarkuar komentet…" : error ? "Komentet nuk u ngarkuan. Përdor Ringarko." : query || userFilter || authorFilter ? "Nuk u gjet asnjë koment." : readFilter === "unread" ? "Nuk ke komente të palexuara." : "Nuk ka komente për filtrat e zgjedhur."}
            </td></tr> : items.map((item, index) => <tr key={item.id} className={isUnread(item) && !item.discussed_at ? "group bg-blue-100 text-blue-950 hover:bg-blue-200" : "group bg-white hover:bg-slate-50"}>
              <td className="border border-slate-600 px-2 py-2 align-top text-xs">{index + 1}</td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                <button type="button" onClick={() => comments.open(item)} className="inline-block max-w-full rounded-md border border-blue-300 bg-blue-50 px-1.5 py-1 text-left text-xs focus-visible:outline-2 focus-visible:outline-blue-700">
                  <span className={item.symbol ? "break-words font-black text-red-600" : "text-slate-700"}>{item.symbol || "Pa simbol"}</span>
                </button>
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                <span className={item.previous_symbol ? "break-words text-xs font-black text-red-600" : "text-xs text-slate-700"}>{item.previous_symbol === "" ? "Pa simbol" : item.previous_symbol ?? "Pa të dhëna"}</span>
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                <button type="button" onClick={() => comments.open(item)} className="block w-full text-left text-[13px] font-medium leading-snug focus-visible:outline-2 focus-visible:outline-blue-700">
                  <span className="line-clamp-2 break-words">{getPlainMarkedText(item.title).split("\n")[0]}</span>
                  {item.task_status === "DONE" && <span className="mt-1 inline-block rounded border border-emerald-300 bg-emerald-50 px-1.5 py-0.5 text-[11px] font-semibold text-emerald-800">Done</span>}
                </button>
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                {(item.comment || !item.comment_history?.length) && (
                  <button type="button" onClick={() => comments.open(item)} title={item.comment} className="block w-full text-left text-[13px] leading-snug text-blue-950 focus-visible:outline-2 focus-visible:outline-blue-700">
                    <span className={`whitespace-pre-wrap [overflow-wrap:anywhere]${item.comment ? "" : " italic text-slate-500"}`}>{item.comment || "Pa koment"}</span>
                  </button>
                )}
                {Boolean(item.comment_history?.length) && (
                  <ul aria-label="Historiku i komenteve" className="mt-1 divide-y divide-slate-200 border-t border-slate-200 text-[13px] text-slate-700">
                    {item.comment_history?.map((comment, index) => (
                      <li key={index} className="py-1 whitespace-pre-wrap [overflow-wrap:anywhere]">{comment}</li>
                    ))}
                  </ul>
                )}
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top text-xs">
                {item.author_name?.trim() ? <span title={item.author_name} aria-label={item.author_name} className="inline-flex min-h-6 min-w-7 items-center justify-center rounded-full border border-slate-300 bg-slate-100 px-1.5 text-[11px] font-bold text-slate-800">{personInitials(item.author_name)}</span> : <span title="Autor i paregjistruar" className="text-slate-500">—</span>}
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top text-xs"><div className="flex flex-wrap gap-1">
                {item.recipients.length ? item.recipients.map((person) => <span key={person.user_id} title={person.name} aria-label={person.name} className="inline-flex min-h-6 min-w-7 items-center justify-center rounded-full border border-slate-300 bg-slate-100 px-1.5 text-[11px] font-bold text-slate-800">{person.initials}</span>) : <span className="text-slate-500">—</span>}
              </div></td>
              <td className="border border-slate-600 px-2 py-2 align-top text-xs">
                <time dateTime={item.comment_created_at || item.updated_at}>{commentDate(item.comment_created_at || item.updated_at)}</time>
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">{scope === "all"
                ? <span className={`inline-block rounded border px-2 py-0.5 text-[11px] ${item.all_read ? "border-emerald-200 bg-emerald-50 text-emerald-700" : item.recipient_count ? "border-blue-600 bg-[#0055FF] font-bold text-white" : "border-slate-200 bg-slate-50 text-slate-600"}`} title={item.recipients.map((person) => `${person.name}: ${person.read_at ? `Lexuar ${commentDate(person.read_at)}` : "Pa lexuar"}`).join("\n")}>
                  {!item.recipient_count ? "Pa përgjegjës" : item.recipient_count === 1 ? item.all_read ? `Lexuar nga ${item.recipients[0].initials}` : "Pa lexuar" : `Lexuar ${item.read_count}/${item.recipient_count}`}
                </span>
                : !item.read_at
                  ? <span className="inline-block rounded bg-[#0055FF] px-2 py-0.5 text-[11px] font-bold text-white">E RE</span>
                  : <span className="inline-block rounded border border-emerald-200 bg-emerald-50 px-2 py-0.5 text-[11px] text-emerald-700" title={`Lexuar: ${commentDate(item.read_at)}`}>Lexuar</span>}
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                {item.can_discuss && <Button type="button" size="sm" variant="outline"
                  className={`h-7 px-2 text-xs ${item.discussed_at ? "border-emerald-300 bg-emerald-50 text-emerald-800 hover:bg-emerald-100" : ""}`}
                  aria-pressed={Boolean(item.discussed_at)} disabled={savingDiscussion !== null}
                  title={item.discussed_at
                    ? ["Rihap komentin", item.discussed_by, commentDate(item.discussed_at)].filter(Boolean).join(" · ")
                    : "Shëno komentin si të diskutuar"}
                  onClick={() => void changeDiscussion(item)}>Diskutuar</Button>}
              </td>
              <td className="border border-slate-600 px-2 py-2 align-top">
                <div className="flex flex-col items-start gap-1">
                  <Button size="sm" variant="outline" className="h-7 px-2 text-xs" onClick={() => comments.open(item)}>{item.can_mark_read ? item.comment ? "Lexo komentin" : "Lexo simbolin" : "Shiko"}</Button>
                  {item.can_mark_read && !item.read_at && <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" disabled={reading === item.id} onClick={async () => {
                    setReading(item.id)
                    try { await comments.markRead(item) } catch { toast.error("Komenti nuk u shënua si i lexuar. Ringarko dhe provo përsëri.") } finally { setReading(null) }
                  }}><CheckCheck className="size-3.5" />Shëno si të lexuar</Button>}
                </div>
              </td>
            </tr>)}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function CommentViews() {
  const params = useSearchParams()
  const fromMira = params.get("tab") === "mira"
  const markerParams = new URLSearchParams(params.toString())
  markerParams.delete("tab")
  const miraParams = new URLSearchParams(markerParams)
  miraParams.delete("comment")
  miraParams.set("tab", "mira")
  const markerUrl = markerParams.size ? `/comments?${markerParams}` : "/comments"
  return <div className="w-full space-y-4">
    <h1 className="flex items-center gap-2 text-xl font-bold"><MessageCircle className="text-blue-600" />Simbolet dhe komentet</h1>
    <nav aria-label="Pamjet e komenteve" className="flex flex-wrap gap-2 border-b pb-2">
      <Button asChild size="sm" variant={fromMira ? "ghost" : "default"}>
        <Link href={markerUrl} scroll={false} aria-current={fromMira ? undefined : "page"}>Simbolet</Link>
      </Button>
      <Button asChild size="sm" variant={fromMira ? "default" : "ghost"}>
        <Link href={`/comments?${miraParams}`} scroll={false} aria-current={fromMira ? "page" : undefined}>Nga Mira</Link>
      </Button>
    </nav>
    {fromMira ? <MiraCommentInbox /> : <CommentsInbox />}
  </div>
}

export default function CommentsPage() {
  return <React.Suspense fallback={<p>Duke ngarkuar komentet…</p>}><CommentViews /></React.Suspense>
}
