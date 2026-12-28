"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"

const endpoint = "/admin/primeflow-1h-reports/staff-discord/open-points"

type Message = {
  author: string
  content: string
  attachments: string[]
  created_at: string
  url: string
}

type Point = {
  id: string
  waiting_for: "ga" | "staff"
  original: Message
  reply: Message | null
  can_close: boolean
}

type OpenPoints = { available: boolean; points: Point[] }

function DiscordMessage({ message }: { message: Message }) {
  return (
    <div className="min-w-0 text-sm">
      <a href={message.url} target="_blank" rel="noreferrer" className="font-medium underline">
        {message.author} · {new Intl.DateTimeFormat("sq-AL", {
          dateStyle: "short", timeStyle: "short", timeZone: "Europe/Budapest",
        }).format(new Date(message.created_at))}
      </a>
      {message.content && <p className="whitespace-pre-wrap break-words">{message.content}</p>}
      {message.attachments.length > 0 && <p className="break-words text-muted-foreground">{message.attachments.join(", ")}</p>}
    </div>
  )
}

export function GaStaffOpenPoints() {
  const { apiFetch, user } = useAuth()
  const [data, setData] = useState<OpenPoints | null>(null)
  const [loadFailed, setLoadFailed] = useState(false)
  const [closing, setClosing] = useState<string | null>(null)
  const request = useRef<AbortController | null>(null)

  const refresh = useCallback(async () => {
    request.current?.abort()
    const controller = new AbortController()
    request.current = controller
    try {
      const response = await apiFetch(endpoint, { signal: controller.signal, cache: "no-store" })
      if (!response.ok) throw new Error()
      const next: OpenPoints = await response.json()
      if (!controller.signal.aborted) {
        setData(next)
        setLoadFailed(false)
      }
    } catch {
      if (!controller.signal.aborted) setLoadFailed(true)
    }
  }, [apiFetch])

  useEffect(() => {
    if (!user?.id) return
    const reload = () => { void refresh() }
    reload()
    const interval = window.setInterval(reload, 60_000)
    window.addEventListener("focus", reload)
    return () => {
      request.current?.abort()
      window.clearInterval(interval)
      window.removeEventListener("focus", reload)
    }
  }, [refresh, user?.id])

  async function close(point: Point) {
    setClosing(point.id)
    try {
      const response = await apiFetch(`${endpoint}/close`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ message_id: point.id }),
      })
      if (!response.ok) throw new Error()
      request.current?.abort()
      setData((previous) => previous && { ...previous, points: previous.points.filter((item) => item.id !== point.id) })
      await refresh()
    } catch {
      toast.error("Pika nuk u mbyll. Provo përsëri.")
    } finally {
      setClosing(null)
    }
  }

  if (!user) return null

  return (
    <details open className="rounded-lg border print:hidden">
      <summary className="cursor-pointer px-4 py-3 font-semibold">
        Pika të hapura nga stafi për GA{data?.available ? ` (${data.points.length})` : ""}
      </summary>
      <div className="border-t p-4">
        {loadFailed && <p role="alert" className="text-sm text-destructive">Pikat nuk u rifreskuan.</p>}
        {!data && !loadFailed && <p role="status" className="text-sm text-muted-foreground">Po ngarkohen pikat…</p>}
        {data && !data.available && <p className="text-sm text-muted-foreground">Burimi i Discord-it nuk është i disponueshëm.</p>}
        {data?.available && !data.points.length && <p className="text-sm text-muted-foreground">Nuk ka pika të hapura.</p>}
        {!!data?.points.length && (
          <ul className="divide-y">
            {data.points.map((point) => (
              <li key={point.id} className="grid gap-3 py-3 first:pt-0 last:pb-0 sm:grid-cols-[minmax(0,1fr)_auto]">
                <div className="min-w-0 space-y-2">
                  <div className="text-sm font-semibold">{point.waiting_for === "ga" ? "Pret GA" : "Pret stafin"}</div>
                  <DiscordMessage message={point.original} />
                  {point.reply && <div className="border-l-2 pl-3"><DiscordMessage message={point.reply} /></div>}
                </div>
                {point.can_close && (
                  <Button type="button" size="sm" variant="outline" disabled={closing !== null} onClick={() => void close(point)}>
                    {closing === point.id ? "Po mbyllet…" : "Mbylle pikën"}
                  </Button>
                )}
              </li>
            ))}
          </ul>
        )}
      </div>
    </details>
  )
}
