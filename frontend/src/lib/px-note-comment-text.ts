import { getTextChangeBounds, type TextMarkRange } from "@/lib/note-markup"

export function projectNoteComments(text: string, commentLines: readonly string[]) {
  const existingLines = commentLines.length ? new Set(text.split("\n").map(line => line.trim())) : new Set<string>()
  const annotation = commentLines.filter(line => !existingLines.has(line)).join("\n")
  const heading = annotation ? /^[\t ]*\S.*$/m.exec(text) : null
  const lineEnd = heading ? heading.index + heading[0].length : 0
  const hasBody = text[lineEnd] === "\n"
  const start = hasBody ? lineEnd + 1 : lineEnd
  const inserted = heading && annotation ? (hasBody ? `${annotation}\n` : `\n${annotation}`) : ""
  const end = start + inserted.length
  const display = text.slice(0, start) + inserted + text.slice(start)

  return {
    text: display,
    toNote: (offset: number) => offset <= start ? offset : Math.max(start, offset - inserted.length),
    toDisplay: (offset: number) => offset < start || (offset === start && !hasBody) ? offset : offset + inserted.length,
    isCommentSelection: (from: number, to: number) => Boolean(inserted) &&
      (hasBody ? from >= start && to < end : from > start && to <= end),
    displayRanges: (ranges: TextMarkRange[]) => inserted ? ranges.flatMap(range => {
      if (range.end <= start) return [range]
      if (range.start >= start) return [{ start: range.start + inserted.length, end: range.end + inserted.length }]
      return [{ start: range.start, end: start }, { start: end, end: range.end + inserted.length }]
    }) : ranges,
  }
}

export function applyNoteCommentTextEdit(note: string, commentLines: readonly string[], nextDisplay: string, caret?: number) {
  const projection = projectNoteComments(note, commentLines)
  const delta = nextDisplay.length - projection.text.length
  let { prefixLength, previousChangeEnd, nextChangeEnd } = getTextChangeBounds(projection.text, nextDisplay)
  if (caret !== undefined && delta > 0 && caret >= delta &&
      nextDisplay.slice(0, caret - delta) + nextDisplay.slice(caret) === projection.text) {
    // A newline typed at the end of a single-line heading otherwise looks
    // like an edit after the matching newline that introduces the comment.
    prefixLength = previousChangeEnd = caret - delta
    nextChangeEnd = caret
  }
  const from = projection.toNote(prefixLength)
  const to = projection.toNote(previousChangeEnd)
  if (projection.isCommentSelection(prefixLength, previousChangeEnd) ||
      (from === to && previousChangeEnd > prefixLength)) {
    return { text: note, cursor: from }
  }
  const inserted = nextDisplay.slice(prefixLength, nextChangeEnd)
  return { text: note.slice(0, from) + inserted + note.slice(to), cursor: from + inserted.length }
}
