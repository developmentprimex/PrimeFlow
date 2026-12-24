import { formatDateDMY, formatDateTimeDMY } from "@/lib/dates"
import { EMAIL_NOTE_COLOR, EMAIL_NOTE_GLYPH } from "@/components/note-email-preview"
import { CLAUDE_SOURCE_LABEL } from "@/lib/task-source"

export type ShortPlanOutputItem = { text: string; fill?: string; text_color?: string; email_note?: boolean; from_claude?: boolean; claude_read?: boolean }

function sourceLabel(item: ShortPlanOutputItem) {
  if (item.claude_read === undefined) return CLAUDE_SOURCE_LABEL
  return `${CLAUDE_SOURCE_LABEL} · ${item.claude_read ? "E lexuar" : "E palexuar"}`
}
export type ShortPlanOutputSection = {
  name: string
  status?: string
  columns: string[]
  rows: { day: string; period: string; kind: "SYS" | "FT" | "PRJK" | "TAK EXT"; cells: ShortPlanOutputItem[][] }[]
}

export type ShortPlanOutput = {
  week: string
  weekEnd: string
  author: string
  status: string
  sections: ShortPlanOutputSection[]
}

const notesLabels = ["KOMENT", "ANKESA / KERKESA / PROPOZIME"]

export function printShortPlan({ week, weekEnd, author, status, sections }: ShortPlanOutput) {
  const preview = window.open("", "_blank")
  if (!preview) return false

  const doc = preview.document
  const range = `${formatDateDMY(week)} - ${formatDateDMY(weekEnd)}`
  doc.title = `Weekly Planner Short - ${range}`
  doc.documentElement.lang = "sq"
  const styles = doc.createElement("style")
  styles.textContent = `
    @page {
      size: letter portrait;
      margin: .35in .4in;
      @bottom-center { content: "Page " counter(page) " / " counter(pages); font: 8pt Arial; }
    }
    body { margin: 0; color: #000; font: 8pt Arial, sans-serif; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
    h1 { font-size: 14pt; text-align: center; margin: 0 0 4pt; }
    h2 { font-size: 11pt; margin: 10pt 0 4pt; break-after: avoid; }
    p { margin: 0; }
    section + section { break-before: page; }
    table { width: 100%; table-layout: fixed; border-collapse: collapse; }
    thead { display: table-header-group; }
    tr { break-inside: avoid; }
    th, td { padding: 3pt; border: 1px solid #000; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
    th:first-child { width: 47pt; }
    th:nth-child(2), th:nth-child(3) { width: 19pt; }
    td p { padding: 1pt 2pt; border-radius: 2pt; white-space: pre-wrap; }
    td p + p { margin-top: 2pt; }
    .claude-source { display:inline-block; border:1px solid #fb923c; border-radius:10px; background:#ffedd5; color:#7c2d12; padding:0 4px; white-space:nowrap; }
    .claude-source.read { border-color:#fdba74; background:#fff7ed; color:#7c2d12; }
    .print-meta { display: flex; justify-content: space-between; gap: 6pt; }
    .print-author { text-align: right; margin-top: 5pt; }
    .notes td { height: 24pt; }
  `
  doc.head.append(styles)
  const title = doc.createElement("h1")
  title.textContent = "WEEKLY PLANNER SHORT"
  const meta = doc.createElement("div")
  meta.className = "print-meta"
  const weekLabel = doc.createElement("span")
  weekLabel.textContent = `Week: ${range} | ${status}`
  const printedAt = doc.createElement("span")
  printedAt.textContent = formatDateTimeDMY(new Date())
  meta.append(weekLabel, printedAt)
  doc.body.append(title, meta)

  const columnsPerPage = 4
  const initials = author.trim().split(/\s+/).slice(0, 2).map((part) => part.charAt(0)).join("").toUpperCase()
  for (const section of sections) {
    for (let offset = 0; offset < section.columns.length; offset += columnsPerPage) {
      const block = doc.createElement("section")
      const heading = doc.createElement("h2")
      heading.textContent = [section.name, section.status].filter(Boolean).join(" · ")
      const table = doc.createElement("table")
      const headers = table.createTHead().insertRow()
      const names = section.columns.slice(offset, offset + columnsPerPage)
      for (const label of ["DAY", "TIME", "LL", ...names.map((name) => name.toUpperCase())]) {
        const header = doc.createElement("th")
        header.scope = "col"
        header.textContent = label
        headers.append(header)
      }
      const body = table.createTBody()
      section.rows.forEach((row, index) => {
        const line = body.insertRow()
        const previous = section.rows[index - 1]
        if (previous?.day !== row.day) {
          const cell = line.insertCell()
          cell.textContent = row.day
          cell.rowSpan = section.rows.filter((entry) => entry.day === row.day).length
        }
        if (previous?.day !== row.day || previous.period !== row.period) {
          const cell = line.insertCell()
          cell.textContent = row.period
          cell.rowSpan = section.rows.filter((entry) => entry.day === row.day && entry.period === row.period).length
        }
        line.insertCell().textContent = row.kind
        for (const entries of row.cells.slice(offset, offset + columnsPerPage)) {
          const cell = line.insertCell()
          for (const item of entries) {
            const node = doc.createElement("p")
            const [title, ...details] = item.text.split("\n")
            node.append(title)
            if (item.from_claude) {
              const badge = doc.createElement("span")
              badge.className = item.claude_read ? "claude-source read" : "claude-source"
              badge.textContent = sourceLabel(item)
              node.append(" ", badge)
            }
            for (const detail of details) {
              node.append("\n")
              if (detail.startsWith("Shtuar nga Claude · ")) {
                const badge = doc.createElement("span")
                badge.className = "claude-source"
                badge.title = "Shtuar nga Claude"
                badge.setAttribute("aria-label", badge.title)
                badge.textContent = "✳"
                node.append(detail.slice("Shtuar nga Claude · ".length), " ", badge)
              } else node.append(detail)
            }
            if (item.email_note) {
              const envelope = doc.createElement("span")
              envelope.style.cssText = `display:block;color:${EMAIL_NOTE_COLOR};font-size:16px;line-height:1`
              envelope.textContent = EMAIL_NOTE_GLYPH
              node.prepend(envelope)
            }
            if (item.fill) node.style.backgroundColor = `#${item.fill}`
            if (item.text_color) node.style.color = `#${item.text_color}`
            cell.append(node)
          }
        }
      })
      if (section.rows.some((row) => row.kind !== "TAK EXT")) {
        for (const label of notesLabels) {
          const line = body.insertRow()
          line.className = "notes"
          const cell = line.insertCell()
          cell.colSpan = 3
          cell.textContent = label
          line.insertCell().colSpan = names.length
        }
      }
      const footer = doc.createElement("p")
      footer.className = "print-author"
      footer.textContent = `PUNOI: ${initials || "____"}`
      block.append(heading, table, footer)
      doc.body.append(block)
    }
  }

  preview.focus()
  preview.print()
  return true
}

function wrapCanvasText(context: CanvasRenderingContext2D, value: string, width: number) {
  return value.split("\n").flatMap((paragraph) => {
    const lines: string[] = []
    let line = ""
    for (const word of paragraph.split(/\s+/)) {
      const next = line ? `${line} ${word}` : word
      if (context.measureText(next).width <= width) {
        line = next
        continue
      }
      if (line) lines.push(line)
      const characters = Array.from(word)
      line = ""
      for (const character of characters) {
        if (line && context.measureText(line + character).width > width) {
          lines.push(line)
          line = ""
        }
        line += character
      }
    }
    return [...lines, line]
  })
}

export function createShortPlanPng({ week, weekEnd, status, sections }: ShortPlanOutput) {
  const canvas = document.createElement("canvas")
  const context = canvas.getContext("2d")
  if (!context) throw new Error("Canvas unavailable")
  const padding = 28
  const lineHeight = 19
  const peoplePerTable = 5
  const personWidth = 224
  const fixedWidths = [142, 56, 76]
  const largestColumnCount = Math.max(1, ...sections.map(({ columns }) => Math.min(columns.length, peoplePerTable)))
  const width = padding * 2 + fixedWidths.reduce((sum, current) => sum + current, 0) + largestColumnCount * personWidth
  const tables = sections.flatMap((section) => {
    const chunks = []
    for (let offset = 0; offset < section.columns.length; offset += peoplePerTable) {
      const names = section.columns.slice(offset, offset + peoplePerTable)
      const widths = [...fixedWidths, ...names.map(() => personWidth)]
      const header: ShortPlanOutputItem[][] = ["DAY", "TIME", "LL", ...names].map((text) => [{ text, fill: "E2E8F0" }])
      const rows = section.rows.map((row): ShortPlanOutputItem[][] => [
        [{ text: row.day }], [{ text: row.period }], [{ text: row.kind }],
        ...row.cells.slice(offset, offset + peoplePerTable),
      ])
      context.font = "15px Arial"
      const measuredRows = [header, ...rows].map((cells) => {
        const entries = cells.map((items, column) => items.map((item) => ({
          ...item, lines: [
            ...(item.email_note ? [EMAIL_NOTE_GLYPH] : []),
            ...(item.from_claude ? [sourceLabel(item)] : []),
            ...wrapCanvasText(context, item.text.replace(/^Shtuar nga Claude · (.+)$/gm, "$1 ✳"), widths[column] - 20),
          ],
        })))
        const height = Math.max(32, ...entries.map((items) => items.reduce((sum, item) => sum + item.lines.length * lineHeight + 6, 8)))
        return { entries, height }
      })
      chunks.push({ name: [section.name, section.status].filter(Boolean).join(" · "), widths, rows: measuredRows })
    }
    return chunks
  })
  const headingHeight = 86
  const height = headingHeight + padding + tables.reduce((sum, table) => sum + 56 + table.rows.reduce((total, row) => total + row.height, 0), 0)
  const scale = Math.min(1.5, 32760 / height, Math.sqrt(40_000_000 / (width * height)))
  canvas.width = Math.ceil(width * scale)
  canvas.height = Math.ceil(height * scale)
  context.scale(scale, scale)
  context.fillStyle = "#fff"
  context.fillRect(0, 0, width, height)
  context.fillStyle = "#111827"
  context.textBaseline = "top"
  context.font = "bold 26px Arial"
  context.fillText("Weekly Planner Short", padding, padding)
  context.font = "16px Arial"
  context.fillText(`${formatDateDMY(week)} - ${formatDateDMY(weekEnd)} · ${status}`, padding, padding + 34)

  let top = headingHeight
  for (const table of tables) {
    context.font = "bold 19px Arial"
    context.fillText(table.name, padding, top + 6)
    top += 34
    context.font = "15px Arial"
    for (const row of table.rows) {
      let left = padding
      row.entries.forEach((items, column) => {
        const cellWidth = table.widths[column]
        context.strokeStyle = "#94a3b8"
        context.strokeRect(left, top, cellWidth, row.height)
        let y = top + 5
        for (const item of items) {
          const itemHeight = item.lines.length * lineHeight + 5
          if (item.fill) {
            context.fillStyle = `#${item.fill}`
            context.fillRect(left + 4, y, cellWidth - 8, itemHeight)
          }
          item.lines.forEach((line, index) => {
            if (item.from_claude && index === (item.email_note ? 1 : 0)) {
              context.save()
              context.font = "bold 12px Arial"
              context.fillStyle = "#ffedd5"
              context.strokeStyle = "#fb923c"
              context.beginPath()
              context.roundRect(left + 8, y + lineHeight * index, context.measureText(line).width + 12, 17, 8)
              context.fill()
              context.stroke()
              context.fillStyle = "#7c2d12"
              context.fillText(line, left + 14, y + 2 + lineHeight * index)
              context.restore()
              return
            }
            context.fillStyle = item.email_note && index === 0 ? EMAIL_NOTE_COLOR : item.text_color ? `#${item.text_color}` : "#111827"
            context.fillText(line, left + 10, y + 3 + lineHeight * index)
          })
          y += itemHeight + 1
        }
        left += cellWidth
      })
      top += row.height
    }
    top += 22
  }
  return new Promise<{ blob: Blob; width: number; height: number }>((resolve, reject) => {
    canvas.toBlob((blob) => {
      if (blob) resolve({ blob, width: canvas.width, height: canvas.height })
      else reject(new Error("PNG unavailable"))
    }, "image/png")
  })
}
