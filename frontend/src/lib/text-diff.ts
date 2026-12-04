// Line and word comparison for side-by-side review of knowledge changes.

export type DiffRow = {
  kind: "same" | "changed" | "removed" | "added"
  left?: string
  right?: string
  leftNo?: number
  rightNo?: number
}

export type DiffSummary = { rows: DiffRow[]; added: number; removed: number; changed: number }
export type WordPart = { text: string; changed: boolean }

// Above this many line pairs the middle is compared as one changed block (still correct, less precise).
const MAX_CELLS = 4_000_000
const MAX_WORD_CELLS = 250_000

function lcsOps<T>(a: T[], b: T[], cap: number): ("same" | "removed" | "added")[] | null {
  const n = a.length
  const m = b.length
  if (n * m > cap) return null
  const dp = new Uint32Array((n + 1) * (m + 1))
  for (let i = n - 1; i >= 0; i--) {
    for (let j = m - 1; j >= 0; j--) {
      dp[i * (m + 1) + j] = a[i] === b[j]
        ? dp[(i + 1) * (m + 1) + j + 1] + 1
        : Math.max(dp[(i + 1) * (m + 1) + j], dp[i * (m + 1) + j + 1])
    }
  }
  const ops: ("same" | "removed" | "added")[] = []
  let i = 0
  let j = 0
  while (i < n && j < m) {
    if (a[i] === b[j]) { ops.push("same"); i++; j++ }
    else if (dp[(i + 1) * (m + 1) + j] >= dp[i * (m + 1) + j + 1]) { ops.push("removed"); i++ }
    else { ops.push("added"); j++ }
  }
  while (i++ < n) ops.push("removed")
  while (j++ < m) ops.push("added")
  return ops
}

export function splitLines(text: string): string[] {
  if (!text) return []
  const lines = text.replace(/\r\n?/g, "\n").split("\n")
  if (lines.length > 1 && lines[lines.length - 1] === "") lines.pop()
  return lines
}

export function diffLines(before: string, after: string): DiffSummary {
  const a = splitLines(before)
  const b = splitLines(after)
  let start = 0
  while (start < a.length && start < b.length && a[start] === b[start]) start++
  let endA = a.length
  let endB = b.length
  while (endA > start && endB > start && a[endA - 1] === b[endB - 1]) { endA--; endB-- }

  const middleA = a.slice(start, endA)
  const middleB = b.slice(start, endB)
  const ops = lcsOps(middleA, middleB, MAX_CELLS)
    ?? [...middleA.map(() => "removed" as const), ...middleB.map(() => "added" as const)]

  const rows: DiffRow[] = []
  for (let k = 0; k < start; k++) rows.push({ kind: "same", left: a[k], right: b[k], leftNo: k + 1, rightNo: k + 1 })
  let i = start
  let j = start
  let pendingRemoved: DiffRow[] = []
  let pendingAdded: DiffRow[] = []
  const flush = () => {
    const pairs = Math.min(pendingRemoved.length, pendingAdded.length)
    for (let k = 0; k < pairs; k++) {
      rows.push({ kind: "changed", left: pendingRemoved[k].left, leftNo: pendingRemoved[k].leftNo, right: pendingAdded[k].right, rightNo: pendingAdded[k].rightNo })
    }
    rows.push(...pendingRemoved.slice(pairs), ...pendingAdded.slice(pairs))
    pendingRemoved = []
    pendingAdded = []
  }
  for (const op of ops) {
    if (op === "same") {
      flush()
      rows.push({ kind: "same", left: a[i], right: b[j], leftNo: i + 1, rightNo: j + 1 })
      i++; j++
    } else if (op === "removed") {
      pendingRemoved.push({ kind: "removed", left: a[i], leftNo: i + 1 }); i++
    } else {
      pendingAdded.push({ kind: "added", right: b[j], rightNo: j + 1 }); j++
    }
  }
  flush()
  for (let k = endA, l = endB; k < a.length; k++, l++) rows.push({ kind: "same", left: a[k], right: b[l], leftNo: k + 1, rightNo: l + 1 })

  return {
    rows,
    added: rows.filter((row) => row.kind === "added").length,
    removed: rows.filter((row) => row.kind === "removed").length,
    changed: rows.filter((row) => row.kind === "changed").length,
  }
}

/** Mark the words that differ between two versions of one line. */
export function diffWords(before: string, after: string): { left: WordPart[]; right: WordPart[] } {
  const a = before.split(/(\s+)/).filter(Boolean)
  const b = after.split(/(\s+)/).filter(Boolean)
  const ops = lcsOps(a, b, MAX_WORD_CELLS)
  if (!ops) return { left: [{ text: before, changed: true }], right: [{ text: after, changed: true }] }
  const left: WordPart[] = []
  const right: WordPart[] = []
  const push = (parts: WordPart[], text: string, changed: boolean) => {
    const last = parts[parts.length - 1]
    if (last && last.changed === changed) last.text += text
    else parts.push({ text, changed })
  }
  let i = 0
  let j = 0
  for (const op of ops) {
    if (op === "same") { push(left, a[i++], false); push(right, b[j++], false) }
    else if (op === "removed") push(left, a[i++], true)
    else push(right, b[j++], true)
  }
  return { left, right }
}

/** Indexes of rows to show when unchanged lines are folded, keeping `context` lines around each change. */
export function visibleRows(rows: DiffRow[], context = 2): boolean[] {
  const show = rows.map((row) => row.kind !== "same")
  const result = [...show]
  show.forEach((changed, index) => {
    if (!changed) return
    for (let k = Math.max(0, index - context); k <= Math.min(rows.length - 1, index + context); k++) result[k] = true
  })
  return result
}
