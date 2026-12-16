"use client"

import * as React from "react"
import { Search } from "lucide-react"
import { useAuth } from "@/lib/auth"
import { dmy, readError, type MeetingNote } from "@/lib/meeting-notes"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"

type Candidate = { id: string; title: string; status: string; project: string | null; day: string | null; owners: string[] }

async function readTaskLinkError(response: Response, fallback: string, unavailable: string) {
  const message = await readError(response, fallback)
  return response.status === 404 && message === "Not Found" ? unavailable : message
}

export function LinkPointsDialog({ meetingId, day, notes, english, onClose, onLinked }: {
  meetingId: string
  day: string
  notes: MeetingNote[]
  english: boolean
  onClose: () => void
  onLinked: () => void
}) {
  const { apiFetch } = useAuth()
  const label = (en: string, sq: string) => english ? en : sq
  const base = `/meeting-notes/meetings/${meetingId}`
  const [query, setQuery] = React.useState("")
  const [candidates, setCandidates] = React.useState<Candidate[]>([])
  const [choice, setChoice] = React.useState<Candidate | null>(null)
  const [loading, setLoading] = React.useState(true)
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState("")
  const noteIds = React.useMemo(() => notes.map(note => note.id), [notes])
  const searchError = label("Tasks could not be loaded.", "Detyrat nuk u ngarkuan.")
  const unavailable = label("The connected server does not yet support linking meeting points to tasks.",
    "Serveri i lidhur ende nuk e mbështet lidhjen e pikave të takimit me detyra.")

  React.useEffect(() => {
    if (choice) return
    const controller = new AbortController()
    const timer = window.setTimeout(async () => {
      setLoading(true)
      setError("")
      try {
        const response = await apiFetch(`${base}/task-candidates?session=${day}`, {
          method: "POST", signal: controller.signal, headers: { "Content-Type": "application/json" },
          body: JSON.stringify({ note_ids: noteIds, query }),
        })
        if (!response.ok) throw new Error(await readTaskLinkError(response, searchError, unavailable))
        const rows = await response.json() as Candidate[]
        if (!controller.signal.aborted) setCandidates(rows)
      } catch (failure) {
        if (!controller.signal.aborted) setError(failure instanceof Error ? failure.message : searchError)
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }, query ? 250 : 0)
    return () => { controller.abort(); window.clearTimeout(timer) }
  }, [apiFetch, base, choice, day, noteIds, query, searchError, unavailable])

  async function confirm() {
    if (!choice || saving) return
    const message = label("The points could not be linked.", "Pikat nuk u lidhën me detyrën.")
    setSaving(true)
    setError("")
    try {
      const response = await apiFetch(`${base}/link-task?session=${day}`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          task_id: choice.id, expected_title: choice.title, note_ids: noteIds,
          note_versions: Object.fromEntries(notes.map(note => [note.id, note.updated_at])),
        }),
      })
      if (!response.ok) throw new Error(await readTaskLinkError(response, message, unavailable))
      onLinked()
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : message)
    } finally { setSaving(false) }
  }

  return <Dialog open onOpenChange={open => { if (!open && !saving) onClose() }}>
    <DialogContent className="max-h-[85dvh] overflow-y-auto sm:max-w-xl">
      <DialogHeader>
        <DialogTitle>{label("Link to existing task", "Lidh me detyrë ekzistuese")}</DialogTitle>
        <DialogDescription>{choice
          ? label("Review the points before adding them to the task.", "Rishiko pikat para se t’i shtosh në detyrë.")
          : label("Find a task by title or ID.", "Gjej detyrën sipas titullit ose ID-së.")}</DialogDescription>
      </DialogHeader>
      {choice ? <div className="min-w-0 space-y-2 break-words">
        <p className="font-medium">{choice.title.split("\n")[0]}</p>
        <p className="text-sm text-muted-foreground">{label("Added below the symbol comment", "Shtohen poshtë komentit të simbolit")} · {dmy(day)}</p>
        <ul className="list-disc space-y-1 pl-5 text-sm">
          {notes.map(note => <li key={note.id}>{note.content}</li>)}
        </ul>
      </div> : <>
        <div className="relative">
          <Search className="absolute left-3 top-2.5 size-4 text-muted-foreground" aria-hidden="true" />
          <Input autoFocus className="pl-9" maxLength={200} value={query}
            aria-label={label("Search tasks", "Kërko detyrat")} placeholder={label("Task title or ID", "Titulli ose ID-ja e detyrës")}
            onChange={event => { setQuery(event.target.value); setLoading(true) }} />
        </div>
        {loading ? <p role="status" className="text-sm text-muted-foreground">{label("Searching…", "Duke kërkuar…")}</p> :
          !error && (candidates.length ? <div className="space-y-1">
            {!query.trim() && <p className="text-sm font-medium">{label("Suggested tasks", "Detyrat e sugjeruara")}</p>}
            <ul className="max-h-80 space-y-1 overflow-y-auto">
              {candidates.map(task => <li key={task.id}>
                <Button type="button" variant="outline" className="h-auto w-full flex-col items-start gap-0.5 whitespace-normal px-3 py-2 text-left"
                  onClick={() => setChoice(task)}>
                  <span className="w-full break-words">{task.title.split("\n")[0]}</span>
                  <span className="text-xs font-normal text-muted-foreground">
                    {[task.owners.join(", "), task.project, task.day && dmy(task.day), task.status.replaceAll("_", " ")].filter(Boolean).join(" · ")}
                  </span>
                </Button>
              </li>)}
            </ul>
          </div> : <p className="text-sm text-muted-foreground">{label("No tasks found.", "Nuk u gjet asnjë detyrë.")}</p>)}
      </>}
      {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
      {choice && <DialogFooter>
        <Button type="button" variant="outline" disabled={saving} onClick={() => { setError(""); setChoice(null) }}>{label("Change task", "Ndrysho detyrën")}</Button>
        <Button type="button" disabled={saving} onClick={() => void confirm()}>{label("Add points", "Shto pikat")}</Button>
      </DialogFooter>}
    </DialogContent>
  </Dialog>
}
