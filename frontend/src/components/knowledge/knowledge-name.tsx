import type { ReactNode } from "react"

import { cn } from "@/lib/utils"
import { docType, knowledgeTitle } from "@/lib/knowledge-doc-types"

const typeStyles: Record<string, string> = {
  DEF: "border-sky-300 bg-sky-50 text-sky-900 dark:border-sky-800 dark:bg-sky-950/50 dark:text-sky-200",
  RR: "border-rose-300 bg-rose-50 text-rose-900 dark:border-rose-800 dark:bg-rose-950/50 dark:text-rose-200",
  CHK: "border-amber-300 bg-amber-50 text-amber-950 dark:border-amber-800 dark:bg-amber-950/50 dark:text-amber-200",
  TRJ: "border-violet-300 bg-violet-50 text-violet-900 dark:border-violet-800 dark:bg-violet-950/50 dark:text-violet-200",
  PRM: "border-slate-300 bg-slate-50 text-slate-900 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-200",
  TPL: "border-teal-300 bg-teal-50 text-teal-900 dark:border-teal-800 dark:bg-teal-950/50 dark:text-teal-200",
  BRM: "border-stone-300 bg-stone-50 text-stone-900 dark:border-stone-700 dark:bg-stone-900 dark:text-stone-200",
}

/** The type code as a coloured tag; the full name shows on hover and to screen readers. */
export function DocTypeBadge({ code, className }: { code?: string | null; className?: string }) {
  const type = docType(code)
  if (!type) return null
  return (
    <abbr title={type.name} className={cn("inline-flex shrink-0 items-center rounded border px-1.5 py-px font-mono text-[11px] font-semibold no-underline",
      typeStyles[type.code], className)}>
      {type.code}<span className="sr-only"> ({type.name})</span>
    </abbr>
  )
}

/** A knowledge document or proposal name: "RR: TITLE" in capitals, with the Knowledge ID beneath. */
export function KnowledgeName({ title, code, knowledgeId, pendingId, detail, className }: {
  title: string
  code?: string | null
  knowledgeId?: string | null
  pendingId?: boolean
  detail?: ReactNode
  className?: string
}) {
  const type = docType(code)
  const name = knowledgeTitle(title, code)
  const text = type ? name.slice(type.code.length + 2) : name
  return (
    <span className={cn("flex min-w-0 flex-col gap-0.5", className)}>
      <span className="flex min-w-0 items-start gap-1.5">
        <DocTypeBadge code={code} className="mt-0.5" />
        <span className="min-w-0 font-medium wrap-anywhere">{text}</span>
      </span>
      {knowledgeId || (pendingId && type) || detail ? (
        <span className="text-xs text-muted-foreground">
          {knowledgeId ? <span className="font-mono">{knowledgeId}</span>
            : pendingId && type ? <span>ID jepet pas miratimit</span> : null}
          {detail ? <>{knowledgeId || (pendingId && type) ? " · " : null}{detail}</> : null}
        </span>
      ) : null}
    </span>
  )
}
