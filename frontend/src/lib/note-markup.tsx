import * as React from "react"

// Note text goes on line 1; the template starts on line 4.
export const NEW_NOTE_TEMPLATE = "\n\n\nDL:\nAM/PM:\nLL:\nSIMBOLI:"

export function hasNewNoteContent(content: string): boolean {
  const text = content.trim()
  return text.length > 0 && text !== NEW_NOTE_TEMPLATE.trim()
}

// Some older titles were saved with a missing leading "[" token, e.g. `[added]]...[/added]]`.
// Accept both forms when parsing so legacy task titles still render cleanly.
const NOTE_MARK_TOKEN_RE = /\[{1,2}(done|added)\]\]|\[{1,2}\/(done|added)\]\]/g

export type TextMarkRange = { start: number; end: number }
const LEGACY_ADD_WORD_RE = /\bADD\b/g

export function normalizeTextRanges(ranges: TextMarkRange[]) {
  const sorted = ranges
    .filter((range) => range.end > range.start)
    .sort((a, b) => a.start - b.start || a.end - b.end)
  const normalized: TextMarkRange[] = []

  for (const range of sorted) {
    const previous = normalized[normalized.length - 1]
    if (previous && range.start <= previous.end) {
      previous.end = Math.max(previous.end, range.end)
    } else {
      normalized.push({ ...range })
    }
  }

  return normalized
}

export function normalizeAddedRanges(text: string, ranges: TextMarkRange[]) {
  const normalized = normalizeTextRanges(ranges)
  const merged: TextMarkRange[] = []

  for (const range of normalized) {
    const previous = merged[merged.length - 1]
    const gap = previous ? text.slice(previous.end, range.start) : ""
    if (previous && /^[ \t]*$/.test(gap)) {
      previous.end = range.end
    } else {
      merged.push({ ...range })
    }
  }

  return merged
}

export function toggleDoneRange(ranges: TextMarkRange[], selectedRange: TextMarkRange) {
  const normalized = normalizeTextRanges(ranges)
  const overlapsExisting = normalized.some(
    (range) => selectedRange.start < range.end && selectedRange.end > range.start
  )

  if (!overlapsExisting) {
    return normalizeTextRanges([...normalized, selectedRange])
  }

  const nextRanges: TextMarkRange[] = []
  for (const range of normalized) {
    if (selectedRange.end <= range.start || selectedRange.start >= range.end) {
      nextRanges.push(range)
      continue
    }
    if (range.start < selectedRange.start) {
      nextRanges.push({ start: range.start, end: selectedRange.start })
    }
    if (selectedRange.end < range.end) {
      nextRanges.push({ start: selectedRange.end, end: range.end })
    }
  }

  return normalizeTextRanges(nextRanges)
}

export function serializeMarkedNoteContent(text: string, doneRanges: TextMarkRange[], addedRanges: TextMarkRange[] = []) {
  const normalizedDoneRanges = normalizeTextRanges(doneRanges)
  const normalizedAddedRanges = normalizeAddedRanges(text, addedRanges)
  const boundaries = new Set([0, text.length])

  normalizedDoneRanges.forEach((range) => {
    boundaries.add(range.start)
    boundaries.add(range.end)
  })
  normalizedAddedRanges.forEach((range) => {
    boundaries.add(range.start)
    boundaries.add(range.end)
  })

  const orderedBoundaries = Array.from(boundaries)
    .filter((boundary) => boundary >= 0 && boundary <= text.length)
    .sort((a, b) => a - b)
  let result = ""

  for (let idx = 0; idx < orderedBoundaries.length - 1; idx += 1) {
    const start = orderedBoundaries[idx]
    const end = orderedBoundaries[idx + 1]
    const segment = text.slice(start, end)
    if (!segment) continue

    const isDone = normalizedDoneRanges.some((range) => range.start <= start && range.end >= end)
    const isAdded = normalizedAddedRanges.some((range) => range.start <= start && range.end >= end)
    let markedSegment = segment

    if (isAdded) markedSegment = `[[added]]${markedSegment}[[/added]]`
    if (isDone) markedSegment = `[[done]]${markedSegment}[[/done]]`

    result += markedSegment
  }

  return result
}

export function getTextChangeBounds(previousText: string, nextText: string) {
  let prefixLength = 0
  while (
    prefixLength < previousText.length &&
    prefixLength < nextText.length &&
    previousText[prefixLength] === nextText[prefixLength]
  ) {
    prefixLength += 1
  }

  let suffixLength = 0
  while (
    suffixLength < previousText.length - prefixLength &&
    suffixLength < nextText.length - prefixLength &&
    previousText[previousText.length - 1 - suffixLength] === nextText[nextText.length - 1 - suffixLength]
  ) {
    suffixLength += 1
  }

  const previousChangeEnd = previousText.length - suffixLength
  const nextChangeEnd = nextText.length - suffixLength

  return { prefixLength, previousChangeEnd, nextChangeEnd }
}

export function adjustTextRangesForTextChange(previousText: string, nextText: string, ranges: TextMarkRange[]) {
  if (previousText === nextText) return ranges

  const { prefixLength, previousChangeEnd, nextChangeEnd } = getTextChangeBounds(previousText, nextText)
  const delta = nextChangeEnd - previousChangeEnd

  return normalizeTextRanges(
    ranges
      .map((range) => {
        if (range.end <= prefixLength) return range
        if (range.start >= previousChangeEnd) {
          return { start: range.start + delta, end: range.end + delta }
        }

        const start = range.start <= prefixLength ? range.start : prefixLength
        const end = range.end >= previousChangeEnd ? range.end + delta : prefixLength
        return { start, end }
      })
      .filter((range) => range.end > range.start)
  )
}

export function addInsertedTextRange(previousText: string, nextText: string, ranges: TextMarkRange[]) {
  if (previousText === nextText) return normalizeAddedRanges(nextText, ranges)

  const { prefixLength, nextChangeEnd } = getTextChangeBounds(previousText, nextText)
  const adjustedRanges = adjustTextRangesForTextChange(previousText, nextText, ranges)
  if (nextChangeEnd <= prefixLength) return normalizeAddedRanges(nextText, adjustedRanges)

  const insertedText = nextText.slice(prefixLength, nextChangeEnd)
  if (!insertedText.trim()) return normalizeAddedRanges(nextText, adjustedRanges)

  return normalizeAddedRanges(nextText, [...adjustedRanges, { start: prefixLength, end: nextChangeEnd }])
}

export function getNoteMarkClass(isDone: boolean, isAdded: boolean) {
  if (isDone && isAdded) {
    return "rounded bg-blue-100 px-1 text-emerald-900 ring-1 ring-blue-300 line-through decoration-emerald-700 decoration-2"
  }
  if (isAdded) return "rounded bg-blue-200 px-1 text-blue-950 ring-1 ring-blue-300"
  if (isDone) {
    return "rounded bg-emerald-100 px-1 text-emerald-800 line-through decoration-emerald-700 decoration-2"
  }
  return ""
}

export function parseMarkedNoteContent(content?: string | null): {
  text: string
  doneRanges: TextMarkRange[]
  addedRanges: TextMarkRange[]
} {
  if (!content) return { text: "", doneRanges: [], addedRanges: [] }

  const doneRanges: TextMarkRange[] = []
  const addedRanges: TextMarkRange[] = []
  const openMarks: Record<"done" | "added", number[]> = { done: [], added: [] }
  let text = ""
  let lastIndex = 0
  let match: RegExpExecArray | null

  NOTE_MARK_TOKEN_RE.lastIndex = 0
  while ((match = NOTE_MARK_TOKEN_RE.exec(content)) !== null) {
    text += content.slice(lastIndex, match.index)

    const openingMark = match[1] as "done" | "added" | undefined
    const closingMark = match[2] as "done" | "added" | undefined
    if (openingMark) {
      openMarks[openingMark].push(text.length)
    } else if (closingMark) {
      const start = openMarks[closingMark].pop()
      if (start !== undefined && text.length > start) {
        const targetRanges = closingMark === "done" ? doneRanges : addedRanges
        targetRanges.push({ start, end: text.length })
      }
    }

    lastIndex = match.index + match[0].length
  }
  text += content.slice(lastIndex)

  const legacyAddedRanges: TextMarkRange[] = []
  let legacyMatch: RegExpExecArray | null
  LEGACY_ADD_WORD_RE.lastIndex = 0
  while ((legacyMatch = LEGACY_ADD_WORD_RE.exec(text)) !== null) {
    legacyAddedRanges.push({
      start: legacyMatch.index,
      end: legacyMatch.index + legacyMatch[0].length,
    })
  }

  return {
    text,
    doneRanges: normalizeTextRanges(doneRanges),
    addedRanges: normalizeAddedRanges(text, [...addedRanges, ...legacyAddedRanges]),
  }
}

export function getPlainMarkedText(content?: string | null) {
  return parseMarkedNoteContent(content).text
}

export function replaceMarkedNoteText(value: string, next: string) {
  const { text, doneRanges, addedRanges } = parseMarkedNoteContent(value)
  if (text === next) return value
  return serializeMarkedNoteContent(
    next,
    adjustTextRangesForTextChange(text, next, doneRanges),
    adjustTextRangesForTextChange(text, next, addedRanges),
  )
}

function titleCommentBlock(text: string) {
  const lines = text.split("\n")
  const heading = lines.findIndex(line => line.trim())
  let end = heading + 1
  while (heading >= 0 && lines[end]?.trim().startsWith("COM: ")) end++
  return { lines, heading, end }
}

export function taskTitleWithoutComments(title: string) {
  const { lines, heading, end } = titleCommentBlock(getPlainMarkedText(title))
  return [...lines.slice(0, heading + 1), ...lines.slice(end)].join("\n").trim()
}

export function withTaskTitleComments(source: ReturnType<typeof parseMarkedNoteContent>, taskTitle?: string) {
  if (!taskTitle) return { parsed: source, insertion: null }
  const taskBlock = titleCommentBlock(getPlainMarkedText(taskTitle))
  const sourceBlock = titleCommentBlock(source.text)
  if (sourceBlock.heading < 0) return { parsed: source, insertion: null }
  const existing = sourceBlock.lines.slice(sourceBlock.heading + 1, sourceBlock.end).map(line => line.trim())
  const missing = taskBlock.lines.slice(taskBlock.heading + 1, taskBlock.end).map(line => line.trim()).filter(line => {
    const match = existing.indexOf(line)
    if (match < 0) return true
    existing.splice(match, 1)
    return false
  })
  if (!missing.length) return { parsed: source, insertion: null }

  const start = sourceBlock.lines.slice(0, sourceBlock.heading + 1).join("\n").length
  const added = "\n" + missing.join("\n")
  const text = source.text.slice(0, start) + added + source.text.slice(start)
  return {
    parsed: {
      text,
      doneRanges: adjustTextRangesForTextChange(source.text, text, source.doneRanges),
      addedRanges: adjustTextRangesForTextChange(source.text, text, source.addedRanges),
    },
    insertion: { start, end: start + added.length },
  }
}

export function mergeTaskTitleComments(content: string, taskTitle: string) {
  if (content === taskTitle) return content
  const { parsed, insertion } = withTaskTitleComments(parseMarkedNoteContent(content), taskTitle)
  return insertion ? serializeMarkedNoteContent(parsed.text, parsed.doneRanges, parsed.addedRanges) : content
}

const miraBzAddition = "[[added]]Mira BZ · "

export function hasMiraBzTitleAddition(title: string) {
  return title.includes(miraBzAddition)
}

export function mergeMiraBzTitleAdditions(content: string, taskTitle: string) {
  if (content === taskTitle || !hasMiraBzTitleAddition(taskTitle)) return content
  const newline = content.includes("\r\n") ? "\r\n" : "\n"
  const lines = content.split(newline)
  const existing = new Set(lines.map(line => getPlainMarkedText(line).trim()))
  const additions = taskTitle.split(/\r?\n/).filter(line =>
    hasMiraBzTitleAddition(line) && !existing.has(getPlainMarkedText(line).trim()))
  if (!additions.length) return content
  const { end } = titleCommentBlock(getPlainMarkedText(content))
  lines.splice(end, 0, ...additions)
  return lines.join(newline)
}

export const CLAUDE_POINT_LABEL = "Shtuar nga Claude"
export const CLAUDE_POINT_PREFIX = CLAUDE_POINT_LABEL + " · "

export function missingLinkedClaudePoints(content: string, linkedPoints: readonly string[] = []) {
  const pointKey = (line: string) => {
    const parsed = parseMarkedNoteContent(line)
    const stamp = parsed.text.match(/ \d{2}:\d{2} \d{2}\.\d{2}\s*$/)
    const text = (stamp && parsed.doneRanges.some((range) => range.end === stamp.index)
      ? parsed.text.slice(0, stamp.index) : parsed.text).trim()
    if (!text.startsWith(CLAUDE_POINT_PREFIX)) return null
    return text.slice(CLAUDE_POINT_PREFIX.length).replace(/^\d+[.)]\s+/, "").replace(/\s+/g, " ")
  }
  const existing = new Set(content.split(/\r?\n/).map(pointKey))
  return linkedPoints.filter((point) => {
    const key = pointKey(point)
    if (!key || existing.has(key)) return false
    existing.add(key)
    return true
  })
}

export function mergeLinkedClaudePoints(content: string, linkedPoints?: readonly string[]) {
  const missing = missingLinkedClaudePoints(content, linkedPoints)
  if (!missing.length) return content
  const newline = content.includes("\r\n") ? "\r\n" : "\n"
  return [content.trimEnd(), ...missing].filter(Boolean).join(newline)
}

export type PendingClaude = { source: boolean; points: string[]; steps: string[]; confirmed_at?: string | null }

export function isPendingClaudePoint(text: string, points?: string[]) {
  const line = text.trim()
  return line.startsWith(CLAUDE_POINT_PREFIX) &&
    points?.includes(line.slice(CLAUDE_POINT_PREFIX.length).replace(/\s+\d\d:\d\d \d\d\.\d\d$/, ""))
}

export function ClaudePointBadge() {
  return <span className="claude-origin" data-claude-point="true" role="img"
    title={CLAUDE_POINT_LABEL} aria-label={CLAUDE_POINT_LABEL} />
}

export function ClaudePointOffset() {
  // Range.toString() and textContent must retain the editor's original offsets.
  return <span hidden aria-hidden="true">{CLAUDE_POINT_PREFIX}</span>
}

export function renderClaudePoint(text: string) {
  return text.startsWith(CLAUDE_POINT_PREFIX)
    ? <><ClaudePointOffset />{text.slice(CLAUDE_POINT_PREFIX.length)}<ClaudePointBadge /></>
    : text
}

export function renderMarkedNoteContent(content?: string | null, emptyFallback: React.ReactNode = "-") {
  if (!content) return emptyFallback
  const parsed = parseMarkedNoteContent(content)
  return renderParsedMarkedRange(parsed, 0, parsed.text.length)
}

export function renderParsedMarkedRange(
  parsed: ReturnType<typeof parseMarkedNoteContent>,
  startOffset: number,
  endOffset: number,
  pending?: PendingClaude,
  attributedSteps: readonly string[] = [],
) {
  if (attributedSteps.length || (pending && !pending.confirmed_at && (pending.source || pending.points.length))) {
    let offset = startOffset
    return parsed.text.slice(startOffset, endOffset).split("\n").map((line, index) => {
      const from = offset
      offset += line.length + 1
      const step = line.trim()
      const attributed = attributedSteps.includes(step)
      const fresh = pending && !pending.confirmed_at &&
        ((pending.source && from === 0) || isPendingClaudePoint(line, pending.points) ||
          (attributed && pending.steps.includes(step)))
      return <React.Fragment key={from}>{index > 0 && "\n"}<span className={fresh ? "claude-pending" : undefined}>
        {renderParsedMarkedRange(parsed, from, from + line.length)}
        {attributed && <ClaudePointBadge />}
      </span></React.Fragment>
    })
  }
  const boundaries = new Set([startOffset, endOffset])
  for (const range of [...parsed.doneRanges, ...parsed.addedRanges]) {
    if (range.end > startOffset && range.start < endOffset) {
      boundaries.add(Math.max(startOffset, range.start))
      boundaries.add(Math.min(endOffset, range.end))
    }
  }

  // Preserve every character so Strike / Undo uses the same offsets as the editor.
  const labels = new Set<number>()
  const pointEnds = new Set<number>()
  for (let at = parsed.text.indexOf(CLAUDE_POINT_PREFIX, startOffset);
    at !== -1 && at + CLAUDE_POINT_PREFIX.length <= endOffset;
    at = parsed.text.indexOf(CLAUDE_POINT_PREFIX, at + CLAUDE_POINT_PREFIX.length)) {
    if (at && parsed.text[at - 1] !== "\n") continue
    const stop = at + CLAUDE_POINT_PREFIX.length
    const newline = parsed.text.indexOf("\n", stop)
    const lineEnd = newline < 0 ? endOffset : Math.min(newline, endOffset)
    pointEnds.add(lineEnd)
    boundaries.add(lineEnd)
    labels.add(at)
    boundaries.forEach((boundary) => { if (boundary > at && boundary < stop) boundaries.delete(boundary) })
    boundaries.add(at)
    boundaries.add(stop)
  }
  const ordered = Array.from(boundaries).sort((a, b) => a - b)
  return ordered.slice(0, -1).map((start, index) => {
    const end = ordered[index + 1]
    if (labels.has(start)) return <ClaudePointOffset key={start} />
    const segment = parsed.text.slice(start, end)
    const isDone = parsed.doneRanges.some((range) => range.start <= start && range.end >= end)
    const isAdded = parsed.addedRanges.some((range) => range.start <= start && range.end >= end)
    const className = getNoteMarkClass(isDone, isAdded)
    const body = className ? <span key={`${start}-${end}`} className={className}>{segment}</span> : segment
    return pointEnds.has(end) ? [body, <ClaudePointBadge key={`point-${end}`} />] : body
  })
}

export function toggleMarkedTextSelection(content: string, displayedText: string, selection: TextMarkRange) {
  const { text, doneRanges, addedRanges } = parseMarkedNoteContent(content)
  const offset = text.indexOf(displayedText)
  if (
    offset < 0 ||
    text.indexOf(displayedText, offset + 1) !== -1 ||
    selection.start < 0 ||
    selection.end > displayedText.length ||
    selection.start >= selection.end ||
    !displayedText.slice(selection.start, selection.end).trim()
  ) return null
  return serializeMarkedNoteContent(text, toggleDoneRange(doneRanges, {
    start: offset + selection.start,
    end: offset + selection.end,
  }), addedRanges)
}

/** PX Notes task presentation: first meaningful line is primary, details keep their line breaks. */
export function MarkedTaskBlock({
  content,
  ordinal,
  className,
  headingLevel,
}: {
  content?: string | null
  ordinal?: number
  className?: string
  headingLevel?: number
}) {
  const parsed = parseMarkedNoteContent(content)
  const lineRanges: Array<{ start: number; end: number; meaningful: boolean }> = []
  let start = 0
  for (const line of parsed.text.split("\n")) {
    lineRanges.push({ start, end: start + line.length, meaningful: Boolean(line.trim()) })
    start += line.length + 1
  }
  const titleIndex = lineRanges.findIndex((line) => line.meaningful)

  if (titleIndex < 0) return <span className={className}>—</span>

  return (
    <div className={["flex min-w-0 items-start gap-2", className].filter(Boolean).join(" ")}>
      {ordinal != null ? (
        <span className="w-6 shrink-0 text-right text-sm font-bold tabular-nums text-slate-500">
          {ordinal}.
        </span>
      ) : null}
      <div className="min-w-0 flex-1 whitespace-pre-wrap break-words">
        {lineRanges.map((line, index) => {
          if (index < titleIndex) return null
          const contentNode = renderParsedMarkedRange(parsed, line.start, line.end)
          return index === titleIndex ? (
            <div key={line.start} role={headingLevel ? "heading" : undefined} aria-level={headingLevel} className="font-semibold leading-5 text-slate-900">{contentNode}</div>
          ) : (
            <div key={line.start} className="min-h-[1.15rem] text-xs font-normal leading-[1.15rem] text-slate-700">{contentNode}</div>
          )
        })}
      </div>
    </div>
  )
}
