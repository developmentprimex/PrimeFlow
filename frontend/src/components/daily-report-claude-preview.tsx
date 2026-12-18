import { ClaudeSourceBadge } from "@/components/claude-source-badge"

const examples = [
  { kind: "Detyrë e re", title: "Përgatit ofertën për klientin", source: "Detyrë e re nga Claude" },
  { kind: "Shënim i kthyer në detyrë", title: "Përgatit listën e materialeve", source: "Shënim nga Claude" },
  { kind: "Pikë e shtuar në detyrë", title: "Kontrollo materialet e projektit", addedPoint: "Kontrollo ofertën." },
]

function PreviewTitle({ example, summary = false }: { example: (typeof examples)[number]; summary?: boolean }) {
  return (
    <>
      <div className={summary ? undefined : "font-semibold uppercase"}>{example.title}</div>
      {example.source && <div className="mt-0.5"><ClaudeSourceBadge label={summary ? undefined : example.source} /></div>}
      {example.addedPoint && (
        <ol start={2} className="mt-1 list-inside list-decimal">
          <li className="rounded-r-md border-l-4 border-sky-500 bg-sky-100 px-2 py-1.5 text-sky-950">
            {example.addedPoint} <ClaudeSourceBadge label="Shtuar nga Claude" />
          </li>
        </ol>
      )}
    </>
  )
}

export function DailyReportClaudePreviewTable() {
  return (
    <section aria-label="Prova e etiketave Claude" className="mt-3 overflow-x-auto rounded-lg border border-sky-200 print:hidden">
      <table className="w-full border-collapse text-left text-xs">
        <caption className="bg-sky-50 px-3 py-2 text-left font-semibold text-sky-950">Nga Claude · Pamje prove</caption>
        <thead className="bg-slate-50 text-slate-700">
          <tr>
            <th scope="col" className="w-1/3 border-t border-sky-200 px-3 py-2">Lloji</th>
            <th scope="col" className="border-t border-sky-200 px-3 py-2">Titulli</th>
          </tr>
        </thead>
        <tbody>
          {examples.map(example => (
            <tr key={example.title} className="border-t border-sky-100">
              <td className="px-3 py-2 align-top">{example.kind}</td>
              <td className="px-3 py-2"><PreviewTitle example={example} summary /></td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}

export function DailyReportClaudePreviewRows({ columnsAfterTitle }: { columnsAfterTitle: number }) {
  return (
    <>
      {examples.map(example => (
        <tr key={example.title} className="bg-sky-50/40 print:hidden">
          <td className="border border-slate-200" />
          <td className="border border-slate-200 px-1 py-2 text-slate-500">—</td>
          <td colSpan={3} className="border border-slate-200 px-2 py-2 text-slate-600">Provë</td>
          <td className="border border-slate-200 px-2 py-2 align-top"><PreviewTitle example={example} /></td>
          <td colSpan={columnsAfterTitle} className="border border-slate-200" />
        </tr>
      ))}
    </>
  )
}
