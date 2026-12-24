"use client"

import { useSyncExternalStore } from "react"
import { ClaudePointBadge } from "@/lib/note-markup"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { Button } from "@/components/ui/button"

export const claudeExamples = [
  { id: "note", kind: "Shënim i ri", title: "Përgatit listën e materialeve", source: "Nga Claude" },
  { id: "task", kind: "Detyrë e re", title: "Përgatit ofertën për klientin", source: "Detyrë e re nga Claude" },
  { id: "point", kind: "Pikë e shtuar në detyrë", title: "Kontrollo materialet e projektit", addedPoint: "Kontrollo ofertën." },
]

const previewKey = "primex:claude-demo-read"

function subscribe(callback: () => void) {
  window.addEventListener(previewKey, callback)
  window.addEventListener("storage", callback)
  return () => {
    window.removeEventListener(previewKey, callback)
    window.removeEventListener("storage", callback)
  }
}

export function useClaudePreviewRead() {
  const snapshot = useSyncExternalStore(subscribe, () => localStorage.getItem(previewKey) || "", () => "")
  return new Set(snapshot.split(",").filter(Boolean))
}

function markDemoRead(id: string) {
  const read = new Set((localStorage.getItem(previewKey) || "").split(",").filter(Boolean))
  read.add(id)
  localStorage.setItem(previewKey, Array.from(read).join(","))
  window.dispatchEvent(new Event(previewKey))
}

export function ClaudePreviewReset({ onReset }: { onReset?: () => void }) {
  return <Button type="button" variant="outline" size="sm" onClick={() => {
    localStorage.removeItem(previewKey)
    window.dispatchEvent(new Event(previewKey))
    onReset?.()
  }}>Rifillo provën</Button>
}

export function ClaudePreviewReadControl({ id, label = "Shëno si të lexuar" }: { id: string; label?: string }) {
  const read = useClaudePreviewRead().has(id)
  return read
    ? <span className="text-xs text-slate-600">E lexuar</span>
    : <Button type="button" variant="outline" size="sm" className="h-auto max-w-full whitespace-normal px-2 py-1 text-[11px] leading-tight"
        onClick={() => markDemoRead(id)}>{label}</Button>
}

export function ClaudePreviewTitle({ example, summary = false, showReadControl = true }: {
  example: (typeof claudeExamples)[number]; summary?: boolean; showReadControl?: boolean
}) {
  const read = useClaudePreviewRead().has(example.id)
  const button = showReadControl ? <ClaudePreviewReadControl id={example.id} /> : null
  return (
    <>
      <div className={summary ? undefined : "font-semibold uppercase"}>{example.title}</div>
      {example.source && (
        <div className="mt-1 flex flex-wrap items-center gap-2">
          <ClaudeSourceBadge label={example.source} read={read} />{button}
        </div>
      )}
      {example.addedPoint && (
        <ol start={2} className="mt-1 list-inside list-decimal">
          <li className={`rounded-r-md border-l-4 px-2 py-1.5 ${read ? "border-slate-300 bg-slate-50" : "border-sky-500 bg-sky-100 text-sky-950"}`}>
            {example.addedPoint} <ClaudePointBadge />{" "}{button}
          </li>
        </ol>
      )}
    </>
  )
}

export function DailyReportClaudePreviewTable({ showRead = false, id, readColumn = false }: {
  showRead?: boolean; id?: string; readColumn?: boolean
}) {
  const read = useClaudePreviewRead()
  const examples = showRead ? claudeExamples : claudeExamples.filter((example) => !read.has(example.id))
  return (
    <section id={id} aria-label="Prova e etiketave Claude" className="mt-3 overflow-x-auto rounded-lg border border-sky-200 print:hidden">
      <div className="flex justify-end bg-sky-50 px-3 pt-2"><ClaudePreviewReset /></div>
      <table className="w-full border-collapse text-left text-xs">
        <caption className="bg-sky-50 px-3 py-2 text-left font-semibold text-sky-950">
          {showRead ? "Nga Claude · Pamje prove" : "Të palexuara nga Claude · Pamje prove"}
        </caption>
        <thead className="bg-slate-50 text-slate-700">
          <tr>
            <th scope="col" className="w-1/3 border-t border-sky-200 px-3 py-2">Lloji</th>
            <th scope="col" className="border-t border-sky-200 px-3 py-2">Titulli</th>
            {readColumn && <th scope="col" className="w-24 border-t border-sky-200 px-3 py-2 text-center">LEXUAR</th>}
          </tr>
        </thead>
        <tbody>
          {examples.map(example => (
            <tr key={example.title} className="border-t border-sky-100">
              <td className="px-3 py-2 align-top">{example.kind}</td>
              <td className="px-3 py-2"><ClaudePreviewTitle example={example} summary showReadControl={!readColumn} /></td>
              {readColumn && <td className="border-l border-sky-100 px-3 py-2 text-center"><ClaudePreviewReadControl id={example.id} label="Lexoje" /></td>}
            </tr>
          ))}
          {!examples.length && <tr><td colSpan={readColumn ? 3 : 2} className="px-3 py-2">Të gjitha rastet e provës janë lexuar.</td></tr>}
        </tbody>
      </table>
    </section>
  )
}

export function DailyReportClaudePreviewRows({ columnsAfterTitle }: { columnsAfterTitle: number }) {
  const read = useClaudePreviewRead()
  return (
    <>
      {claudeExamples.map(example => (
        <tr key={example.title} className={`print:hidden ${read.has(example.id) ? "bg-white" : "bg-sky-50"}`}>
          <td className="border border-slate-200" />
          <td className="border border-slate-200 px-1 py-2 text-slate-500">—</td>
          <td colSpan={3} className="border border-slate-200 px-2 py-2 text-slate-600">Provë</td>
          <td className="border border-slate-200 px-2 py-2 align-top"><ClaudePreviewTitle example={example} showReadControl={false} /></td>
          <td colSpan={columnsAfterTitle} className="border border-slate-200" />
          <td className="border border-slate-200 px-2 py-2 text-center"><ClaudePreviewReadControl id={example.id} label="Lexoje" /></td>
        </tr>
      ))}
    </>
  )
}
