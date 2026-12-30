"use client"

import * as React from "react"
import { toast } from "sonner"
import { useAuth } from "@/lib/auth"
import { onSourceNoteSaved, notifySourceNoteSaved } from "@/lib/source-note-saved"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { CLAUDE_POINT_PREFIX, getPlainMarkedText, parseMarkedNoteContent, renderMarkedNoteContent, renderParsedMarkedRange, toggleMarkedTextSelection, withTaskTitleComments, type TextMarkRange } from "@/lib/note-markup"
import type { Task } from "@/lib/types"
import { TableCell } from "@/components/ui/table"
import { EmailTaskMarker } from "@/components/note-email-preview"
import { ClaudePointBadge, isPendingClaudePoint, type PendingClaude } from "@/lib/note-markup"

type SavedTitle = { task?: Task; noteId?: string; content: string }

type Props = {
  pending?: PendingClaude
  attributedSteps?: string[]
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

export function DailyTaskTitleCell({ title, task, className, financeCell, allowTaskEdit, projectTitle, prefix, editAction, actions, children, onSaved, pending, attributedSteps }: Props) {
  const { apiFetch, user } = useAuth()
  const textRef = React.useRef<HTMLSpanElement>(null)
  const shortcutSelection = React.useRef<{ taskId: string; text: string; start: number; range: TextMarkRange } | null>(null)
  const savedTaskTitle = React.useRef<{ taskId: string; previousTitle: string; title: string } | null>(null)
  const noteId = task?.plan_note_origin_id || task?.ga_note_origin_id
  const notePath = noteId ? `/${task?.plan_note_origin_id ? "plan-notes" : "ga-notes"}/${noteId}` : null
  const identity = notePath ?? task?.id ?? title
  const [toggle, setToggle] = React.useState<{ id: string; open: boolean } | null>(null)
  const expanded = toggle?.id === identity ? toggle.open : Boolean(notePath || title.includes(CLAUDE_POINT_PREFIX))
  const [saving, setSaving] = React.useState(false)
  const [selection, setSelection] = React.useState<{ content: string; range: NonNullable<ReturnType<typeof getTextSelection>> } | null>(null)
  const [saved, setSaved] = React.useState<{ id: string; title: string; content: string } | null>(null)
  const currentSaved = saved?.id === identity && (notePath || saved.title === title) ? saved : null
  const shown = currentSaved?.content ?? title
  const fetchRef = React.useRef(apiFetch)
  React.useEffect(() => { fetchRef.current = apiFetch }, [apiFetch])
  // The report title can be shortened or out of date. Read the same source as Edit Note.
  React.useEffect(() => {
    if (!notePath) return
    const controller = new AbortController()
    const unsubscribe = onSourceNoteSaved(notePath, content => {
      // A GET started before Save must never replace the PATCH response.
      controller.abort()
      shortcutSelection.current = null
      setSelection(null)
      setSaved({ id: identity, title, content })
      if (!expanded) setToggle({ id: identity, open: true })
    })
    if (!expanded) return unsubscribe
    void fetchRef.current(notePath, { cache: "no-store", signal: controller.signal })
      .then(async response => response?.ok ? response.json() : null)
      .then(note => {
        if (controller.signal.aborted || typeof note?.content !== "string") return
        setSaved({ id: identity, title, content: note.content })
      })
      .catch(() => { /* Keep the report text if the source is unavailable. */ })
    return () => {
      unsubscribe()
      controller.abort()
    }
  }, [expanded, notePath, identity, title, task?.updated_at])
  const sourceParsed = parseMarkedNoteContent(shown)
  const { parsed, insertion } = withTaskTitleComments(sourceParsed, noteId ? task?.title : undefined)
  const firstLine = parsed.text.match(/^[^\S\n]*\S[^\n]*/m)
  const preview = firstLine?.[0].trim() ?? parsed.text
  const previewStart = firstLine ? (firstLine.index ?? 0) + firstLine[0].indexOf(preview) : 0
  const start = expanded ? 0 : previewStart
  const end = expanded ? parsed.text.length : previewStart + preview.length
  const visibleLines = new Set(parsed.text.split("\n").map(line => line.trim()))
  const claudeSteps = [...new Set(attributedSteps ?? pending?.steps ?? [])]
  const claudeAdditions = new Map<string, string>()
  for (const line of expanded ? (task?.title ?? "").split(/\r?\n/) : []) {
    const text = getPlainMarkedText(line).trim()
    if (text.startsWith(CLAUDE_POINT_PREFIX) && !visibleLines.has(text)) {
      claudeAdditions.set(text, line)
    }
  }
  const canExpand = preview !== parsed.text || Boolean(notePath)
  const canStrike = Boolean(task && task.is_active !== false && user?.id && (
    allowTaskEdit || task.assigned_to === user.id || task.assignees?.some((entry) => entry.id === user.id)
  ))
  const Cell = financeCell ? TableCell : "td"

  function rememberSelection() {
    const range = getTextSelection(textRef.current)
    setSelection(range ? { content: parsed.text, range } : null)
    return range
  }

  function focusSelectedTitle() {
    const range = rememberSelection()
    const text = textRef.current
    if (!range || !canStrike || !text || document.activeElement === text) return
    const selection = window.getSelection()
    if (!selection?.anchorNode || !selection.focusNode) return
    const { anchorNode, anchorOffset, focusNode, focusOffset } = selection
    text.focus({ preventScroll: true })
    selection.setBaseAndExtent(anchorNode, anchorOffset, focusNode, focusOffset)
  }

  async function loadNote(path: string): Promise<{ content: string; updated_at?: string | null }> {
    const response = await apiFetch(path, { cache: "no-store" })
    if (!response.ok) throw new Error("Shënimi burimor nuk u ngarkua.")
    return response.json()
  }

  function toggleExpanded() {
    shortcutSelection.current = null
    setSelection(null)
    setToggle({ id: identity, open: !expanded })
  }

  async function strike(range = getTextSelection(textRef.current) ?? (selection?.content === parsed.text ? selection.range : null)) {
    if (!task || !canStrike || !range || saving) return
    const sourceOffset = (offset: number) => insertion
      ? offset - Math.max(0, Math.min(offset, insertion.end) - insertion.start)
      : offset
    const selectedRange = { start: sourceOffset(start + range.start), end: sourceOffset(start + range.end) }
    if (selectedRange.start === selectedRange.end) return
    setSaving(true)
    try {
      const note = notePath ? await loadNote(notePath) : null
      const lastSave = savedTaskTitle.current
      // The title returned by PATCH can reach the cell before the report refresh.
      const taskTitle = lastSave?.taskId === task.id && lastSave.previousTitle === task.title ? lastSave.title : task.title
      const source = note?.content ?? taskTitle
      const content = toggleMarkedTextSelection(source, sourceParsed.text, selectedRange)
      if (content === null) {
        toast.error("Teksti ka ndryshuar. Rifresko detyrën dhe përzgjidhe sërish.")
        return
      }
      const response = await apiFetch(notePath ? `${notePath}/task-bundle` : `/tasks/${task.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(note
          ? { content, expected_updated_at: note.updated_at }
          : { title: content, expected_title: taskTitle }),
      })
      if (!response.ok) {
        if (response.status === 409) savedTaskTitle.current = null
        const error = await response.json().catch(() => null)
        toast.error(typeof error?.detail === "string" ? error.detail : "Vijëzimi nuk u ruajt.")
        return
      }
      const result = await response.json()
      const updatedContent = note ? result.note.content as string : (result as Task).title
      if (!note) savedTaskTitle.current = { taskId: task.id, previousTitle: task.title, title: updatedContent }
      const displayContent = getPlainMarkedText(updatedContent).trim() === sourceParsed.text.trim()
        ? updatedContent
        : toggleMarkedTextSelection(shown, sourceParsed.text, selectedRange)
      if (notePath) notifySourceNoteSaved(notePath, updatedContent)
      else if (displayContent !== null) setSaved({ id: identity, title, content: displayContent })
      const liveSelection = getTextSelection(textRef.current)
      if (liveSelection?.start === range.start && liveSelection.end === range.end) window.getSelection()?.removeAllRanges()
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
      onPointerDown={() => { shortcutSelection.current = null }}
      onMouseUp={focusSelectedTitle}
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
          <EmailTaskMarker title={parsed.text} />
          {projectTitle ? <span>{projectTitle} : </span> : null}
          <span
            ref={textRef}
            className={notePath ? "normal-case" : undefined}
            tabIndex={canStrike ? 0 : undefined}
            onMouseDown={canStrike ? (event) => event.stopPropagation() : undefined}
            onBlur={() => { shortcutSelection.current = null }}
            onKeyDown={canStrike ? (event) => {
              if (!event.ctrlKey || event.shiftKey || event.altKey || event.metaKey || event.key.toLowerCase() !== "x") {
                if (!["Control", "Shift", "Alt", "Meta"].includes(event.key)) shortcutSelection.current = null
                return
              }
              const remembered = shortcutSelection.current
              const browserSelection = window.getSelection()
              const range = getTextSelection(textRef.current) ?? (
                browserSelection?.isCollapsed && remembered?.taskId === task?.id && remembered?.text === parsed.text && remembered.start === start
                  ? remembered.range
                  : null
              )
              if (!range) return
              event.preventDefault()
              event.stopPropagation()
              if (event.repeat || saving || !task) return
              shortcutSelection.current = { taskId: task.id, text: parsed.text, start, range }
              void strike(range)
            } : undefined}
          >
            {renderParsedMarkedRange(parsed, start, end, pending, claudeSteps)}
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
      {Array.from(claudeAdditions, ([text, line]) => (
        <div key={text} className={`mt-0.5 whitespace-pre-wrap normal-case ${isPendingClaudePoint(text, pending?.points) ? "claude-pending" : ""}`}>
          {renderMarkedNoteContent(line)}
        </div>
      ))}
      {claudeSteps.filter(step => !visibleLines.has(step) && !visibleLines.has(CLAUDE_POINT_PREFIX + step) &&
        !claudeAdditions.has(CLAUDE_POINT_PREFIX + step)).map(step => (
        <div key={step} className={`mt-0.5 whitespace-pre-wrap normal-case ${pending?.steps.includes(step) ? "claude-pending" : ""}`}>
          {step}<ClaudePointBadge />
        </div>
      ))}
      {canStrike && (selection || expanded) && (
        <button
          type="button"
          className="mt-1 cursor-pointer rounded border border-slate-300 bg-background px-2 py-0.5 text-[10px] font-semibold normal-case print:hidden"
          title="Përzgjidh tekstin dhe shtyp Ctrl+X. Shtype përsëri për ta kthyer vijëzimin."
          aria-keyshortcuts="Control+X"
          disabled={saving}
          onMouseDown={(event) => event.preventDefault()}
          onClick={(event) => { event.stopPropagation(); void strike() }}
        >
          {saving ? "Duke ruajtur…" : "Strike / Undo"}
        </button>
      )}
      {pending?.source ? (
        <div className="mt-1 normal-case print:hidden"><ClaudeSourceBadge label="Nga Claude · E re" /></div>
      ) : task?.from_claude && !financeCell && (
        <div className="mt-1 normal-case">
          <ClaudeSourceBadge read={Boolean(task.ga_note_origin_id)} label={task.ga_note_origin_id ? "Nga Claude · PX Notes" : "Detyrë e re nga Claude"} />
        </div>
      )}
      {children}
    </Cell>
  )
}
