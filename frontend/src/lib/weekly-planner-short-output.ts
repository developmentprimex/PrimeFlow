export type ShortPlanOutputItem = { text: string; fill?: string }
export type ShortPlanOutputSection = {
  name: string
  columns: string[]
  rows: { day: string; period: string; cells: ShortPlanOutputItem[][] }[]
}

export type ShortPlanOutput = { week: string; status: string; sections: ShortPlanOutputSection[] }

export function printShortPlan({ week, status, sections }: ShortPlanOutput) {
  const preview = window.open("", "_blank")
  if (!preview) return false

  const doc = preview.document
  doc.title = `Weekly Planner Short · ${week}`
  doc.documentElement.lang = "sq"
  const styles = doc.createElement("style")
  styles.textContent = `
    @page { size: A4 landscape; margin: 12mm; }
    body { margin: 0; color: #111827; font: 10pt Arial, sans-serif; print-color-adjust: exact; -webkit-print-color-adjust: exact; }
    h1 { font-size: 16pt; margin: 0 0 4pt; }
    h2 { font-size: 12pt; margin: 12pt 0 5pt; break-after: avoid; }
    p { margin: 0; }
    section + section { break-before: page; }
    table { width: 100%; table-layout: fixed; border-collapse: collapse; }
    thead { display: table-header-group; }
    tr { break-inside: avoid; }
    th, td { padding: 4pt; border: 1px solid #94a3b8; text-align: left; vertical-align: top; overflow-wrap: anywhere; }
    th { background: #f1f5f9; }
    th:first-child { width: 65pt; }
    th:nth-child(2) { width: 26pt; }
    td p { padding: 2pt 3pt; white-space: pre-wrap; }
    td p + p { margin-top: 2pt; }
  `
  doc.head.append(styles)
  const title = doc.createElement("h1")
  title.textContent = "Weekly Planner Short"
  const meta = doc.createElement("p")
  meta.textContent = [week, status].filter(Boolean).join(" · ")
  doc.body.append(title, meta)

  const columnsPerPage = 5
  for (const section of sections) {
    for (let offset = 0; offset < section.columns.length; offset += columnsPerPage) {
      const block = doc.createElement("section")
      const heading = doc.createElement("h2")
      heading.textContent = section.name
      const table = doc.createElement("table")
      const headers = table.createTHead().insertRow()
      for (const label of ["Dita", "Koha", ...section.columns.slice(offset, offset + columnsPerPage)]) {
        const header = doc.createElement("th")
        header.scope = "col"
        header.textContent = label
        headers.append(header)
      }
      const body = table.createTBody()
      for (const row of section.rows) {
        const line = body.insertRow()
        line.insertCell().textContent = row.day
        line.insertCell().textContent = row.period
        for (const entries of row.cells.slice(offset, offset + columnsPerPage)) {
          const cell = line.insertCell()
          for (const item of entries) {
            const node = doc.createElement("p")
            node.textContent = item.text
            if (item.fill) node.style.backgroundColor = `#${item.fill}`
            cell.append(node)
          }
        }
      }
      block.append(heading, table)
      doc.body.append(block)
    }
  }

  preview.focus()
  preview.print()
  return true
}
