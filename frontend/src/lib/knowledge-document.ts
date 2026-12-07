// A published Knowledge document is shown with its text first and its details below.
// Proposals often put detail lines under the title (**Burimi:** …, **Data:** …); those move to the details.
// The Knowledge service lays out the Files copy the same way (split_details in proposals.py).

const DETAIL_LINE = /^(?:[-*]\s+)?\*\*[^*\n]{1,40}:\*\*\s*\S.*$/

export function splitDocumentDetails(content: string): { text: string; details: string[] } {
  const lines = content.split("\n")
  let start = 0
  while (start < lines.length && !lines[start].trim()) start++
  if (start < lines.length && lines[start].startsWith("# ")) start++
  let index = start
  while (index < lines.length && !lines[index].trim()) index++
  const details: string[] = []
  while (index < lines.length && DETAIL_LINE.test(lines[index].trim())) {
    details.push(lines[index].trim().replace(/^[-*]\s+/, ""))
    index++
  }
  if (details.length === 0) return { text: content, details }
  const text = [...lines.slice(0, start), "", ...lines.slice(index)].join("\n").replace(/\n{3,}/g, "\n\n")
  return { text: text.replace(/^\n+|\n+$/g, "") + "\n", details }
}

/** "**Burimi:** Raport BZ" -> { label: "Burimi", value: "Raport BZ" } */
export function detailParts(line: string): { label: string; value: string } {
  const match = /^\*\*([^*]+):\*\*\s*(.*)$/.exec(line)
  return match ? { label: match[1].trim(), value: match[2].trim() } : { label: "", value: line }
}
