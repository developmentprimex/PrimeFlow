"use client"

import * as React from "react"
import { Strikethrough } from "lucide-react"
import { EmailTaskMarker } from "@/components/note-email-preview"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { addInsertedTextRange, adjustTextRangesForTextChange, parseMarkedNoteContent, renderMarkedNoteContent, replaceMarkedNoteText, serializeMarkedNoteContent, toggleDoneRange } from "@/lib/note-markup"

export function TaskTitleStrikeEditor({
  id, value, onChange, disabled, className, enableStrike = true, rows = 3, placeholder, uppercaseHeading = false, autoFocus,
}: {
  id?: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
  enableStrike?: boolean
  rows?: number
  placeholder?: string
  uppercaseHeading?: boolean
  autoFocus?: boolean
}) {
  const textareaRef = React.useRef<HTMLTextAreaElement>(null)
  const { text, doneRanges, addedRanges } = parseMarkedNoteContent(value)

  const toggleStrike = () => {
    const textarea = textareaRef.current
    if (!textarea) return
    const { selectionStart, selectionEnd } = textarea
    const hasSelection = selectionStart !== selectionEnd
    const start = hasSelection ? selectionStart : text.slice(0, selectionStart).lastIndexOf("\n") + 1
    const lineEnd = text.indexOf("\n", selectionEnd)
    const end = hasSelection ? selectionEnd : lineEnd === -1 ? text.length : lineEnd
    if (!text.slice(start, end).trim()) return
    onChange(serializeMarkedNoteContent(text, toggleDoneRange(doneRanges, { start, end }), addedRanges))
    textarea.focus({ preventScroll: true })
    textarea.setSelectionRange(selectionStart, selectionEnd)
  }

  return (
    <>
      {enableStrike && <EmailTaskMarker title={text} />}
      {enableStrike && !disabled && (
        <Button type="button" size="sm" variant="outline"
          title="Select text or place the cursor on a line"
          onMouseDown={(event) => event.preventDefault()} onClick={toggleStrike}>
          <Strikethrough className="size-4" />
          Strike / undo
        </Button>
      )}
      <Textarea
        id={id}
        ref={textareaRef}
        aria-label={id ? undefined : "Title"}
        value={text}
        onChange={(event) => {
          const input = event.currentTarget.value
          const next = uppercaseHeading ? input.replace(/^[^\n]*/, (line) => line.toUpperCase()) : input
          onChange(enableStrike ? serializeMarkedNoteContent(
            next,
            adjustTextRangesForTextChange(text, next, doneRanges),
            addInsertedTextRange(text, next, addedRanges),
          ) : replaceMarkedNoteText(value, next))
        }}
        disabled={disabled}
        rows={rows}
        placeholder={placeholder}
        autoFocus={autoFocus}
        className={className}
      />
      {enableStrike && doneRanges.length > 0 && (
        <div className="whitespace-pre-wrap break-words rounded-md border px-3 py-2 text-sm">
          {renderMarkedNoteContent(value)}
        </div>
      )}
    </>
  )
}
