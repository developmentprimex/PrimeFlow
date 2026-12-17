"use client"

import * as React from "react"
import { Mail } from "lucide-react"
import type { NoteEmailHeading, NoteEmailPreview } from "@/lib/types"

const MAIL_WEB_HOSTS = new Set([
  "outlook.office.com", "outlook.office365.com", "outlook.live.com", "outlook.cloud.microsoft",
  "mail.google.com", "mail.yandex.com", "mail.yandex.ru", "mail.ya.ru",
])
const MANUAL_EMAIL_LINK = /(?:^|\s)Email origjinal:\s*(\S+)\s*$/i
const EMAIL_NOTE_PREFIX = /^\s*EM(?:\s*:\s*|\s+)(?:INFO\s+PX|IT|HF|PX\s+EU|GA|GMAIL)\s*[-:]/i
export const ORIGINAL_EMAIL_LABEL = "Hap emailin origjinal"
export const NO_EMAIL_SUMMARY = "Ky shënim nuk ka përmbledhje të ruajtur."
export const EMAIL_NOTE_GLYPH = "\u2709\uFE0E"
export const EMAIL_NOTE_COLOR = "#14532D"
export const EMAIL_TASK_ICON_STYLE = `display:inline-flex;align-items:center;justify-content:center;box-sizing:border-box;width:44px;height:44px;margin-right:7px;border:2px solid #fff;border-radius:8px;background:${EMAIL_NOTE_COLOR};color:#fff;font:32px/1 Arial,sans-serif;vertical-align:middle;print-color-adjust:exact;-webkit-print-color-adjust:exact`

export function emailSubjectKind(subject: string): "Forward" | "Reply" | undefined {
  const prefix = /^\s*(fwd?|wg|re|aw)\s*:/i.exec(subject)?.[1].toLowerCase()
  if (!prefix) return
  return prefix === "re" || prefix === "aw" ? "Reply" : "Forward"
}

export function EmailNoteIcon({ className = "size-7 shrink-0" }: { className?: string }) {
  return <Mail role="img" aria-label="Email" data-email-note-icon className={`${className} text-[#14532D]`} strokeWidth={2.5} />
}

export function isEmailNoteText(content: string) {
  return EMAIL_NOTE_PREFIX.test(content)
}

export function emailTaskHeading(title: string) {
  const text = title.trimStart().replace(/^\d+\.\s+/, "")
  if (isEmailNoteText(text)) return text
  const withoutOwner = text.replace(/^[A-Z]{1,4}(?:\/[A-Z]{1,4})*:\s*/, "")
  return isEmailNoteText(withoutOwner) ? withoutOwner : null
}

export function EmailTaskMarker({ title }: { title: string }) {
  const email = emailTaskHeading(title)
  return email ? (
    <span role="img" aria-label="Email" className="mr-1.5 inline-flex size-11 shrink-0 items-center justify-center rounded-lg border-2 border-white bg-[#14532D] align-middle text-white [print-color-adjust:exact]">
      <Mail aria-hidden="true" className="size-8 shrink-0" strokeWidth={2.5} />
    </span>
  ) : null
}

export function EmailNoteKind({ kind }: { kind?: ReturnType<typeof emailSubjectKind> }) {
  return kind ? <span className="mt-0.5 text-[11px] font-medium leading-4" style={{ display: "block" }}>{kind}</span> : null
}

export function EmailNoteTitle({ title, kind, subtitle, hideIcon = false }: {
  title: string; kind?: ReturnType<typeof emailSubjectKind>; subtitle?: string; hideIcon?: boolean
}) {
  return (
    <span className="flex min-w-0 items-start gap-2">
      {!hideIcon && <EmailNoteIcon />}
      <span className="min-w-0">
        <strong>{title}</strong>
        <EmailNoteKind kind={kind} />
        {subtitle && <span className="block text-xs">{subtitle}</span>}
      </span>
    </span>
  )
}

export function originalEmailUrl(value?: string) {
  if (!value || /[\s\\]/.test(value)) return undefined
  try {
    const url = new URL(value)
    if (url.protocol === "https:" && MAIL_WEB_HOSTS.has(url.host) && !url.username && !url.password) return url.href
  } catch {
    return undefined
  }
}

export function emailNoteTextWithoutLink(text: string, sourceUrl?: string) {
  const match = MANUAL_EMAIL_LINK.exec(text)
  return sourceUrl && match?.[1] === sourceUrl ? text.slice(0, match.index).trimEnd() : text
}

export function OriginalEmailLink({ sourceUrl }: { sourceUrl?: string }) {
  const href = originalEmailUrl(sourceUrl)
  if (!href) return null
  return (
    <a href={href} target="_blank" rel="noopener noreferrer" className="mt-2 inline-flex min-h-7 items-center rounded border border-blue-300 bg-background px-2 font-medium text-blue-700 underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 dark:text-blue-300 print:hidden">
      {ORIGINAL_EMAIL_LABEL}
    </a>
  )
}

export function EmailNoteDisclosure({ title, subtitle, children, sourceUrl, kind, outlookUrl, hideIcon = false, onOpenChange }: {
  title: string; children: React.ReactNode; sourceUrl?: string; kind?: ReturnType<typeof emailSubjectKind>
  outlookUrl?: string; subtitle?: string; hideIcon?: boolean; onOpenChange?: (open: boolean) => void
}) {
  const [expanded, setExpanded] = React.useState(false)
  return (
    <details className="min-w-0 whitespace-normal" onToggle={event => {
      const open = event.currentTarget.open
      setExpanded(open)
      onOpenChange?.(open)
    }}>
      <summary className="group flex cursor-pointer list-none items-start justify-between gap-2 rounded [overflow-wrap:anywhere] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-blue-700 [&::-webkit-details-marker]:hidden">
        <EmailNoteTitle title={title} kind={kind} subtitle={subtitle} hideIcon={hideIcon} />
        <span
          data-note-disclosure-toggle
          className="inline-flex size-6 shrink-0 items-center justify-center rounded border border-blue-900 bg-blue-800 text-base font-bold leading-none text-white group-hover:bg-blue-950 print:hidden"
          aria-label={expanded ? "Mbyll detajet e shënimit" : "Hap detajet e shënimit"}
        >{expanded ? "−" : "+"}</span>
      </summary>
      <OriginalEmailLink sourceUrl={sourceUrl} />
      {outlookUrl && (
        <a href={outlookUrl} title="Kërkon komponentin PrimeFlow për Outlook Classic" className="ml-1 mt-2 inline-flex min-h-7 items-center rounded border border-blue-300 bg-background px-2 font-medium text-blue-700 underline underline-offset-2 focus-visible:outline-2 focus-visible:outline-offset-2 dark:text-blue-300 print:hidden">
          Hap në Outlook Classic
        </a>
      )}
      <div className="mt-2 max-h-72 overflow-y-auto overscroll-contain rounded border bg-background p-2 whitespace-pre-wrap [overflow-wrap:anywhere] print:hidden" tabIndex={0} aria-label="Detajet e shënimit">{children}</div>
    </details>
  )
}

export function NoteEmailPreview({ email, outlookClassic = false, hideIcon = false }: {
  email: NoteEmailPreview; outlookClassic?: boolean; hideIcon?: boolean
}) {
  const outlookUrl = outlookClassic && email.mailbox && email.internet_message_id
    ? `primeflow-outlook://message/${encodeURIComponent(email.mailbox)}/${encodeURIComponent(email.internet_message_id)}`
    : undefined
  return (
    <EmailNoteDisclosure title={email.title} sourceUrl={email.original_email_url} kind={emailSubjectKind(email.subject) ?? emailNoteTitleKind(email.title)} outlookUrl={outlookUrl} hideIcon={hideIcon}>
      {email.summary || NO_EMAIL_SUMMARY}
    </EmailNoteDisclosure>
  )
}

export function emailNoteTitleKind(title: string) {
  return emailSubjectKind(title.replace(EMAIL_NOTE_PREFIX, "").replace(/^\s*\d{1,2}:\d{2}\s*/, ""))
}

export function splitManualEmailNote(content: string) {
  const [heading, ...lines] = content.trimStart().split(/\r?\n/)
  const match = /^(EM (?:INFO PX|IT|HF|PX EU|GA|GMAIL)):\s*\d{1,2}:\d{2}\s+(.+)$/i.exec(heading.trim())
  if (!match) return null
  const body = lines.join("\n").trim()
  const link = MANUAL_EMAIL_LINK.exec(body.split(/\r?\n/).at(-1)?.trim() || "")
  const sourceUrl = originalEmailUrl(link?.[1]) ? link?.[1] : undefined
  return {
    title: `${match[1].toUpperCase()}: 08:00 ${match[2].toUpperCase()}`,
    body: emailNoteTextWithoutLink(body, sourceUrl),
    sourceUrl,
    kind: emailSubjectKind(match[2]),
  }
}

export function reportEmailNoteDetails(text: string, heading: NoteEmailHeading | undefined) {
  const note = text.trim().replace(/\s+/g, " ")
  if (!heading || (note !== heading.original && !note.startsWith(`${heading.original} `))) {
    return isEmailNoteText(note) ? (
      <div className="flex items-start gap-2">
        <EmailNoteIcon />
        <div className="min-w-0 break-words">
          {text}
          <EmailNoteKind kind={emailNoteTitleKind(note)} />
        </div>
      </div>
    ) : null
  }
  const body = emailNoteTextWithoutLink(note.slice(heading.original.length).trim(), heading.original_email_url)
  const kind = emailNoteTitleKind(heading.original) ?? emailNoteTitleKind(heading.title)
  return <EmailNoteDisclosure title={heading.title} sourceUrl={heading.original_email_url} kind={kind}>{body || "Ky shënim nuk ka detaje."}</EmailNoteDisclosure>
}
