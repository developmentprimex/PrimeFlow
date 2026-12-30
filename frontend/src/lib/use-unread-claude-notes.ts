"use client"

import { useCallback, useEffect, useRef, useState } from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { useVisibleRefresh } from "@/lib/use-visible-refresh"

export const CLAUDE_NOTE_READ_EVENT = "primex:claude-note-read"
type UnreadNote = {
  confirmed_at?: string | null
  id: string; title: string; created_at: string; task_id: string | null; version: string
  source: boolean; details: string[]; steps: string[]; points: string[]
  attributed_steps?: string[]
}
export type ClaudeConfirmation = { user_id: string; name: string; confirmed_at: string | null }
export type ClaudeNoteRead = { id: string; claude_read_at: string; claude_read_by: string | null; version: string; confirmations: ClaudeConfirmation[] }

export function useUnreadClaudeNotes(enabled = true, includeConfirmed = false) {
  const { apiFetch, user } = useAuth()
  const [notes, setNotes] = useState<UnreadNote[]>([])
  const [marking, setMarking] = useState<string[]>([])
  const version = useRef(0)
  const active = enabled && Boolean(user?.id)
  const refresh = useCallback(async (signal?: AbortSignal) => {
    if (!active) return
    const current = ++version.current
    const res = await apiFetch("/ga-notes/claude/unread" + (includeConfirmed ? "?include_confirmed=true" : ""), { signal })
    if (!res?.ok) return
    const result = await res.json() as UnreadNote[]
    // Older servers return shared read entries without personal versions or point lists.
    if (!signal?.aborted && current === version.current) {
      setNotes(result.filter(note => note.version && Array.isArray(note.details) &&
        Array.isArray(note.points) && Array.isArray(note.steps)))
    }
  }, [active, apiFetch, includeConfirmed])

  useEffect(() => {
    setNotes([])
    if (!active) return
    const request = new AbortController()
    void refresh(request.signal).catch(() => {})
    const clear = (event: Event) => {
      const read = (event as CustomEvent<ClaudeNoteRead>).detail
      version.current++
      setNotes(current => current.flatMap(note => {
        if (note.id !== read.id || note.version !== read.version) return [note]
        return includeConfirmed ? [{ ...note, confirmed_at: read.claude_read_at }] : []
      }))
    }
    window.addEventListener(CLAUDE_NOTE_READ_EVENT, clear)
    return () => {
      request.abort()
      version.current++
      window.removeEventListener(CLAUDE_NOTE_READ_EVENT, clear)
    }
  }, [active, refresh, user?.id, includeConfirmed])

  useVisibleRefresh(() => refresh(), active, 60000)

  const markRead = async (id: string) => {
    const version = notes.find(note => note.id === id)?.version
    if (!version || marking.includes(id)) return
    setMarking((current) => [...current, id])
    try {
      const res = await apiFetch(`/ga-notes/${id}/claude-read?version=${encodeURIComponent(version)}`, { method: "PUT" })
      if (res?.status === 409 || res?.status === 404) {
        toast.error(res.status === 409 ? "Ka pika të reja. Lexoji para konfirmimit." : "Caktimi ka ndryshuar.")
        await refresh()
        return
      }
      if (!res?.ok) throw new Error()
      const result = { id, version, ...await res.json() } as ClaudeNoteRead
      window.dispatchEvent(new CustomEvent(CLAUDE_NOTE_READ_EVENT, { detail: result }))
    } catch {
      toast.error("Shënimi nuk u shënua si i lexuar. Provo përsëri.")
    } finally {
      setMarking((current) => current.filter((item) => item !== id))
    }
  }

  return { notes: active ? notes : [], marking, markRead, refresh }
}
