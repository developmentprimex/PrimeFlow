import * as React from "react"
import { flushSync } from "react-dom"

import { NEW_NOTE_TEMPLATE } from "@/lib/note-markup"
import type { User } from "@/lib/types"

const NOTE_FIELDS = NEW_NOTE_TEMPLATE.trim().split("\n")
const FIELD_SEPARATOR = "\n\n\n"

export function useNewNoteDraft(user: User | null, normalize?: (text: string) => string) {
  const prefillFields = user?.email?.trim().toLowerCase() === "ga@primexeu.com"
    || user?.username?.trim().toLowerCase() === "gane.arifaj"
  const defaultContent = prefillFields ? NEW_NOTE_TEMPLATE : ""
  const [draft, setDraft] = React.useState<{ text: string; insertedFields: string[] } | null>(null)
  const content = draft?.text ?? defaultContent
  const textareaRef = React.useRef<HTMLTextAreaElement | null>(null)

  const setContent = React.useCallback((value: React.SetStateAction<string>) => {
    setDraft((previous) => {
      const next = typeof value === "function" ? value(previous?.text ?? defaultContent) : value
      return { text: normalize ? normalize(next) : next, insertedFields: previous?.insertedFields ?? [] }
    })
  }, [defaultContent, normalize])

  React.useLayoutEffect(() => {
    if (content === NEW_NOTE_TEMPLATE) textareaRef.current?.setSelectionRange(0, 0)
  }, [content])

  const lines = content.split("\n")
  const normalizedLines = lines.map((line) => line.trim().toUpperCase())
  const missingFields = NOTE_FIELDS.filter((field) => !normalizedLines.some((line) => line.startsWith(field)))
  const insertedFields = draft?.insertedFields ?? []
  const removableLines = new Set(insertedFields.map((field) => normalizedLines.lastIndexOf(field)).filter((index) => index >= 0))
  const canUndoFields = removableLines.size > 0

  function toggleFields() {
    let cursor: number
    if (canUndoFields) {
      const footer = FIELD_SEPARATOR + insertedFields.join("\n")
      const text = content.endsWith(footer)
        ? content.slice(0, -footer.length)
        : lines.filter((_, index) => !removableLines.has(index)).join("\n")
      flushSync(() => setDraft({ text, insertedFields: [] }))
      cursor = text.length
    } else {
      if (!missingFields.length) return
      const prefix = content + FIELD_SEPARATOR
      flushSync(() => setDraft({ text: prefix + missingFields.join("\n"), insertedFields: missingFields }))
      cursor = content.trim() ? prefix.length + missingFields[0].length : 0
    }
    const textarea = textareaRef.current
    textarea?.focus()
    textarea?.setSelectionRange(cursor, cursor)
  }

  function resetAfterSave(submittedContent: string) {
    setDraft((latest) => (latest?.text ?? defaultContent) === submittedContent ? null : latest)
  }

  return { content, setContent, textareaRef, prefillFields, canToggleFields: canUndoFields || missingFields.length > 0, canUndoFields, toggleFields, resetAfterSave }
}
