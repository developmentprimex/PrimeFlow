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
  const [border, background, color] = noteRead ? ["#fdba74", "#fff7ed", "#7c2d12"] : ["#fb923c", "#ffedd5", "#7c2d12"]
  return ` <span style="display:inline-block;border:1px solid ${border};border-radius:10px;background:${background};color:${color};padding:0 4px;font-weight:700;white-space:nowrap;print-color-adjust:exact">${claudeSourceLabel(noteRead)}</span>`
}
