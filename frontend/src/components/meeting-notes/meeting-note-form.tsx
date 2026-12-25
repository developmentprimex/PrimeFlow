"use client"

import { meetingTranslator } from "@/lib/meeting-notes-language"
import * as React from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { PendingThumb } from "@/components/meeting-notes/attachment-thumb"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { ImagePlus } from "lucide-react"
import { dmy, readError, type MeetingNote } from "@/lib/meeting-notes"

type Target = { meeting_id: string; title: string; date: string }

export function MeetingNoteForm({ targets, english = false, disabled, onAdded }: {
  targets: Target[]
  english?: boolean
  disabled?: boolean
  onAdded?: (note: MeetingNote) => void
}) {
  const { apiFetch } = useAuth()
  const t = meetingTranslator(english)
  const [choice, setChoice] = React.useState("")
  const options = new Map(targets.map(item => [item.meeting_id + ":" + item.date, item]))
  const target = choice ? options.get(choice) : options.size === 1 ? targets[0] : undefined
  const id = target?.meeting_id
  const session = target?.date
  const fileInput = React.useRef<HTMLInputElement>(null)
  const [text, setText] = React.useState("")
  const [isQuestion, setIsQuestion] = React.useState(false)
  const [files, setFiles] = React.useState<File[]>([])
  const [saving, setSaving] = React.useState(false)

  const addNote = async (event: React.FormEvent) => {
    event.preventDefault()
    if (saving || disabled || !id || !session || (!text.trim() && !files.length)) return
    setSaving(true)
    try {
      const response = await apiFetch(`/meeting-notes/meetings/${id}/notes`, {
        method: "POST", headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ occurrence_date: session, content: text.trim() || "Screenshot", kind: isQuestion ? "QUESTION" : "NOTE" }),
      })
      if (!response.ok) throw new Error(await readError(response, t("Shënimi nuk u ruajt.")))
      let note = (await response.json()) as MeetingNote
      let uploadFailed = false
      if (files.length) {
        const form = new FormData()
        files.forEach((file) => form.append("files", file))
        try {
          const upload = await apiFetch(`/meeting-notes/${note.id}/attachments`, { method: "POST", body: form })
          if (!upload.ok) throw new Error()
          note = (await upload.json()) as MeetingNote
        } catch {
          uploadFailed = true
          toast.error(t("Shënimi u ruajt, por screenshot-i jo."))
        }
      }
      onAdded?.(note)
      if (!uploadFailed) toast.success(english ? "Note saved." : "Shënimi u ruajt.")
      setText(""); setFiles([]); setIsQuestion(false)
    } catch (e) { toast.error(e instanceof Error ? e.message : String(e)) }
    finally { setSaving(false) }
  }

  const onPaste = (event: React.ClipboardEvent<HTMLTextAreaElement>) => {
    const pasted = [...event.clipboardData.files].filter((file) => file.type.startsWith("image/"))
    if (!pasted.length) return
    event.preventDefault()
    setFiles((current) => [...current, ...pasted.map((file, index) => new File([file], `screenshot-${new Date().toTimeString().slice(0, 8).replaceAll(":", "-")}${index ? `-${index}` : ""}.png`, { type: file.type }))])
  }

  if (!options.size) return null
  return <form onSubmit={(e) => void addNote(e)} className="space-y-2">
      {options.size === 1 && target
        ? <p className="text-sm font-medium">{english ? "New note for" : "Pikë e re për"} {target.title} · {dmy(target.date)}</p>
        : <select aria-label={english ? "Session for new note" : "Seanca për pikën e re"} className="h-9 max-w-full rounded-md border bg-background px-2 text-sm"
            disabled={saving} value={target ? choice : ""} onChange={event => setChoice(event.target.value)}>
            <option value="">{english ? "Select session for new note" : "Zgjidh seancën për pikën e re"}</option>
            {Array.from(options, ([key, item]) => <option key={key} value={key}>{dmy(item.date)} · {item.title}</option>)}
          </select>}
      <div className="flex flex-wrap items-end gap-2">
        <Textarea disabled={saving} id="meeting-new-note" aria-label={t("Shënim i ri")} rows={3} value={text} onChange={(e) => setText(e.target.value)} onPaste={onPaste} placeholder={t("Shkruaj pyetje ose shënim… (Ctrl+V për screenshot)")} className="min-h-24 min-w-0 flex-[1_1_360px] scroll-mt-20 resize-y border-neutral-400 bg-white px-3 py-2.5 text-base placeholder:text-slate-500 md:text-base" />
        <Button type="button" variant="outline" disabled={saving} className="h-10" onClick={() => fileInput.current?.click()}><ImagePlus aria-hidden="true" />Screenshot</Button>
        <input ref={fileInput} type="file" accept="image/*" multiple className="sr-only" onChange={(e) => { setFiles((current) => [...current, ...(e.target.files ? [...e.target.files] : [])]); e.target.value = "" }} />
        <Button type="button" disabled={saving} variant={isQuestion ? "default" : "outline"} className="h-10" aria-pressed={isQuestion} onClick={() => setIsQuestion((v) => !v)}>{t("? Pyetje")}</Button>
        <Button type="submit" className="h-10" disabled={saving || disabled || !session || (!text.trim() && !files.length)}>{saving ? t("Duke ruajtur…") : t("Shto shënim")}</Button>
      </div>
      {files.length > 0 && <div className="flex flex-wrap items-center gap-2">
        {files.map((file, index) => <PendingThumb english={english} key={`${file.name}-${index}`} file={file} onRemove={() => setFiles((current) => current.filter((_, i) => i !== index))} />)}
        <span className="text-xs text-muted-foreground">{t("Ruhet si bashkëngjitje te shënimi")}</span>
      </div>}
    </form>
}
