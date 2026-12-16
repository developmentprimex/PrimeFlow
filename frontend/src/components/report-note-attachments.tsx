"use client"

import * as React from "react"
import { Paperclip } from "lucide-react"
import { toast } from "sonner"

import { EMAIL_NOTE_COLOR, EMAIL_NOTE_GLYPH, emailNoteTextWithoutLink, emailNoteTitleKind, emailSubjectKind, isEmailNoteText, NO_EMAIL_SUMMARY, originalEmailUrl, ORIGINAL_EMAIL_LABEL } from "@/components/note-email-preview"
import { PX_NOTE_ACTIONS } from "@/components/px-note-action-button"
import { ReportPxNoteActions, type ReportPxNoteAction } from "@/components/report-px-note-actions"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { useAuth } from "@/lib/auth"
import type { NoteEmailHeadings, NoteEmailPreviews } from "@/lib/types"

export type ReportNoteAttachment = { id: string; original_filename: string }
export type ReportNoteAttachments = Record<string, ReportNoteAttachment[]>

function viewLabel(files: ReportNoteAttachment[]) {
  return files.length === 1 ? "View" : `View (${files.length})`
}

function reportEmailIcon(document: Document) {
  const icon = document.createElement("span")
  icon.className = "px-note-email-icon"
  icon.setAttribute("role", "img")
  icon.setAttribute("aria-label", "Email")
  icon.textContent = EMAIL_NOTE_GLYPH
  return icon
}

export function ReportNoteCell({ text, files, onOpen, noteId, onNoteResolved }: {
  text: React.ReactNode
  files?: ReportNoteAttachment[]
  onOpen?: (files: ReportNoteAttachment[]) => void
  noteId?: string
  onNoteResolved?: (id: string) => void
}) {
  return (
    <div className={noteId
      ? "relative flex flex-wrap items-start justify-end gap-x-2 gap-y-1 [&:has([data-note-disclosure-toggle])]:pr-8 [&_[data-note-disclosure-toggle]]:absolute [&_[data-note-disclosure-toggle]]:right-0 [&_[data-note-disclosure-toggle]]:top-0.5 print:[&:has([data-note-disclosure-toggle])]:pr-0"
      : "flex flex-wrap items-start justify-between gap-x-3 gap-y-1"}>
      <div className="min-w-0 flex-1 break-words">{text || "-"}</div>
      {files?.length && onOpen ? <button
        type="button"
        className="inline-flex shrink-0 items-center gap-1 rounded border border-blue-300 bg-white px-2 py-0.5 font-medium text-blue-800 hover:bg-blue-50 print:hidden"
        title={files.map((file) => file.original_filename).join("\n")}
        onClick={() => onOpen(files)}
      >
        <Paperclip className="size-3" /> {viewLabel(files)}
      </button> : null}
      {noteId && <ReportPxNoteActions key={noteId} noteId={noteId} onChanged={() => onNoteResolved?.(noteId)} />}
    </div>
  )
}

export function installReportNoteControls(
  document: Document | null | undefined,
  attachments: ReportNoteAttachments | undefined,
  onOpen: (files: ReportNoteAttachment[]) => void,
  emails?: NoteEmailPreviews,
  headings?: NoteEmailHeadings,
  actions?: { ids?: Record<string, string>; results: Record<string, string>; pending: string | null; run: (id: string, action: ReportPxNoteAction) => void },
  resolvedRows?: string[],
) {
  if (!document) return
  const className = "px-note-attachment-view"
  document.querySelectorAll(`.${className}, .px-note-row-actions`).forEach((control) => control.remove())
  if (!document.getElementById("px-note-attachment-styles")) {
    const style = document.createElement("style")
    style.id = "px-note-attachment-styles"
    style.textContent = `
      .${className} { float:right; margin:0 0 2px 8px; padding:2px 7px; cursor:pointer;
        border:1px solid #93c5fd; border-radius:4px; color:#1e40af; background:#fff; font:600 11px Arial; }
      .${className}:hover { background:#eff6ff; }
      .px-note-email summary { display:flex; justify-content:space-between; gap:8px; cursor:pointer; overflow-wrap:anywhere; text-align:left; }
      .px-note-email summary::-webkit-details-marker { display:none; }
      .px-note-email-heading { display:flex; align-items:flex-start; gap:8px; min-width:0; }
      .px-note-email-icon { flex:none; color:${EMAIL_NOTE_COLOR}; font:28px/1 Arial,sans-serif; }
      .px-note-email-kind { display:block; font:500 11px/16px Arial,sans-serif; }
      .px-note-email-symbol { display:inline-flex; align-items:center; justify-content:center; flex:none; width:24px; height:24px;
        border-radius:4px; color:#fff; background:#1e40af; font:bold 16px Arial; }
      .px-note-email-symbol::before { content:"+"; }
      .px-note-email[open] .px-note-email-symbol::before { content:"−"; }
      .px-note-email-link { display:inline-flex; align-items:center; min-height:26px; margin-top:6px; padding:0 8px;
        border:1px solid #93c5fd; border-radius:4px; background:#fff; color:#1e40af; font-weight:600; text-decoration:underline; }
      .px-note-email-body { margin-top:6px; padding:6px; border:1px solid #cbd5e1; max-height:18em; overflow-y:auto; overscroll-behavior:contain; white-space:pre-wrap; overflow-wrap:anywhere; text-align:left; }
      .px-note-row-layout { position:relative; display:flex; flex-wrap:wrap; justify-content:flex-end; align-items:flex-start; gap:4px 8px; }
      .px-note-row-layout:has(.px-note-email-symbol) { padding-right:32px; }
      .px-note-row-layout .px-note-email-symbol { position:absolute; top:2px; right:0; }
      .px-note-row-content { flex:1 1 7rem; min-width:0; }
      .px-note-row-actions { display:flex; flex:none; flex-wrap:wrap; gap:8px; align-items:center; }
      .px-note-row-actions button { box-sizing:border-box; color:var(--note-action-text); background:#fff;
        border:1px solid var(--note-action-border); border-radius:8px; height:28px; padding:0 12px;
        font-family:inherit; font-size:12px; font-weight:500; line-height:16px; white-space:nowrap;
        box-shadow:0 1px 2px 0 rgb(0 0 0 / 0.05); cursor:pointer; }
      .px-note-row-actions button:hover:not(:disabled) { background:var(--note-action-hover); }
      .px-note-row-actions button:focus-visible { outline:2px solid #2563eb; outline-offset:2px; }
      .px-note-row-actions button:disabled { opacity:0.5; cursor:default; }
      @media print { .px-note-row-layout:has(.px-note-email-symbol) { display:block; padding-right:0; } }
      @media print { .${className}, .px-note-email-symbol, .px-note-email-link, .px-note-email-body, .px-note-row-actions { display:none; } }
    `
    document.head.append(style)
  }
  const tables = Array.from(document.querySelectorAll<HTMLTableElement>(
    "table.report-table-notes, table[data-closing-table], table[data-undiscussed-notes-table]",
  )).filter((table) => {
    const headers = Array.from(table.rows[0]?.cells ?? [], (cell) => cell.textContent?.trim())
    return headers[0] === "NR" && headers.includes("NOTE")
  })
  if (tables.length !== 1) return
  const table = tables[0]
  const noteColumn = Array.from(table.rows[0].cells).findIndex((cell) => cell.textContent?.trim() === "NOTE")
  for (const row of Array.from(table.rows).slice(1)) {
    const number = row.cells[0]?.textContent?.trim() ?? ""
    if (!/^\d+$/.test(number)) continue
    const files = attachments?.[number]
    const cell = row.cells[noteColumn]
    if (!cell) continue
    const noteId = actions?.ids?.[number]
    if (resolvedRows?.includes(number) || (noteId && actions?.results[noteId])) {
      row.style.display = "none"
      continue
    }
    const email = emails?.[number]
    const heading = headings?.[number]
    const renderedText = cell.querySelector<HTMLElement>("[data-px-email-note-text]")
    const existingText = (renderedText ?? cell).innerText.trim().replace(/\s+/g, " ")
    const manual = heading && (existingText === heading.original || existingText.startsWith(`${heading.original} `)) ? heading : undefined
    if ((email || manual) && !cell.querySelector(".px-note-email")) {
      const details = document.createElement("details")
      details.className = "px-note-email"
      const summary = document.createElement("summary")
      const title = document.createElement("strong")
      title.textContent = email?.title ?? manual?.title ?? ""
      const headingLayout = document.createElement("span")
      headingLayout.className = "px-note-email-heading"
      const titleBlock = document.createElement("span")
      titleBlock.append(title)
      const kind = emailSubjectKind(email?.subject ?? "") ?? emailNoteTitleKind(manual?.original ?? title.textContent)
      if (kind) {
        const label = document.createElement("span")
        label.className = "px-note-email-kind"
        label.textContent = kind
        titleBlock.append(label)
      }
      headingLayout.append(reportEmailIcon(document), titleBlock)
      const symbol = document.createElement("span")
      symbol.className = "px-note-email-symbol"
      symbol.setAttribute("aria-label", "Hap detajet e shënimit")
      summary.append(headingLayout, symbol)
      const body = document.createElement("div")
      body.className = "px-note-email-body"
      body.tabIndex = 0
      body.setAttribute("aria-label", "Detajet e shënimit")
      if (email) {
        body.textContent = email.summary || NO_EMAIL_SUMMARY
      } else if (manual) {
        const text = existingText.slice(manual.original.length).trim()
        body.textContent = emailNoteTextWithoutLink(text, manual.original_email_url) || "Ky shënim nuk ka detaje."
      }
      details.addEventListener("toggle", () => {
        symbol.setAttribute("aria-label", details.open ? "Mbyll detajet e shënimit" : "Hap detajet e shënimit")
      })
      details.append(summary)
      const href = originalEmailUrl(email?.original_email_url ?? manual?.original_email_url)
      if (href) {
        const link = document.createElement("a")
        link.href = href
        link.target = "_blank"
        link.rel = "noopener noreferrer"
        link.className = "px-note-email-link"
        link.textContent = ORIGINAL_EMAIL_LABEL
        details.append(link)
      }
      details.append(body)
      cell.replaceChildren(details)
    } else if (!renderedText && !cell.querySelector(".px-note-email") && isEmailNoteText(existingText)) {
      const noteText = document.createElement("div")
      noteText.dataset.pxEmailNoteText = "true"
      noteText.append(...Array.from(cell.childNodes))
      cell.append(reportEmailIcon(document), noteText)
      const kind = emailNoteTitleKind(existingText)
      if (kind) {
        const label = document.createElement("span")
        label.className = "px-note-email-kind"
        label.textContent = kind
        cell.append(label)
      }
    }
    if (noteId && actions) {
      let layout = cell.querySelector<HTMLDivElement>(":scope > .px-note-row-layout")
      if (!layout) {
        layout = document.createElement("div")
        layout.className = "px-note-row-layout"
        const content = document.createElement("div")
        content.className = "px-note-row-content"
        content.append(...Array.from(cell.childNodes))
        layout.append(content)
        cell.append(layout)
      }
      const group = document.createElement("div")
      group.className = "px-note-row-actions"
      for (const action of ["close", "create"] as const) {
        const button = document.createElement("button")
        const { label, colors } = PX_NOTE_ACTIONS[action]
        button.type = "button"
        button.textContent = label
        Object.entries(colors).forEach(([property, value]) => button.style.setProperty(property, value))
        button.disabled = Boolean(actions.pending)
        button.addEventListener("click", () => actions.run(noteId, action))
        group.append(button)
      }
      layout.append(group)
    }
    if (!files?.length) continue
    const button = document.createElement("button")
    button.type = "button"
    button.className = className
    button.textContent = viewLabel(files)
    button.title = files.map((file) => file.original_filename).join("\n")
    button.addEventListener("click", () => onOpen(files))
    cell.prepend(button)
  }
}

export function ReportNoteAttachmentDialog({ files, onClose }: {
  files: ReportNoteAttachment[] | null
  onClose: () => void
}) {
  return (
    <Dialog open={Boolean(files)} onOpenChange={(open) => { if (!open) onClose() }}>
      <DialogContent className="w-[96vw] sm:max-w-5xl" aria-describedby={undefined}>
        {files?.length ? <AttachmentPreview files={files} /> : null}
      </DialogContent>
    </Dialog>
  )
}

function AttachmentPreview({ files }: { files: ReportNoteAttachment[] }) {
  const { apiFetch } = useAuth()
  const [selectedId, setSelectedId] = React.useState(files[0].id)
  const file = files.find(({ id }) => id === selectedId) ?? files[0]
  const [preview, setPreview] = React.useState<{ id: string; url: string; type: string } | null>(null)
  const [failedId, setFailedId] = React.useState<string | null>(null)
  const path = `/ga-notes/attachments/${encodeURIComponent(file.id)}`

  React.useEffect(() => {
    let active = true
    let url: string | undefined
    const controller = new AbortController()
    async function load() {
      try {
        const response = await apiFetch(`${path}/preview`, { signal: controller.signal })
        if (!response.ok) throw new Error("Preview unavailable")
        const blob = await response.blob()
        if (!active) return
        url = URL.createObjectURL(blob)
        setPreview({ id: file.id, url, type: blob.type })
        setFailedId(null)
      } catch {
        if (active) setFailedId(file.id)
      }
    }
    void load()
    return () => {
      active = false
      controller.abort()
      if (url) URL.revokeObjectURL(url)
    }
  }, [apiFetch, file.id, path])

  async function download() {
    try {
      const response = await apiFetch(path)
      if (!response.ok) throw new Error("Download unavailable")
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = file.original_filename
      document.body.append(link)
      link.click()
      link.remove()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      toast.error("Shkarkimi i skedarit dështoi.")
    }
  }

  return (
    <>
      <DialogHeader>
        <div className="flex items-center justify-between gap-3 pr-6">
          <DialogTitle className="min-w-0 truncate" title={file.original_filename}>{file.original_filename}</DialogTitle>
          <Button type="button" variant="outline" size="sm" onClick={() => void download()}>Download</Button>
        </div>
      </DialogHeader>
      {files.length > 1 ? (
        <select
          aria-label="Bashkëngjitjet"
          className="w-full rounded border bg-background px-2 py-1.5 text-sm"
          value={file.id}
          onChange={(event) => { setFailedId(null); setPreview(null); setSelectedId(event.target.value) }}
        >
          {files.map((item) => <option key={item.id} value={item.id}>{item.original_filename}</option>)}
        </select>
      ) : null}
      <div className="flex h-[68vh] items-center justify-center overflow-hidden rounded border bg-white text-slate-700">
        {failedId === file.id ? (
          <p role="alert" className="p-4 text-sm">Skedari nuk u hap. Provo ta shkarkosh.</p>
        ) : preview?.id !== file.id ? (
          <p role="status" className="p-4 text-sm">Duke hapur skedarin…</p>
        ) : preview.type.startsWith("image/") ? (
          // The authenticated preview is a local blob URL.
          // eslint-disable-next-line @next/next/no-img-element
          <img src={preview.url} alt={file.original_filename} className="max-h-full max-w-full object-contain" />
        ) : preview.type.startsWith("audio/") ? (
          <audio src={preview.url} controls className="w-4/5" />
        ) : preview.type.startsWith("video/") ? (
          <video src={preview.url} controls className="max-h-full max-w-full" />
        ) : (
          <iframe
            src={preview.url}
            title={file.original_filename}
            sandbox={preview.type === "application/pdf" ? undefined : ""}
            className="h-full w-full border-0"
          />
        )}
      </div>
    </>
  )
}
