"use client"

import * as React from "react"
import Link from "next/link"
import {
  BadgeCheck, Check, ChevronDown, ChevronRight, Forward, Loader2, Mail, MailOpen, Paperclip, PenSquare, RefreshCw,
  KeyRound, Reply, ReplyAll, Search, Send, X,
} from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { SHARED_MAIL_PENDING_EVENT } from "@/lib/shared-mailboxes"
import { cn } from "@/lib/utils"

type SendMode = "none" | "approval" | "direct"
type Mailbox = { id: string; email: string; display_name: string; send_mode: SendMode; is_approver: boolean; pending_count: number }
type Address = { name: string; address: string }
type Summary = {
  id: string
  subject: string
  from: Address
  to: Address[]
  received_at: string | null
  sent_at: string | null
  is_read: boolean
  has_attachments: boolean
  preview: string
  // Only in a search of all mailboxes: where the email is.
  mailbox_id?: string
  mailbox_email?: string
}
type FileInfo = { id: string; name: string; content_type: string; size: number }
type Message = Summary & { cc: Address[]; reply_to: Address[]; body_html: string; body_is_html: boolean; attachments: FileInfo[] }
type Folder = "inbox" | "sent" | "junk" | "deleted"
type View = Folder | "approvals"
type ComposeMode = "new" | "reply" | "reply_all" | "forward"
type Counts = Record<Folder, { unread: number; total: number }>
// As Outlook's search: the open folder, the whole mailbox, or every mailbox.
type SearchScope = "folder" | "mailbox" | "all"
const SEARCH_SCOPES: { value: SearchScope; label: string }[] = [
  { value: "folder", label: "Dosja aktuale" },
  { value: "mailbox", label: "Ky email" },
  { value: "all", label: "Të gjithë email-at" },
]

// Folder names and order as in Outlook classic.
const FOLDERS: { value: Folder; label: string }[] = [
  { value: "inbox", label: "Inbox" },
  { value: "sent", label: "Sent Items" },
  { value: "junk", label: "Junk Email" },
  { value: "deleted", label: "Deleted Items" },
]
const PAGE = 30
const MAX_FILES_BYTES = 3 * 1024 * 1024
const COUNTS_REFRESH_MS = 60_000
// Albanian names are written out: not every browser ships Albanian date formats (Chrome falls back to English).
const WEEKDAYS = ["E diel", "E hënë", "E martë", "E mërkurë", "E enjte", "E premte", "E shtunë"]
const WEEKDAYS_SHORT = ["Die", "Hën", "Mar", "Mër", "Enj", "Pre", "Sht"]
const MONTHS = ["janar", "shkurt", "mars", "prill", "maj", "qershor", "korrik", "gusht", "shtator", "tetor", "nëntor", "dhjetor"]
const pad = (n: number) => String(n).padStart(2, "0")
const timeOnly = { format: (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}` }
const dayMonthYear = { format: (d: Date) => `${pad(d.getDate())}.${pad(d.getMonth() + 1)}.${d.getFullYear()}` }
const weekdayLong = { format: (d: Date) => WEEKDAYS[d.getDay()] }
const weekdayShort = { format: (d: Date) => WEEKDAYS_SHORT[d.getDay()] }
const monthYear = { format: (d: Date) => `${MONTHS[d.getMonth()]} ${d.getFullYear()}` }
const dateShort = { format: (d: Date) => `${WEEKDAYS_SHORT[d.getDay()]} ${dayMonthYear.format(d)} ${timeOnly.format(d)}` }
const dateLong = {
  format: (d: Date) => `${WEEKDAYS[d.getDay()]}, ${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}, ora ${timeOnly.format(d)}`,
}
const AVATAR_COLORS = ["#c43e1c", "#0f6cbd", "#8764b8", "#038387", "#ca5010", "#4f6bed", "#986f0b", "#c239b3"]

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : fallback)
  return data as T
}

function sizeLabel(bytes: number) {
  if (bytes < 1024) return `${bytes} B`
  if (bytes < 1024 * 1024) return `${Math.round(bytes / 1024)} KB`
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`
}

function capitalize(text: string) {
  return text.charAt(0).toUpperCase() + text.slice(1)
}

function startOfDay(d: Date) {
  return new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime()
}

const DAY = 24 * 60 * 60 * 1000

// Outlook groups the list as Today, Yesterday, the weekdays of this week, then older periods.
function dateGroup(iso: string | null): string {
  if (!iso) return "Pa datë"
  const date = new Date(iso)
  const days = Math.round((startOfDay(new Date()) - startOfDay(date)) / DAY)
  if (days <= 0) return "Sot"
  if (days === 1) return "Dje"
  if (days < 7) return capitalize(weekdayLong.format(date))
  if (days < 14) return "Javën e kaluar"
  if (days < 31) return "Më herët këtë muaj"
  return capitalize(monthYear.format(date))
}

function listTime(iso: string | null): string {
  if (!iso) return ""
  const date = new Date(iso)
  const days = Math.round((startOfDay(new Date()) - startOfDay(date)) / DAY)
  if (days <= 0) return timeOnly.format(date)
  if (days < 7) return `${capitalize(weekdayShort.format(date))} ${timeOnly.format(date)}`
  return dayMonthYear.format(date)
}

function initials(a: Address) {
  const source = (a.name || a.address || "?").replace(/<.*>/, "").trim()
  const parts = source.split(/[\s._@-]+/).filter(Boolean)
  return ((parts[0]?.[0] ?? "?") + (parts.length > 1 ? parts[1][0] : "")).toUpperCase()
}

function avatarColor(a: Address) {
  const key = (a.address || a.name).toLowerCase()
  let hash = 0
  for (let i = 0; i < key.length; i += 1) hash = (hash * 31 + key.charCodeAt(i)) >>> 0
  return AVATAR_COLORS[hash % AVATAR_COLORS.length]
}

function Avatar({ address, size = 40 }: { address: Address; size?: number }) {
  return (
    <span
      className="flex shrink-0 items-center justify-center rounded-full font-semibold text-white"
      style={{ width: size, height: size, background: avatarColor(address), fontSize: size * 0.4 }}
      aria-hidden="true"
    >
      {initials(address)}
    </span>
  )
}

// The email's own HTML runs in a sandbox: no scripts, no forms, no access to PrimeFlow.
function messageDocument(message: Message) {
  const body = message.body_is_html
    ? message.body_html
    : `<pre style="white-space:pre-wrap;font:inherit">${message.body_html.replace(/[&<>]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;" })[c]!)}</pre>`
  return `<!doctype html><html><head><meta charset="utf-8"><base target="_blank">
<style>body{font-family:"Segoe UI",system-ui,sans-serif;font-size:14px;color:#242424;margin:16px;word-wrap:break-word}img{max-width:100%;height:auto}</style>
</head><body>${body}</body></html>`
}

function RibbonButton({ icon: Icon, label, onClick, disabled, primary }: {
  icon: typeof Mail
  label: string
  onClick: () => void
  disabled?: boolean
  primary?: boolean
}) {
  return (
    <button
      type="button"
      onClick={onClick}
      disabled={disabled}
      className={cn(
        "flex h-8 items-center gap-1.5 rounded px-2.5 text-[13px] whitespace-nowrap transition-colors disabled:pointer-events-none disabled:opacity-40",
        primary ? "bg-[#0f6cbd] text-white hover:bg-[#115ea3]" : "hover:bg-black/5 dark:hover:bg-white/10",
      )}
    >
      <Icon className={cn("size-4", !primary && "text-[#0f6cbd] dark:text-[#479ef5]")} /> {label}
    </button>
  )
}

function RibbonDivider() {
  return <span className="mx-1 h-6 w-px bg-border" aria-hidden="true" />
}

export function SharedMailboxes() {
  const { apiFetch } = useAuth()
  const [mailboxes, setMailboxes] = React.useState<Mailbox[] | null>(null)
  const [mailboxId, setMailboxId] = React.useState<string>("")
  const [view, setView] = React.useState<View>("inbox")
  const folder: Folder = view === "approvals" ? "inbox" : view
  const [collapsed, setCollapsed] = React.useState<Set<string>>(new Set())
  const [counts, setCounts] = React.useState<Record<string, Counts>>({})
  const [unreadOnly, setUnreadOnly] = React.useState(false)
  const [searchInput, setSearchInput] = React.useState("")
  const [search, setSearch] = React.useState("")
  const [searchScope, setSearchScope] = React.useState<SearchScope>("mailbox")
  const [messages, setMessages] = React.useState<Summary[]>([])
  const [hasMore, setHasMore] = React.useState(false)
  const [listLoading, setListLoading] = React.useState(false)
  const [listError, setListError] = React.useState<string | null>(null)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  // The mailbox of the selected email: another one than the open mailbox in a search of all mailboxes.
  const [selectedBoxId, setSelectedBoxId] = React.useState<string>("")
  const [message, setMessage] = React.useState<Message | null>(null)
  const [messageLoading, setMessageLoading] = React.useState(false)
  const [reloadKey, setReloadKey] = React.useState(0)
  const [compose, setCompose] = React.useState<ComposeMode | null>(null)
  const [canManage, setCanManage] = React.useState(false)

  React.useEffect(() => {
    void apiFetch("/shared-mailboxes/permissions", { cache: "no-store" })
      .then((r) => (r.ok ? r.json() : null))
      .then((p: { can_manage: boolean } | null) => setCanManage(Boolean(p?.can_manage)))
      .catch(() => setCanManage(false))
  }, [apiFetch])

  const manageLink = canManage && (
    <Button asChild variant="outline" size="sm">
      <Link href="/shared-mailbox-access"><KeyRound className="size-4" /> Qasja në email</Link>
    </Button>
  )

  const mailbox = mailboxes?.find((m) => m.id === mailboxId) ?? null
  const messageBoxId = selectedBoxId || mailboxId
  const messageBox = mailboxes?.find((m) => m.id === messageBoxId) ?? null
  const canWrite = Boolean(mailbox && mailbox.send_mode !== "none")
  const canAnswer = Boolean(messageBox && messageBox.send_mode !== "none")
  const searchingAll = Boolean(search) && searchScope === "all"
  const selectedSummary = messages.find((m) => m.id === selectedId) ?? null

  const loadMailboxes = React.useCallback(async () => {
    try {
      const data = await readJson<Mailbox[]>(await apiFetch("/shared-mailboxes", { cache: "no-store" }), "Mailbox-at nuk u ngarkuan.")
      setMailboxes(data)
      window.dispatchEvent(new Event(SHARED_MAIL_PENDING_EVENT))
      // A notification link opens /shared-mailboxes?mailbox=…&view=approvals.
      const params = new URLSearchParams(window.location.search)
      const wanted = params.get("mailbox")
      setMailboxId((current) => current || (data.some((m) => m.id === wanted) ? wanted! : data[0]?.id) || "")
      if (params.get("view") === "approvals") setView("approvals")
    } catch (e) {
      setMailboxes((prev) => prev ?? [])
      toast.error((e as Error).message)
    }
  }, [apiFetch])

  React.useEffect(() => {
    void loadMailboxes()
  }, [loadMailboxes])

  const loadCounts = React.useCallback(async (ids: string[]) => {
    const results = await Promise.all(ids.map(async (id) => {
      try {
        const response = await apiFetch(`/shared-mailboxes/${id}/folders`, { cache: "no-store" })
        return response.ok ? ([id, (await response.json()) as Counts] as const) : null
      } catch {
        return null
      }
    }))
    setCounts((prev) => {
      const next = { ...prev }
      for (const r of results) if (r) next[r[0]] = r[1]
      return next
    })
  }, [apiFetch])

  const mailboxIdsKey = mailboxes?.map((m) => m.id).join(",") ?? ""
  React.useEffect(() => {
    if (!mailboxIdsKey) return
    const ids = mailboxIdsKey.split(",")
    void loadCounts(ids)
    const timer = window.setInterval(() => {
      void loadCounts(ids)
      void loadMailboxes()
    }, COUNTS_REFRESH_MS)
    return () => window.clearInterval(timer)
  }, [loadCounts, loadMailboxes, mailboxIdsKey])

  const loadPage = React.useCallback(async (skip: number, signal?: AbortSignal) => {
    if (!mailboxId) return
    setListLoading(true)
    setListError(null)
    const params = new URLSearchParams({ folder, skip: String(skip), top: String(PAGE) })
    if (search) params.set("search", search)
    if (search && searchScope === "mailbox") params.set("scope", "mailbox")
    if (unreadOnly && !search) params.set("unread_only", "true")
    try {
      if (search && searchScope === "all") {
        const data = await readJson<{ messages: Summary[]; failed: string[] }>(
          await apiFetch(`/shared-mailboxes/search?${new URLSearchParams({ q: search })}`, { cache: "no-store", signal }),
          "Kërkimi nuk u krye.",
        )
        setMessages(data.messages)
        setHasMore(false)
        if (data.failed.length) toast.warning(`Nuk u kërkua në: ${data.failed.join(", ")}`)
        return
      }
      const data = await readJson<{ messages: Summary[]; has_more: boolean }>(
        await apiFetch(`/shared-mailboxes/${mailboxId}/messages?${params}`, { cache: "no-store", signal }),
        "Email-at nuk u ngarkuan.",
      )
      setMessages((prev) => (skip === 0 ? data.messages : [...prev, ...data.messages]))
      setHasMore(data.has_more)
    } catch (e) {
      if ((e as Error).name !== "AbortError") setListError((e as Error).message)
    } finally {
      if (!signal?.aborted) setListLoading(false)
    }
  }, [apiFetch, folder, mailboxId, search, searchScope, unreadOnly])

  React.useEffect(() => {
    if (view === "approvals") return
    const controller = new AbortController()
    setMessages([])
    setSelectedId(null)
    setSelectedBoxId("")
    setMessage(null)
    void loadPage(0, controller.signal)
    return () => controller.abort()
  }, [loadPage, reloadKey, view])

  function select(m: Summary) {
    setSelectedId(m.id)
    setSelectedBoxId(m.mailbox_id ?? "")
  }

  function adjustUnread(delta: number) {
    // A search outside the open folder can hold emails of any folder or mailbox: read the counts again.
    if (search && searchScope !== "folder") {
      if (mailboxes) void loadCounts(mailboxes.map((m) => m.id))
      return
    }
    setCounts((prev) => {
      const box = prev[mailboxId]
      if (!box) return prev
      return { ...prev, [mailboxId]: { ...box, [folder]: { ...box[folder], unread: Math.max(0, box[folder].unread + delta) } } }
    })
  }

  React.useEffect(() => {
    if (!selectedId || !messageBoxId) return
    const controller = new AbortController()
    setMessageLoading(true)
    setMessage(null)
    apiFetch(`/shared-mailboxes/${messageBoxId}/messages/${encodeURIComponent(selectedId)}`, { cache: "no-store", signal: controller.signal })
      .then((r) => readJson<Message>(r, "Email-i nuk u hap."))
      .then((data) => {
        setMessage(data)
        setMessages((prev) => prev.map((m) => {
          if (m.id !== data.id) return m
          if (!m.is_read) adjustUnread(-1)
          return { ...m, is_read: true }
        }))
      })
      .catch((e: Error) => {
        if (e.name !== "AbortError") toast.error(e.message)
      })
      .finally(() => {
        if (!controller.signal.aborted) setMessageLoading(false)
      })
    return () => controller.abort()
    // adjustUnread only reads the current mailbox and folder, which already re-run this effect.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [apiFetch, messageBoxId, selectedId])

  async function setRead(id: string, isRead: boolean) {
    const boxId = messages.find((m) => m.id === id)?.mailbox_id || mailboxId
    const response = await apiFetch(`/shared-mailboxes/${boxId}/messages/${encodeURIComponent(id)}/read`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ is_read: isRead }),
    })
    if (!response.ok) {
      toast.error(isRead ? "Nuk u shënua si i lexuar." : "Nuk u shënua si i palexuar.")
      return
    }
    const before = messages.find((m) => m.id === id)
    if (before && before.is_read !== isRead) adjustUnread(isRead ? -1 : 1)
    setMessages((prev) => prev.map((m) => (m.id === id ? { ...m, is_read: isRead } : m)))
    setMessage((prev) => (prev && prev.id === id ? { ...prev, is_read: isRead } : prev))
  }

  async function download(file: FileInfo) {
    if (!message) return
    const response = await apiFetch(
      `/shared-mailboxes/${messageBoxId}/messages/${encodeURIComponent(message.id)}/attachments/${encodeURIComponent(file.id)}`,
    )
    if (!response.ok) {
      toast.error("Bashkëngjitja nuk u shkarkua.")
      return
    }
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement("a")
    link.href = url
    link.download = file.name
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
  }

  function open(boxId: string, next: View) {
    setMailboxId(boxId)
    setView(next)
    setSearch("")
    setSearchInput("")
  }

  function refresh() {
    setReloadKey((k) => k + 1)
    if (mailboxes) void loadCounts(mailboxes.map((m) => m.id))
    void loadMailboxes()
  }

  if (mailboxes === null) {
    return <div className="flex items-center gap-2 p-6 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Duke ngarkuar…</div>
  }
  if (mailboxes.length === 0) {
    return (
      <div className="rounded-lg border p-8 text-center">
        <Mail className="mx-auto mb-3 size-8 text-muted-foreground" />
        <p className="font-medium">Nuk ke qasje në asnjë email të përbashkët.</p>
        <p className="mt-1 text-sm text-muted-foreground">Qasjen ta jep një menaxher i email-ave të përbashkët.</p>
        {manageLink && <div className="mt-4">{manageLink}</div>}
      </div>
    )
  }

  // Group the list by day, keeping the server's newest-first order.
  const groups: { label: string; items: Summary[] }[] = []
  for (const m of messages) {
    const label = search ? (searchingAll ? "Rezultatet në të gjithë email-at" : "Rezultatet") : dateGroup(m.received_at || m.sent_at)
    const last = groups[groups.length - 1]
    if (last?.label === label) last.items.push(m)
    else groups.push({ label, items: [m] })
  }
  const readTarget = message ?? selectedSummary

  return (
    <div className="flex h-[calc(100vh-7rem)] min-h-[520px] flex-col overflow-hidden rounded-md border bg-background text-sm">
      {/* Ribbon */}
      <div className="flex flex-wrap items-center gap-0.5 border-b bg-[#f5f5f5] px-2 py-1.5 dark:bg-muted/40">
        {canWrite && <RibbonButton primary icon={PenSquare} label="Email i ri" onClick={() => setCompose("new")} />}
        {canWrite && <RibbonDivider />}
        {canAnswer && view !== "approvals" && (
          <>
            <RibbonButton icon={Reply} label="Reply" disabled={!message} onClick={() => setCompose("reply")} />
            <RibbonButton icon={ReplyAll} label="Reply All" disabled={!message} onClick={() => setCompose("reply_all")} />
            <RibbonButton icon={Forward} label="Forward" disabled={!message} onClick={() => setCompose("forward")} />
            <RibbonDivider />
          </>
        )}
        {view !== "approvals" && (
          <RibbonButton
            icon={readTarget?.is_read === false ? MailOpen : Mail}
            label={readTarget?.is_read === false ? "Shëno si të lexuar" : "Shëno si të palexuar"}
            disabled={!readTarget}
            onClick={() => readTarget && void setRead(readTarget.id, !readTarget.is_read)}
          />
        )}
        <RibbonButton icon={RefreshCw} label="Rifresko" onClick={refresh} />
        {manageLink && <><RibbonDivider />{manageLink}</>}
        {view !== "approvals" && (
          <form
            className="ml-auto flex items-center"
            onSubmit={(e) => {
              e.preventDefault()
              setSearch(searchInput.trim())
            }}
          >
            <div className="flex h-8 items-center overflow-hidden rounded-md border bg-background focus-within:ring-2 focus-within:ring-[#0f6cbd]/40">
              <select
                value={searchScope}
                onChange={(e) => setSearchScope(e.target.value as SearchScope)}
                aria-label="Ku të kërkohet"
                className="h-full cursor-pointer border-r bg-[#f5f5f5] px-2 text-[13px] outline-none dark:bg-muted"
              >
                {SEARCH_SCOPES.map((s) => <option key={s.value} value={s.value}>{s.label}</option>)}
              </select>
              <div className="relative">
                <Search className="pointer-events-none absolute top-1/2 left-2 size-4 -translate-y-1/2 text-muted-foreground" />
                <Input
                  value={searchInput}
                  onChange={(e) => setSearchInput(e.target.value)}
                  placeholder={
                    searchScope === "all" ? "Kërko në të gjithë email-at"
                      : searchScope === "mailbox" ? `Kërko në ${mailbox?.email ?? "këtë email"}`
                        : `Kërko te ${FOLDERS.find((f) => f.value === folder)?.label}`
                  }
                  className="h-full w-64 rounded-none border-0 bg-transparent pl-8 shadow-none focus-visible:ring-0"
                />
              </div>
            </div>
            {search && (
              <Button type="button" size="icon-sm" variant="ghost" aria-label="Pastro kërkimin" onClick={() => { setSearch(""); setSearchInput("") }}>
                <X className="size-4" />
              </Button>
            )}
          </form>
        )}
      </div>

      <div className="grid min-h-0 flex-1 grid-cols-[230px_minmax(300px,400px)_1fr]">
        {/* Folder pane */}
        <nav className="min-h-0 overflow-y-auto border-r bg-[#fafafa] py-2 dark:bg-muted/20" aria-label="Mailbox-at">
          {mailboxes.map((box) => {
            const isCollapsed = collapsed.has(box.id)
            const boxCounts = counts[box.id]
            const showApprovals = box.is_approver || box.send_mode === "approval"
            return (
              <div key={box.id} className="mb-2">
                <button
                  type="button"
                  className="flex w-full items-center gap-1 px-2 py-1 text-left text-[15px] hover:bg-black/5 dark:hover:bg-white/10"
                  onClick={() => setCollapsed((prev) => {
                    const next = new Set(prev)
                    if (next.has(box.id)) next.delete(box.id)
                    else next.add(box.id)
                    return next
                  })}
                  title={box.display_name}
                >
                  {isCollapsed ? <ChevronRight className="size-4 shrink-0" /> : <ChevronDown className="size-4 shrink-0" />}
                  <span className="truncate">{box.email}</span>
                </button>
                {!isCollapsed && (
                  <ul>
                    {FOLDERS.map((f) => {
                      const unread = boxCounts?.[f.value]?.unread ?? 0
                      // Outlook shows unread for Inbox/Deleted and the item count for Junk.
                      const badge = f.value === "junk" ? boxCounts?.junk.total ?? 0 : f.value === "sent" ? 0 : unread
                      const active = box.id === mailboxId && view === f.value
                      return (
                        <li key={f.value}>
                          <button
                            type="button"
                            onClick={() => open(box.id, f.value)}
                            className={cn(
                              "flex w-full items-center py-1 pr-3 pl-8 text-left text-[13px] hover:bg-black/5 dark:hover:bg-white/10",
                              active && "bg-[#cfe4fa] font-semibold hover:bg-[#cfe4fa] dark:bg-[#0f6cbd]/40",
                              unread > 0 && f.value !== "junk" && "font-semibold",
                            )}
                          >
                            <span className="truncate">{f.label}</span>
                            {badge > 0 && (
                              <span className={cn("ml-auto pl-2 text-xs", f.value === "junk" ? "text-muted-foreground" : "font-semibold text-[#0f6cbd] dark:text-[#479ef5]")}>
                                {f.value === "junk" ? `[${badge}]` : badge}
                              </span>
                            )}
                          </button>
                        </li>
                      )
                    })}
                    {showApprovals && (
                      <li>
                        <button
                          type="button"
                          onClick={() => open(box.id, "approvals")}
                          className={cn(
                            "flex w-full items-center gap-1.5 py-1 pr-3 pl-8 text-left text-[13px] hover:bg-black/5 dark:hover:bg-white/10",
                            box.id === mailboxId && view === "approvals" && "bg-[#cfe4fa] font-semibold hover:bg-[#cfe4fa] dark:bg-[#0f6cbd]/40",
                            box.pending_count > 0 && "font-semibold",
                          )}
                        >
                          <BadgeCheck className="size-3.5 text-[#0f6cbd] dark:text-[#479ef5]" />
                          <span className="truncate">Për aprovim</span>
                          {box.pending_count > 0 && (
                            <span className="ml-auto rounded-full bg-[#c50f1f] px-1.5 text-xs text-white">{box.pending_count}</span>
                          )}
                        </button>
                      </li>
                    )}
                  </ul>
                )}
              </div>
            )
          })}
        </nav>

        {view === "approvals" && mailbox ? (
          <div className="col-span-2 flex min-h-0">
            <Approvals key={mailbox.id} mailbox={mailbox} onChanged={() => void loadMailboxes()} />
          </div>
        ) : (
          <>
            {/* Message list */}
            <div className="flex min-h-0 flex-col border-r">
              <div className="flex items-center gap-4 border-b px-3 pt-2">
                {[{ value: false, label: "Të gjitha" }, { value: true, label: "Të palexuara" }].map((tab) => (
                  <button
                    key={tab.label}
                    type="button"
                    onClick={() => setUnreadOnly(tab.value)}
                    disabled={Boolean(search)}
                    className={cn(
                      "-mb-px border-b-2 pb-1.5 text-[14px] disabled:opacity-50",
                      unreadOnly === tab.value ? "border-[#0f6cbd] font-semibold" : "border-transparent text-muted-foreground hover:text-foreground",
                    )}
                  >
                    {tab.label}
                  </button>
                ))}
                <span className="ml-auto pb-1.5 text-xs text-muted-foreground">Sipas datës ↓</span>
              </div>
              <div className="min-h-0 flex-1 overflow-y-auto">
                {listError && <p className="p-4 text-sm text-destructive">{listError}</p>}
                {!listError && !listLoading && messages.length === 0 && (
                  <p className="p-6 text-center text-sm text-muted-foreground">
                    {search ? "Asnjë rezultat." : unreadOnly ? "Nuk ka email të palexuar." : "Nuk ka asgjë këtu."}
                  </p>
                )}
                {groups.map((group) => (
                  <section key={group.label}>
                    <h3 className="sticky top-0 z-10 flex items-center gap-1 border-b bg-[#f0f0f0] px-3 py-1 text-xs font-semibold dark:bg-muted">
                      <ChevronDown className="size-3" /> {group.label}
                    </h3>
                    {group.items.map((m) => {
                      const person = folder === "sent"
                        ? m.to.map((t) => t.name || t.address).join("; ")
                        : m.from.name || m.from.address
                      const selected = selectedId === m.id && (m.mailbox_id ?? "") === selectedBoxId
                      return (
                        <div
                          key={`${m.mailbox_id ?? ""}${m.id}`}
                          role="button"
                          tabIndex={0}
                          onClick={() => select(m)}
                          onKeyDown={(e) => {
                            if (e.key === "Enter" || e.key === " ") {
                              e.preventDefault()
                              select(m)
                            }
                          }}
                          className={cn(
                            "group relative cursor-default border-b border-l-4 py-2 pr-3 pl-3 outline-none focus-visible:ring-2 focus-visible:ring-[#0f6cbd]",
                            m.is_read ? "border-l-transparent" : "border-l-[#0f6cbd]",
                            selected ? "bg-[#cfe4fa] dark:bg-[#0f6cbd]/40" : "hover:bg-[#f5f5f5] dark:hover:bg-white/5",
                          )}
                        >
                          <div className="flex items-center gap-2">
                            <span className={cn("truncate text-[15px]", !m.is_read && "font-semibold")}>{person || "(pa dërgues)"}</span>
                            <button
                              type="button"
                              className="ml-auto hidden shrink-0 rounded p-0.5 hover:bg-black/10 group-hover:block"
                              title={m.is_read ? "Shëno si të palexuar" : "Shëno si të lexuar"}
                              aria-label={m.is_read ? "Shëno si të palexuar" : "Shëno si të lexuar"}
                              onClick={(e) => {
                                e.stopPropagation()
                                void setRead(m.id, !m.is_read)
                              }}
                            >
                              {m.is_read ? <Mail className="size-3.5" /> : <MailOpen className="size-3.5" />}
                            </button>
                          </div>
                          <div className="flex items-center gap-2">
                            <span className={cn("truncate text-[13px]", !m.is_read && "font-semibold text-[#0f6cbd] dark:text-[#479ef5]")}>
                              {m.subject || "(pa subjekt)"}
                            </span>
                            {m.has_attachments && <Paperclip className="size-3 shrink-0 text-muted-foreground" />}
                            <span className={cn("ml-auto shrink-0 text-xs", !m.is_read ? "font-semibold text-[#0f6cbd] dark:text-[#479ef5]" : "text-muted-foreground")}>
                              {listTime(m.received_at || m.sent_at)}
                            </span>
                          </div>
                          <div className="truncate text-xs text-muted-foreground">{m.preview || " "}</div>
                          {m.mailbox_email && (
                            <div className="mt-0.5 truncate text-[11px] font-medium text-[#0f6cbd] dark:text-[#479ef5]">{m.mailbox_email}</div>
                          )}
                        </div>
                      )
                    })}
                  </section>
                ))}
                {listLoading && <div className="flex justify-center p-3"><Loader2 className="size-4 animate-spin text-muted-foreground" /></div>}
                {hasMore && !listLoading && (
                  <div className="p-2"><Button variant="ghost" className="w-full" onClick={() => void loadPage(messages.length)}>Shfaq më shumë</Button></div>
                )}
              </div>
            </div>

            {/* Reading pane */}
            <div className="flex min-h-0 flex-col">
              {!selectedId && (
                <div className="m-auto flex flex-col items-center gap-2 text-muted-foreground">
                  <Mail className="size-10 opacity-40" />
                  <span>Zgjidh një email për ta lexuar.</span>
                </div>
              )}
              {selectedId && messageLoading && <div className="m-auto"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>}
              {message && (
                <>
                  <div className="space-y-3 border-b px-5 pt-4 pb-3">
                    <h2 className="text-xl leading-snug">{message.subject || "(pa subjekt)"}</h2>
                    <div className="flex items-start gap-3">
                      <Avatar address={message.from} size={44} />
                      <div className="min-w-0 flex-1 text-[13px]">
                        <div className="truncate text-[15px]">
                          {message.from.name || message.from.address}
                          {message.from.name && <span className="text-muted-foreground"> &lt;{message.from.address}&gt;</span>}
                        </div>
                        {message.to.length > 0 && <div className="truncate"><span className="text-muted-foreground">Për </span>{message.to.map((t) => t.name || t.address).join("; ")}</div>}
                        {message.cc.length > 0 && <div className="truncate"><span className="text-muted-foreground">Cc </span>{message.cc.map((t) => t.name || t.address).join("; ")}</div>}
                      </div>
                      <div className="flex shrink-0 flex-col items-end gap-1.5">
                        {canAnswer && (
                          <div className="flex overflow-hidden rounded border bg-background">
                            {([
                              { mode: "reply", label: "Reply", icon: Reply },
                              { mode: "reply_all", label: "Reply All", icon: ReplyAll },
                              { mode: "forward", label: "Forward", icon: Forward },
                            ] as const).map((b, i) => (
                              <button
                                key={b.mode}
                                type="button"
                                onClick={() => setCompose(b.mode)}
                                className={cn("flex items-center gap-1.5 px-3 py-1.5 text-[13px] hover:bg-black/5 dark:hover:bg-white/10", i > 0 && "border-l")}
                              >
                                <b.icon className="size-4 text-[#0f6cbd] dark:text-[#479ef5]" /> {b.label}
                              </button>
                            ))}
                          </div>
                        )}
                        {(message.received_at || message.sent_at) && (
                          <span className="text-xs text-muted-foreground" title={dateLong.format(new Date((message.received_at || message.sent_at)!))}>
                            {dateShort.format(new Date((message.received_at || message.sent_at)!))}
                          </span>
                        )}
                      </div>
                    </div>
                    {message.attachments.length > 0 && (
                      <div className="flex flex-wrap gap-2">
                        {message.attachments.map((f) => (
                          <button
                            key={f.id}
                            type="button"
                            onClick={() => void download(f)}
                            className="flex items-center gap-2 rounded border px-2.5 py-1.5 text-left text-xs hover:bg-black/5 dark:hover:bg-white/10"
                          >
                            <Paperclip className="size-4 text-muted-foreground" />
                            <span>
                              <span className="block max-w-48 truncate">{f.name}</span>
                              <span className="text-muted-foreground">{sizeLabel(f.size)}</span>
                            </span>
                          </button>
                        ))}
                      </div>
                    )}
                  </div>
                  <iframe
                    title="Përmbajtja e email-it"
                    sandbox="allow-popups allow-popups-to-escape-sandbox"
                    referrerPolicy="no-referrer"
                    className="min-h-0 w-full flex-1 bg-white"
                    srcDoc={messageDocument(message)}
                  />
                </>
              )}
            </div>
          </>
        )}
      </div>

      {compose && mailbox && messageBox && (
        <ComposeDialog
          mode={compose}
          mailbox={compose === "new" ? mailbox : messageBox}
          original={compose === "new" ? null : message}
          onClose={() => setCompose(null)}
          onSent={(pending) => {
            setCompose(null)
            if (pending) void loadMailboxes()
            else if (view === "sent") setReloadKey((k) => k + 1)
          }}
        />
      )}
    </div>
  )
}

function ComposeDialog({ mode, mailbox, original, onClose, onSent }: {
  mode: ComposeMode
  mailbox: Mailbox
  original: Message | null
  onClose: () => void
  onSent: (pending: boolean) => void
}) {
  const { apiFetch } = useAuth()
  const [to, setTo] = React.useState("")
  const [cc, setCc] = React.useState("")
  const [bcc, setBcc] = React.useState("")
  const [subject, setSubject] = React.useState("")
  const [body, setBody] = React.useState("")
  const [files, setFiles] = React.useState<File[]>([])
  const [sending, setSending] = React.useState(false)

  const titles: Record<ComposeMode, string> = {
    new: "Email i ri",
    reply: "Përgjigju",
    reply_all: "Përgjigju të gjithëve",
    forward: "Përcille",
  }
  const showTo = mode === "new" || mode === "forward"
  const filesBytes = files.reduce((sum, f) => sum + f.size, 0)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    if (filesBytes > MAX_FILES_BYTES) {
      toast.error("Bashkëngjitjet bashkë mund të jenë deri në 3 MB.")
      return
    }
    const form = new FormData()
    form.set("body", body)
    form.set("cc", cc)
    if (showTo) form.set("to", to)
    files.forEach((f) => form.append("files", f))
    let path = `/shared-mailboxes/${mailbox.id}/send`
    if (mode === "new") {
      form.set("subject", subject)
      form.set("bcc", bcc)
    } else {
      form.set("mode", mode)
      path = `/shared-mailboxes/${mailbox.id}/messages/${encodeURIComponent(original!.id)}/respond`
    }
    setSending(true)
    try {
      const result = await readJson<{ status: string }>(await apiFetch(path, { method: "POST", body: form }), "Email-i nuk u dërgua.")
      const pending = result.status === "pending"
      toast.success(pending ? "U dërgua për aprovim. Dërgohet kur ta aprovojë përgjegjësi." : `U dërgua nga ${mailbox.email}`)
      onSent(pending)
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setSending(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !sending && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>{titles[mode]}</DialogTitle>
          <DialogDescription>
            Nga <strong>{mailbox.email}</strong>
            {mailbox.send_mode === "approval" && <> · dërgohet pasi ta aprovojë përgjegjësi</>}
            {original && mode !== "new" && <> · {original.subject || "(pa subjekt)"}</>}
            {(mode === "reply" || mode === "reply_all") && original && <> · për {original.from.address}</>}
          </DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          {showTo && (
            <div className="space-y-1">
              <Label htmlFor="sm-to">Për</Label>
              <Input id="sm-to" value={to} onChange={(e) => setTo(e.target.value)} placeholder="emri@domain.com, tjetri@domain.com" required />
            </div>
          )}
          <div className="space-y-1">
            <Label htmlFor="sm-cc">Cc</Label>
            <Input id="sm-cc" value={cc} onChange={(e) => setCc(e.target.value)} />
          </div>
          {mode === "new" && (
            <>
              <div className="space-y-1">
                <Label htmlFor="sm-bcc">Bcc</Label>
                <Input id="sm-bcc" value={bcc} onChange={(e) => setBcc(e.target.value)} />
              </div>
              <div className="space-y-1">
                <Label htmlFor="sm-subject">Subjekti</Label>
                <Input id="sm-subject" value={subject} onChange={(e) => setSubject(e.target.value)} required maxLength={500} />
              </div>
            </>
          )}
          <div className="space-y-1">
            <Label htmlFor="sm-body">Teksti</Label>
            <Textarea id="sm-body" value={body} onChange={(e) => setBody(e.target.value)} rows={10} autoFocus />
            {mode !== "new" && <p className="text-xs text-muted-foreground">Email-i origjinal shtohet vetë poshtë tekstit tënd.</p>}
          </div>
          <div className="space-y-1">
            <Label htmlFor="sm-files">Bashkëngjitje (deri në 3 MB gjithsej)</Label>
            <Input id="sm-files" type="file" multiple onChange={(e) => setFiles(Array.from(e.target.files ?? []))} />
            {files.length > 0 && (
              <p className={cn("text-xs", filesBytes > MAX_FILES_BYTES ? "text-destructive" : "text-muted-foreground")}>
                {files.length} skedarë · {sizeLabel(filesBytes)}
              </p>
            )}
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose} disabled={sending}>Anulo</Button>
            <Button type="submit" disabled={sending}>
              {sending ? <Loader2 className="size-4 animate-spin" /> : <Send className="size-4" />}
              {mailbox.send_mode === "approval" ? " Dërgo për aprovim" : " Dërgo"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

type Outgoing = {
  id: string
  kind: ComposeMode
  status: "pending" | "sending" | "sent" | "rejected" | "cancelled"
  author_name: string
  source_subject: string | null
  source_from: string | null
  to: string[]
  cc: string[]
  bcc: string[]
  subject: string
  body: string
  attachments: { index: number; name: string; size: number }[]
  created_at: string
  decided_by_name: string | null
  decided_at: string | null
  decision_note: string | null
  can_decide: boolean
  can_cancel: boolean
}

const KIND_LABEL: Record<ComposeMode, string> = {
  new: "Email i ri",
  reply: "Përgjigje",
  reply_all: "Përgjigje të gjithëve",
  forward: "Përcjellje",
}
const STATUS: Record<Outgoing["status"], { label: string; className: string }> = {
  pending: { label: "Në pritje", className: "bg-amber-100 text-amber-800" },
  sending: { label: "Po dërgohet", className: "bg-blue-100 text-blue-800" },
  sent: { label: "Aprovuar · dërguar", className: "bg-green-100 text-green-800" },
  rejected: { label: "Refuzuar", className: "bg-red-100 text-red-800" },
  cancelled: { label: "Anuluar", className: "bg-muted text-muted-foreground" },
}

function itemTitle(o: Outgoing) {
  if (o.kind === "new") return o.subject || "(pa subjekt)"
  const prefix = o.kind === "forward" ? "Fw: " : "Re: "
  return prefix + (o.source_subject || "(pa subjekt)")
}

function Approvals({ mailbox, onChanged }: { mailbox: Mailbox; onChanged: () => void }) {
  const { apiFetch } = useAuth()
  const [items, setItems] = React.useState<Outgoing[] | null>(null)
  const [selectedId, setSelectedId] = React.useState<string | null>(null)
  const [busy, setBusy] = React.useState(false)
  const [rejecting, setRejecting] = React.useState(false)
  const [note, setNote] = React.useState("")
  const base = `/shared-mailboxes/${mailbox.id}/outgoing`

  const load = React.useCallback(async () => {
    try {
      const data = await readJson<Outgoing[]>(await apiFetch(base, { cache: "no-store" }), "Lista nuk u ngarkua.")
      setItems(data)
      setSelectedId((current) => (data.some((o) => o.id === current) ? current : data[0]?.id ?? null))
    } catch (e) {
      setItems([])
      toast.error((e as Error).message)
    }
  }, [apiFetch, base])

  React.useEffect(() => {
    void load()
  }, [load])

  const item = items?.find((o) => o.id === selectedId) ?? null

  async function act(action: "approve" | "reject" | "cancel", body?: object) {
    if (!item) return
    setBusy(true)
    try {
      await readJson(await apiFetch(`${base}/${item.id}/${action}`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body ?? {}),
      }), "Veprimi dështoi.")
      toast.success(action === "approve" ? `U aprovua dhe u dërgua nga ${mailbox.email}` : action === "reject" ? "U refuzua." : "U anulua.")
      setRejecting(false)
      setNote("")
      await load()
      onChanged()
    } catch (e) {
      toast.error((e as Error).message)
      await load()
    } finally {
      setBusy(false)
    }
  }

  async function download(index: number, name: string) {
    if (!item) return
    const response = await apiFetch(`${base}/${item.id}/attachments/${index}`)
    if (!response.ok) {
      toast.error("Bashkëngjitja nuk u shkarkua.")
      return
    }
    const url = URL.createObjectURL(await response.blob())
    const link = document.createElement("a")
    link.href = url
    link.download = name
    link.click()
    window.setTimeout(() => URL.revokeObjectURL(url), 10_000)
  }

  if (items === null) {
    return <div className="flex flex-1 items-center justify-center"><Loader2 className="size-5 animate-spin text-muted-foreground" /></div>
  }

  return (
    <div className="grid min-h-0 flex-1 grid-cols-[minmax(280px,380px)_1fr] overflow-hidden">
      <div className="min-h-0 overflow-y-auto border-r">
        {items.length === 0 && (
          <p className="p-4 text-sm text-muted-foreground">
            {mailbox.is_approver ? "Nuk ka email-e që presin aprovim." : "Nuk ke dërguar ende email për aprovim."}
          </p>
        )}
        {items.map((o) => (
          <button
            key={o.id}
            type="button"
            onClick={() => setSelectedId(o.id)}
            className={cn(
              "block w-full border-b px-3 py-2 text-left hover:bg-accent",
              selectedId === o.id && "bg-accent",
              o.can_decide && "border-l-4 border-l-primary",
            )}
          >
            <div className="flex items-center gap-2">
              <span className="truncate text-sm font-medium">{o.author_name}</span>
              <span className={cn("ml-auto shrink-0 rounded px-1.5 text-xs", STATUS[o.status].className)}>{STATUS[o.status].label}</span>
            </div>
            <div className="truncate text-sm">{itemTitle(o)}</div>
            <div className="truncate text-xs text-muted-foreground">
              {KIND_LABEL[o.kind]} · {dateShort.format(new Date(o.created_at))}
            </div>
          </button>
        ))}
      </div>

      <div className="flex min-h-0 flex-col overflow-y-auto">
        {!item ? (
          <div className="m-auto text-sm text-muted-foreground">Zgjidh një email.</div>
        ) : (
          <div className="space-y-4 p-4">
            <div className="space-y-1">
              <div className="flex flex-wrap items-center gap-2">
                <h2 className="text-lg font-semibold">{itemTitle(item)}</h2>
                <span className={cn("rounded px-1.5 text-xs", STATUS[item.status].className)}>{STATUS[item.status].label}</span>
              </div>
              <div className="text-sm">
                <div><span className="text-muted-foreground">Shkruar nga: </span>{item.author_name} · {dateLong.format(new Date(item.created_at))}</div>
                <div><span className="text-muted-foreground">Lloji: </span>{KIND_LABEL[item.kind]}{item.source_from ? ` · email-i origjinal nga ${item.source_from}` : ""}</div>
                <div><span className="text-muted-foreground">Nga: </span>{mailbox.email}</div>
                {item.to.length > 0 && <div><span className="text-muted-foreground">Për: </span>{item.to.join(", ")}</div>}
                {(item.kind === "reply" || item.kind === "reply_all") && (
                  <div className="text-xs text-muted-foreground">
                    {item.kind === "reply" ? "Përgjigjja shkon te dërguesi i email-it origjinal." : "Përgjigjja shkon te të gjithë marrësit e email-it origjinal."}
                  </div>
                )}
                {item.cc.length > 0 && <div><span className="text-muted-foreground">Cc: </span>{item.cc.join(", ")}</div>}
                {item.bcc.length > 0 && <div><span className="text-muted-foreground">Bcc: </span>{item.bcc.join(", ")}</div>}
              </div>
            </div>

            <div className="whitespace-pre-wrap rounded-md border bg-muted/30 p-3 text-sm">{item.body || <span className="text-muted-foreground">(pa tekst)</span>}</div>
            {item.kind !== "new" && <p className="text-xs text-muted-foreground">Email-i origjinal shtohet vetë poshtë këtij teksti kur dërgohet.</p>}

            {item.attachments.length > 0 && (
              <div className="flex flex-wrap gap-2">
                {item.attachments.map((a) => (
                  <Button key={a.index} size="sm" variant="outline" onClick={() => void download(a.index, a.name)}>
                    <Paperclip className="size-3" /> {a.name} <span className="text-muted-foreground">({sizeLabel(a.size)})</span>
                  </Button>
                ))}
              </div>
            )}

            {item.decided_at && item.status !== "cancelled" && (
              <div className="rounded-md border p-3 text-sm">
                <div>
                  {item.status === "sent" ? "Aprovuar" : "Refuzuar"} nga <strong>{item.decided_by_name}</strong> · {dateLong.format(new Date(item.decided_at))}
                </div>
                {item.decision_note && <div className="mt-1"><span className="text-muted-foreground">Komenti: </span>{item.decision_note}</div>}
              </div>
            )}

            {item.can_decide && !rejecting && (
              <div className="flex gap-2">
                <Button disabled={busy} onClick={() => void act("approve")}>
                  {busy ? <Loader2 className="size-4 animate-spin" /> : <Check className="size-4" />} Aprovo dhe dërgo
                </Button>
                <Button variant="outline" disabled={busy} onClick={() => setRejecting(true)}><X className="size-4" /> Refuzo</Button>
              </div>
            )}
            {item.can_decide && rejecting && (
              <div className="space-y-2">
                <Label htmlFor="sm-reject-note">Arsyeja e refuzimit (e sheh autori)</Label>
                <Textarea id="sm-reject-note" value={note} onChange={(e) => setNote(e.target.value)} rows={3} maxLength={2000} autoFocus />
                <div className="flex gap-2">
                  <Button variant="destructive" disabled={busy} onClick={() => void act("reject", { note })}>
                    {busy && <Loader2 className="size-4 animate-spin" />} Refuzo
                  </Button>
                  <Button variant="ghost" disabled={busy} onClick={() => setRejecting(false)}>Kthehu</Button>
                </div>
              </div>
            )}
            {item.can_cancel && (
              <Button variant="outline" disabled={busy} onClick={() => void act("cancel")}><X className="size-4" /> Anulo</Button>
            )}
          </div>
        )}
      </div>
    </div>
  )
}
