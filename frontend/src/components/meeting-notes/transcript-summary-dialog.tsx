"use client"

import * as React from "react"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"

export type TranscriptRequest = { recording_id: string; language: string; consent_acknowledged: true }

export function TranscriptSummaryDialog({ recordings, shqip, busy, error, generate, trigger }: {
  recordings: { id: string; title: string; analysis_language?: string | null }[]
  shqip: boolean
  busy: boolean
  error?: string
  generate: (request: TranscriptRequest) => Promise<boolean>
  trigger: React.ReactElement
}) {
  const [open, setOpen] = React.useState(false)
  const [recordingId, setRecordingId] = React.useState("")
  const [language, setLanguage] = React.useState("auto")
  const [consent, setConsent] = React.useState(false)
  const recording = recordings.find(item => item.id === recordingId) ?? recordings[0]
  const originalLanguage = recording?.analysis_language

  return <Dialog open={open} onOpenChange={(next) => { setOpen(next); if (next) setConsent(false) }}>
    <DialogTrigger asChild>{trigger}</DialogTrigger>
    <DialogContent lang={shqip ? "sq" : "en"}>
      <DialogHeader>
        <DialogTitle>{shqip ? "Transkripto dhe përgatit përmbledhjen" : "Transcribe and generate summary"}</DialogTitle>
        <DialogDescription>{shqip
          ? "Përmbledhja nis sapo transkripti të jetë gati. Mund ta mbyllësh faqen pasi të nisë përpunimi."
          : "The summary starts when the transcript is ready. You can close this page after processing starts."}</DialogDescription>
      </DialogHeader>
      <form className="space-y-4" onSubmit={async (event) => {
        event.preventDefault()
        if (!recording || !consent || busy) return
        if (await generate({ recording_id: recording.id, language: originalLanguage || language, consent_acknowledged: true })) setOpen(false)
      }}>
        <label className="grid gap-1 text-sm">
          {shqip ? "Regjistrimi" : "Recording"}
          <select className="h-9 rounded-md border bg-background px-2" value={recording?.id ?? ""}
            disabled={busy || recordings.length === 1} onChange={(event) => setRecordingId(event.target.value)}>
            {recordings.map((item, index) => <option key={item.id} value={item.id}>
              {item.title}{recordings.some(other => other.id !== item.id && other.title === item.title) ? ` · #${index + 1}` : ""}
            </option>)}
          </select>
        </label>
        <label className="grid gap-1 text-sm">
          {shqip ? "Gjuha e bisedës" : "Spoken language"}
          <select className="h-9 rounded-md border bg-background px-2" value={originalLanguage || language}
            disabled={busy || Boolean(originalLanguage)} onChange={(event) => setLanguage(event.target.value)}>
            <option value="auto">{shqip ? "Zbulo automatikisht / e përzier" : "Auto-detect / mixed"}</option>
            <option value="sq">Shqip</option><option value="en">English</option><option value="de">Deutsch</option>
          </select>
        </label>
        <label className="flex items-start gap-2 text-sm">
          <input type="checkbox" className="mt-1" checked={consent} disabled={busy} onChange={(event) => setConsent(event.target.checked)} />
          {shqip ? "Kam autorizimin që OpenAI të përpunojë audion dhe të dhënat e pjesëmarrësve."
            : "I am authorized to have OpenAI process the audio and participant data."}
        </label>
        {error && <p role="alert" className="text-sm text-destructive">{error}</p>}
        <DialogFooter>
          <Button type="submit" disabled={busy || !consent || !recording}>
            {busy ? (shqip ? "Duke nisur…" : "Starting…")
              : (shqip ? "Gjenero transkriptin dhe përmbledhjen" : "Generate transcript and summary")}
          </Button>
        </DialogFooter>
      </form>
    </DialogContent>
  </Dialog>
}
