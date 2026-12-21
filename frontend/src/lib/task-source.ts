export const CLAUDE_SOURCE_LABEL = "Nga Claude"

export function claudeSourceSuffix(fromClaude?: boolean, noteRead?: boolean | null) {
  return fromClaude ? ` [${claudeSourceLabel(noteRead)}]` : ""
}

export function claudeSourceLabel(noteRead?: boolean | null) {
  if (noteRead == null) return CLAUDE_SOURCE_LABEL
  return `${CLAUDE_SOURCE_LABEL} · ${noteRead ? "E lexuar" : "E palexuar"}`
}

export function claudeSourcePrintBadge(fromClaude?: boolean, noteRead?: boolean | null) {
  if (!fromClaude) return ""
  const [border, background, color] = noteRead ? ["#cbd5e1", "#f8fafc", "#334155"] : ["#7dd3fc", "#e0f2fe", "#0c4a6e"]
  return ` <span style="display:inline-block;border:1px solid ${border};border-radius:10px;background:${background};color:${color};padding:0 4px;white-space:nowrap">${claudeSourceLabel(noteRead)}</span>`
}
