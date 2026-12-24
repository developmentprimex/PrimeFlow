"use client"

import * as React from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { useAuth } from "@/lib/auth"
import { linkMeetingsToPage, type MeetingNotePage, type MeetingOverviewRow } from "@/lib/meeting-notes"
import { meetingOverviewDateTime, sortMeetingOverviewRows } from "@/lib/meeting-overview-columns"
import { toast } from "sonner"

export function PageMeetingPicker({ page, today, rows, pagesById, suggestedPages, triggerLabel = "Zgjidh takimet", onLinked }: {
  page: MeetingNotePage
  today: string
  rows: MeetingOverviewRow[]
  pagesById: Map<string, MeetingNotePage>
  suggestedPages: Map<string, string>
  triggerLabel?: string
  onLinked: (ids: string[]) => void
}) {
  const { apiFetch } = useAuth()
  const [open, setOpen] = React.useState(false)
  const [query, setQuery] = React.useState("")
  const [selected, setSelected] = React.useState<Map<string, string | null>>(new Map())
  const [saving, setSaving] = React.useState(false)
  const [error, setError] = React.useState("")
  const search = query.trim().toLocaleLowerCase("sq")
  const isSuggested = (row: MeetingOverviewRow) => suggestedPages.get(row.meeting.id) === page.id
  const inferredClient = (row: MeetingOverviewRow) => Boolean(page.client_id && !row.meeting.client_id && isSuggested(row))
  const eligible = open ? sortMeetingOverviewRows(rows.filter(row =>
    (row.meeting.client_id ?? null) === page.client_id || inferredClient(row)), today, "chronological") : []
  const visible = eligible.filter(({ row }) => `${row.meeting.title} ${meetingOverviewDateTime(row)}`.toLocaleLowerCase("sq").includes(search))
  const movingCount = [...selected.values()].filter(id => id !== null).length

  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving || !selected.size) return
    setSaving(true)
    setError("")
    try {
      const inferredIds = new Set(rows.filter(inferredClient).map(row => row.meeting.id))
      const ids = await linkMeetingsToPage(apiFetch, page.id, [...selected].map(([id, currentPage]) => ({
          meeting_id: id, expected_page_id: currentPage,
          ...(inferredIds.has(id) ? { assign_page_client: true } : {}),
      })))
      onLinked(ids)
      toast.success("Takimet u lidhën me faqen.")
      setOpen(false)
    } catch (failure) {
      setError(failure instanceof Error ? failure.message : String(failure))
    } finally {
      setSaving(false)
    }
  }

  return <Dialog open={open} onOpenChange={(next) => {
    if (saving) return
    if (next) {
      setSelected(new Map(rows.filter(isSuggested).map(row => [row.meeting.id, row.note_page_id ?? null])))
      setQuery("")
      setError("")
    }
    setOpen(next)
  }}>
    <DialogTrigger asChild><Button type="button" size="sm" variant="outline"
      aria-label={`${triggerLabel} për ${page.title}`}>{triggerLabel}</Button></DialogTrigger>
    <DialogContent className="sm:max-w-xl">
      <form className="space-y-3" onSubmit={save}>
        <DialogHeader>
          <DialogTitle>Zgjidh takimet</DialogTitle>
          <DialogDescription>{page.client_name || "Pa klient"} · {page.title}</DialogDescription>
        </DialogHeader>
        <Input type="search" aria-label="Kërko sipas titullit ose datës" placeholder="Kërko sipas titullit ose datës…"
          value={query} onChange={(event) => setQuery(event.target.value)} />
        <fieldset className="max-h-[50vh] divide-y overflow-y-auto rounded-md border" disabled={saving}>
          <legend className="sr-only">Takimet e klientit</legend>
          {visible.map(({ row }) => {
            const id = row.meeting.id
            const currentPage = row.note_page_id ?? null
            const linked = currentPage === page.id
            return <label key={id} className="flex items-start gap-3 px-3 py-2 has-[:enabled]:cursor-pointer hover:bg-muted/50">
              <input type="checkbox" className="mt-1 size-4 shrink-0" checked={linked || selected.has(id)} disabled={linked}
                onChange={(event) => {
                  const checked = event.currentTarget.checked
                  setSelected(previous => {
                    const next = new Map(previous)
                    if (checked) next.set(id, currentPage)
                    else next.delete(id)
                    return next
                  })
                }} />
              <span className="min-w-0">
                <span className="block break-words font-medium">{row.meeting.title}</span>
                <span className="block text-xs text-muted-foreground">{meetingOverviewDateTime(row)} · {
                  linked ? "I lidhur me këtë faqe"
                    : isSuggested(row) ? (inferredClient(row) ? `Sugjeruar · Klienti ${page.client_name}` : "Sugjeruar për këtë faqe")
                    : currentPage ? `Faqja aktuale · ${pagesById.get(currentPage)?.title ?? "Faqja e lidhur"}` : "Pa faqe të përbashkët"
                }</span>
              </span>
            </label>
          })}
          {!visible.length && <p className="p-3 text-sm text-muted-foreground">Nuk u gjetën takime.</p>}
        </fieldset>
        {movingCount > 0 && <p className="text-sm">Do të zhvendosen {movingCount} nga takimet e zgjedhura në këtë faqe.</p>}
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button type="button" variant="outline" disabled={saving} onClick={() => setOpen(false)}>Anulo</Button>
          <Button type="submit" disabled={saving || !selected.size}>
            {saving ? "Duke ruajtur…" : selected.size ? `Lidh takimet (${selected.size})` : "Lidh takimet"}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}
