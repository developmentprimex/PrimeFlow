"use client"

import Link from "next/link"
import { Button } from "@/components/ui/button"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { useUnreadClaudeNotes } from "@/lib/use-unread-claude-notes"

export function DailyReportClaudeNotes({ print = false }: { print?: boolean }) {
  const { notes, marking, markRead } = useUnreadClaudeNotes()
  if (!notes.length) return null

  return (
    <section className="overflow-hidden rounded-lg border border-sky-200">
      <h3 className="bg-sky-50 px-3 py-2 text-sm font-semibold text-sky-950">Të palexuara nga Claude</h3>
      <table className="w-full text-xs">
        <thead className="bg-slate-50 text-slate-700">
          <tr>
            <th scope="col" className="px-3 py-2 text-left">Titulli</th>
            {!print && <th scope="col" className="w-24 px-3 py-2 text-center print:hidden">LEXUAR</th>}
          </tr>
        </thead>
        <tbody className="divide-y divide-sky-100">
          {notes.map((note) => (
            <tr key={note.id}>
              <td className="px-3 py-2">
                <Link className="hover:underline" href={`/ga-ka-notes#ga-note-content-${note.id}`}>{note.title}</Link>
                {" "}<ClaudeSourceBadge />
              </td>
              {!print && (
                <td className="border-l border-sky-100 px-3 py-1 text-center print:hidden">
                  <Button variant="outline" size="sm" disabled={marking.includes(note.id)} onClick={() => void markRead(note.id)}>
                    Lexoje
                  </Button>
                </td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  )
}
