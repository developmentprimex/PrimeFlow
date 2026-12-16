"use client"

import * as React from "react"
import { Strikethrough } from "lucide-react"
import { EmailTaskMarker } from "@/components/note-email-preview"
import { Button } from "@/components/ui/button"
import { Textarea } from "@/components/ui/textarea"
import { addInsertedTextRange, adjustTextRangesForTextChange, parseMarkedNoteContent, renderMarkedNoteContent, serializeMarkedNoteContent, toggleDoneRange } from "@/lib/note-markup"

export function TaskTitleStrikeEditor({ id, value, onChange, disabled, className }: {
  id?: string
  value: string
  onChange: (value: string) => void
  disabled?: boolean
  className?: string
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
      <EmailTaskMarker title={text} />
      {!disabled && (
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
          const next = event.currentTarget.value
          onChange(serializeMarkedNoteContent(
            next,
            adjustTextRangesForTextChange(text, next, doneRanges),
            addInsertedTextRange(text, next, addedRanges),
          ))
        }}
        disabled={disabled}
        rows={3}
        className={className}
      />
      {doneRanges.length > 0 && (
        <div className="whitespace-pre-wrap break-words rounded-md border px-3 py-2 text-sm">
          {renderMarkedNoteContent(value)}
        </div>
      )}
    </>
  )
}
