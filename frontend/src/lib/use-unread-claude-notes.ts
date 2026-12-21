"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { useVisibleRefresh } from "@/lib/use-visible-refresh"

export const CLAUDE_NOTE_READ_EVENT = "primex:claude-note-read"
type UnreadNote = { id: string; title: string; created_at: string }
export type ClaudeNoteRead = { id: string; claude_read_at: string; claude_read_by: string | null }

export function useUnreadClaudeNotes(enabled = true) {
  const { apiFetch, user } = useAuth()
  const [notes, setNotes] = useState<UnreadNote[]>([])
  const [marking, setMarking] = useState<string[]>([])
  const version = useRef(0)
  const active = enabled && Boolean(user?.id)
  const refresh = useCallback(async (signal?: AbortSignal) => {
    if (!active) return
    const current = ++version.current
    const res = await apiFetch("/ga-notes/claude/unread", { signal })
    if (!res?.ok) return
    const result = await res.json() as UnreadNote[]
    if (!signal?.aborted && current === version.current) setNotes(result)
  }, [active, apiFetch])

  useEffect(() => {
    if (!active) return
    const request = new AbortController()
    void refresh(request.signal).catch(() => {})
    const clear = (event: Event) => {
      const read = (event as CustomEvent<ClaudeNoteRead>).detail
      version.current++
      setNotes((current) => current.filter((note) => note.id !== read.id))
    }
    window.addEventListener(CLAUDE_NOTE_READ_EVENT, clear)
    return () => {
      request.abort()
      version.current++
      window.removeEventListener(CLAUDE_NOTE_READ_EVENT, clear)
    }
  }, [active, refresh, user?.id])

  useVisibleRefresh(() => refresh(), active, 60000)

  const markRead = async (id: string) => {
    setMarking((current) => [...current, id])
    try {
      const res = await apiFetch(`/ga-notes/${id}/claude-read`, { method: "PUT" })
      if (!res?.ok) throw new Error()
      const result = { id, ...await res.json() } as ClaudeNoteRead
      window.dispatchEvent(new CustomEvent(CLAUDE_NOTE_READ_EVENT, { detail: result }))
    } catch {
      toast.error("Shënimi nuk u shënua si i lexuar. Provo përsëri.")
    } finally {
      setMarking((current) => current.filter((item) => item !== id))
    }
  }

  return { notes: active ? notes : [], marking, markRead }
}
