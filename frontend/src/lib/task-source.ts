export const CLAUDE_SOURCE_LABEL = "Nga Claude"

export function claudeSourceSuffix(fromClaude?: boolean) {
  return fromClaude ? ` [${CLAUDE_SOURCE_LABEL}]` : ""
}

export function claudeSourcePrintBadge(fromClaude?: boolean) {
  return fromClaude
    ? ` <span style="display:inline-block;border:1px solid #7dd3fc;border-radius:10px;background:#e0f2fe;color:#0c4a6e;padding:0 4px;white-space:nowrap">${CLAUDE_SOURCE_LABEL}</span>`
    : ""
}
