"use client"

import * as React from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { getPlainMarkedText, parseMarkedNoteContent, renderParsedMarkedRange, toggleMarkedTextSelection } from "@/lib/note-markup"
import type { Task } from "@/lib/types"
import { TableCell } from "@/components/ui/table"

type SavedTitle = { task?: Task; noteId?: string; content: string }

type Props = {
  title: string
  task?: Task
  className?: string
  financeCell?: boolean
  allowTaskEdit?: boolean
  projectTitle?: string | null
  prefix?: React.ReactNode
  editAction?: React.ReactNode
  actions?: React.ReactNode
  children?: React.ReactNode
  onSaved: (result: SavedTitle) => void
}

function getTextSelection(element: HTMLElement | null) {
  const selection = window.getSelection()
  if (!element || !selection?.rangeCount || selection.isCollapsed) return null
  const range = selection.getRangeAt(0)
  if (!element.contains(range.startContainer) || !element.contains(range.endContainer)) return null
  const before = range.cloneRange()
  before.selectNodeContents(element)
  before.setEnd(range.startContainer, range.startOffset)
  const start = before.toString().length
  return { start, end: start + range.toString().length }
}

export function DailyTaskTitleCell({ title, task, className, financeCell, allowTaskEdit, projectTitle, prefix, editAction, actions, children, onSaved }: Props) {
  const { apiFetch, user } = useAuth()
  const textRef = React.useRef<HTMLSpanElement>(null)
  const [expanded, setExpanded] = React.useState(false)
  const [saving, setSaving] = React.useState(false)
  const [selection, setSelection] = React.useState<{ content: string; range: NonNullable<ReturnType<typeof getTextSelection>> } | null>(null)
  const [saved, setSaved] = React.useState<{ title: string; content: string } | null>(null)
  const currentSaved = saved?.title === title ? saved : null
  const shown = currentSaved?.content ?? title
  const parsed = parseMarkedNoteContent(shown)
  const firstLine = parsed.text.match(/^[^\S\n]*\S[^\n]*/m)
  const preview = firstLine?.[0].trim() ?? parsed.text
  const previewStart = firstLine ? (firstLine.index ?? 0) + firstLine[0].indexOf(preview) : 0
  const start = expanded ? 0 : previewStart
  const end = expanded ? parsed.text.length : previewStart + preview.length
  const noteId = task?.ga_note_origin_id || task?.plan_note_origin_id
  const notePath = noteId ? `/${task?.ga_note_origin_id ? "ga-notes" : "plan-notes"}/${noteId}` : null
  const canExpand = preview !== parsed.text || Boolean(notePath)
  const canStrike = Boolean(task && task.is_active !== false && user?.id && (
    allowTaskEdit || task.assigned_to === user.id || task.assignees?.some((entry) => entry.id === user.id)
  ))
  const Cell = financeCell ? TableCell : "td"

  function rememberSelection() {
    const range = getTextSelection(textRef.current)
    setSelection(range ? { content: shown, range } : null)
  }

  async function loadNote(path: string): Promise<{ content: string; updated_at?: string | null }> {
    const response = await apiFetch(path, { cache: "no-store" })
    if (!response.ok) throw new Error("Shënimi burimor nuk u ngarkua.")
    return response.json()
  }

  function toggleExpanded() {
    setSelection(null)
    setExpanded(!expanded)
    if (!expanded && notePath && !currentSaved && !task?.title.startsWith("PROMPT:")) {
      void loadNote(notePath).then(({ content }) => {
        const sourceText = getPlainMarkedText(content).trimStart()
        if (sourceText === parsed.text || sourceText.startsWith(parsed.text.trimEnd() + "\n")) {
          setSaved((current) => current?.title === title ? current : { title, content })
        }
      }).catch(() => {})
    }
  }

  async function strike(range = getTextSelection(textRef.current) ?? (selection?.content === shown ? selection.range : null)) {
    if (!task || !canStrike || !range || saving) return
    const selectedRange = { start: start + range.start, end: start + range.end }
    setSaving(true)
    try {
      const note = notePath ? await loadNote(notePath) : null
      const source = note?.content ?? task.title
      const content = toggleMarkedTextSelection(source, parsed.text, selectedRange)
      if (content === null) {
        toast.error("Teksti ka ndryshuar. Rifresko detyrën dhe përzgjidhe sërish.")
        return
      }
      const response = await apiFetch(notePath ? `${notePath}/task-bundle` : `/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(note
          ? { content, expected_updated_at: note.updated_at }
          : { title: content, expected_title: task.title }),
      })
      if (!response.ok) {
        const error = await response.json().catch(() => null)
        toast.error(typeof error?.detail === "string" ? error.detail : "Vijëzimi nuk u ruajt.")
        return
      }
      const result = await response.json()
      const updatedContent = note ? result.note.content as string : (result as Task).title
      const displayContent = getPlainMarkedText(updatedContent).trim() === parsed.text.trim()
        ? updatedContent
        : toggleMarkedTextSelection(shown, parsed.text, selectedRange)
      if (displayContent !== null) setSaved({ title, content: displayContent })
      window.getSelection()?.removeAllRanges()
      setSelection(null)
      onSaved({ task: note ? undefined : result as Task, noteId: noteId ?? undefined, content: updatedContent })
      window.dispatchEvent(new Event("primex:tasks-changed"))
      toast.success("Vijëzimi u ruajt.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Vijëzimi nuk u ruajt.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <Cell
      className={`${className ?? ""} ${canExpand ? "cursor-pointer" : ""}`}
      onMouseUp={rememberSelection}
      onKeyUp={rememberSelection}
      onClick={(event: React.MouseEvent<HTMLTableCellElement>) => {
        if (!canExpand || window.getSelection()?.toString() || (event.target as HTMLElement).closest("button, a, input, select, textarea, [role=button]")) return
        event.stopPropagation()
        toggleExpanded()
      }}
    >
      <div className="flex min-w-0 items-start gap-2">
        <span className="min-w-0 flex-1 whitespace-pre-wrap break-words [overflow-wrap:anywhere]">
          {prefix}
          {projectTitle ? <span>{projectTitle} : </span> : null}
          <span
            ref={textRef}
            tabIndex={canStrike ? 0 : undefined}
            onKeyDown={canStrike ? (event) => {
              if (!event.ctrlKey || event.shiftKey || event.altKey || event.metaKey || event.key.toLowerCase() !== "x") return
              const range = getTextSelection(textRef.current)
              if (!range) return
              event.preventDefault()
              event.stopPropagation()
              if (!event.repeat) void strike(range)
            } : undefined}
          >
            {renderParsedMarkedRange(parsed, start, end)}
          </span>
        </span>
        {(editAction || actions || canExpand) && (
          <div className="flex shrink-0 flex-col items-end gap-1 print:hidden">
            {editAction}
            {(actions || canExpand) && (
              <div className="flex items-center gap-1">
                {actions}
                {canExpand && (
                  <button
                    type="button"
                    aria-label={expanded ? "Palos detyrën" : "Hap detyrën"}
                    aria-expanded={expanded}
                    className="shrink-0 rounded border border-slate-300 bg-white px-2 py-0.5 text-[10px] font-semibold text-slate-600 hover:bg-slate-50"
                    onClick={(event) => { event.stopPropagation(); toggleExpanded() }}
                  >
                    {expanded ? "-" : "+"}
                  </button>
                )}
              </div>
            )}
          </div>
        )}
      </div>
      {canStrike && (selection || expanded) && (
        <button
          type="button"
          className="mt-1 cursor-pointer rounded border border-slate-300 bg-background px-2 py-0.5 text-[10px] font-semibold normal-case print:hidden"
          title="Përzgjidh tekstin që dëshiron të vijëzosh (Ctrl+X)"
          aria-keyshortcuts="Control+X"
          disabled={saving}
          onMouseDown={(event) => event.preventDefault()}
          onClick={(event) => { event.stopPropagation(); void strike() }}
        >
          {saving ? "Duke ruajtur…" : "Strike / Undo"}
        </button>
      )}
      {children}
    </Cell>
  )
}
