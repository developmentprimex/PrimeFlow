"use client"

import { Fragment, useMemo, useState } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { diffLines, diffWords, visibleRows, type DiffRow } from "@/lib/text-diff"

const sideStyles = {
  removed: "bg-rose-50 text-rose-950 dark:bg-rose-950/40 dark:text-rose-100",
  added: "bg-emerald-50 text-emerald-950 dark:bg-emerald-950/40 dark:text-emerald-100",
} as const

function Cell({ text, number, tone, marks }: {
  text?: string
  number?: number
  tone?: keyof typeof sideStyles
  marks?: { text: string; changed: boolean }[]
}) {
  const empty = number === undefined
  return (
    <>
      <td className={cn("w-10 select-none border-r px-2 py-0.5 text-right align-top text-xs text-muted-foreground tabular-nums",
        tone && !empty && sideStyles[tone])}>{number}</td>
      <td className={cn("px-2 py-0.5 align-top whitespace-pre-wrap wrap-anywhere", empty ? "bg-muted/40" : tone && sideStyles[tone])}>
        {marks ? marks.map((part, index) => (
          <span key={index} className={cn(part.changed && (tone === "removed"
            ? "rounded-sm bg-rose-200 line-through decoration-rose-500/60 dark:bg-rose-800/70"
            : "rounded-sm bg-emerald-200 dark:bg-emerald-800/70"))}>{part.text}</span>
        )) : text}
      </td>
    </>
  )
}

function Row({ row }: { row: DiffRow }) {
  if (row.kind === "changed") {
    const words = diffWords(row.left ?? "", row.right ?? "")
    return (
      <tr>
        <Cell number={row.leftNo} tone="removed" marks={words.left} />
        <Cell number={row.rightNo} tone="added" marks={words.right} />
      </tr>
    )
  }
  return (
    <tr>
      <Cell text={row.left} number={row.leftNo} tone={row.kind === "removed" ? "removed" : undefined} />
      <Cell text={row.right} number={row.rightNo} tone={row.kind === "added" ? "added" : undefined} />
    </tr>
  )
}

/** Side-by-side comparison of two versions of a knowledge text, with changed words marked. */
export function KnowledgeDiff({ before, after, beforeLabel, afterLabel }: {
  before: string
  after: string
  beforeLabel: string
  afterLabel: string
}) {
  const summary = useMemo(() => diffLines(before, after), [before, after])
  const [folded, setFolded] = useState(true)
  const shown = useMemo(() => (folded ? visibleRows(summary.rows) : summary.rows.map(() => true)), [folded, summary.rows])
  const differences = summary.added + summary.removed + summary.changed

  return (
    <section className="space-y-2" aria-label="Krahasimi i ndryshimeve">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <p>
          {differences ? (
            <>
              <span className="font-medium text-emerald-700 dark:text-emerald-400">+{summary.added} të shtuar</span>
              {" · "}<span className="font-medium text-rose-700 dark:text-rose-400">−{summary.removed} të hequr</span>
              {" · "}<span className="font-medium">{summary.changed} të ndryshuar</span>
              <span className="text-muted-foreground"> (rreshta)</span>
            </>
          ) : <span className="text-muted-foreground">Teksti nuk ka ndryshime.</span>}
        </p>
        {differences > 0 && summary.rows.length > 12 && (
          <Button type="button" size="sm" variant="outline" aria-pressed={!folded} onClick={() => setFolded((value) => !value)}>
            {folded ? "Shfaq gjithë tekstin" : "Vetëm ndryshimet"}
          </Button>
        )}
      </div>
      <div className="max-h-[55dvh] overflow-auto rounded-md border text-sm" tabIndex={0}>
        <table className="w-full table-fixed border-collapse font-mono text-[13px] leading-relaxed">
          <colgroup><col className="w-10" /><col /><col className="w-10" /><col /></colgroup>
          <thead className="sticky top-0 z-10 bg-muted text-left font-sans text-xs text-muted-foreground">
            <tr>
              <th scope="col" colSpan={2} className="border-r px-2 py-1.5 font-medium">{beforeLabel}</th>
              <th scope="col" colSpan={2} className="px-2 py-1.5 font-medium">{afterLabel}</th>
            </tr>
          </thead>
          <tbody>
            {summary.rows.map((row, index) => {
              if (shown[index]) return <Row key={index} row={row} />
              if (index > 0 && !shown[index - 1]) return null
              let hidden = 0
              while (index + hidden < summary.rows.length && !shown[index + hidden]) hidden++
              return (
                <Fragment key={index}>
                  <tr>
                    <td colSpan={4} className="bg-muted/50 px-2 py-1 text-center font-sans text-xs text-muted-foreground">
                      {hidden} rreshta pa ndryshim
                    </td>
                  </tr>
                </Fragment>
              )
            })}
          </tbody>
        </table>
      </div>
    </section>
  )
}
