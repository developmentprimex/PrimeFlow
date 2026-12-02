"use client"

import { useState } from "react"
import { Trash2 } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"
import { getPlainMarkedText } from "@/lib/note-markup"

export type ReorganizationReason = {
  day: string
  person: string
  title: string
  reason: string
  comment: string
}

function reasonTaskTitle(title: string) {
  const heading = getPlainMarkedText(title).split(/\r\n?|\n/).map((line) => line.trim()).find(Boolean)
  return heading?.replace(/\s+/g, " ") || "-"
}

function reasonSummary({ person, reason, title }: ReorganizationReason) {
  const initials = (person.match(/\p{L}+/gu) ?? []).map((part) => Array.from(part)[0]).join("").toUpperCase()
  return `${initials || "-"}: ${reason.toUpperCase()}- ${reasonTaskTitle(title)}`
}

export function useReorganizationReasons(reasons?: ReorganizationReason[] | null, reportPath?: string) {
  const { apiFetch } = useAuth()
  const [removedByReport, setRemovedByReport] = useState<Record<string, string[]>>({})
  const [pending, setPending] = useState(false)
  const removed = reportPath ? removedByReport[reportPath] : undefined

  async function remove(item: ReorganizationReason) {
    if (!reportPath || pending) return
    setPending(true)
    try {
      const response = await apiFetch(`${reportPath}/reorganization-reasons/remove`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ person: item.person, title: item.title, reason: item.reason }),
      })
      if (!response.ok) throw new Error("Reason removal failed")
      const result: { removed: ReorganizationReason[] } = await response.json()
      setRemovedByReport((previous) => ({
        ...previous,
        [reportPath]: [...(previous[reportPath] ?? []), reasonSummary(item), ...result.removed.map(reasonSummary)],
      }))
    } catch {
      toast.error("Pika nuk u hoq. Provo përsëri.")
    } finally {
      setPending(false)
    }
  }

  return {
    visibleReasons: removed ? reasons?.filter((item) => !removed.includes(reasonSummary(item))) ?? reasons : reasons,
    remove: reportPath ? remove : undefined,
    pending,
  }
}

export function ReorganizationReasonSummary({ reasons, onRemove, pending }: {
  reasons?: ReorganizationReason[] | null
  onRemove?: (item: ReorganizationReason) => Promise<void>
  pending?: boolean
}) {
  const lines = new Map(reasons?.map((item) => [reasonSummary(item), item]))
  if (!lines.size) return null
  return (
    <div role="list" className="space-y-1 break-words px-3 py-2 text-sm">
      {Array.from(lines, ([line, item], index) => (
        <div key={line} role="listitem" className={onRemove
          ? "grid grid-cols-[3ch_minmax(0,1fr)_auto] items-start gap-2"
          : "grid grid-cols-[3ch_minmax(0,1fr)] gap-2"}>
          <span className="text-right font-semibold tabular-nums text-muted-foreground">{index + 1})</span>
          <span>{line}</span>
          {onRemove && (
            <Button type="button" variant="ghost" size="icon-sm"
              className="h-6 w-6 text-muted-foreground hover:text-destructive focus-visible:ring-2 focus-visible:ring-ring"
              title="Hiqe pikën" aria-label={`Hiqe pikën ${index + 1}: ${line}`} disabled={pending}
              onClick={() => void onRemove(item)}>
              <Trash2 aria-hidden="true" className="size-3.5" />
            </Button>
          )}
        </div>
      ))}
    </div>
  )
}

export function isClosingReorganizationQuestion(section: { section_key?: string; title: string }) {
  return [section.section_key, section.title].some((value) =>
    ["AKARIORGANIZIM", "RIORGANIZIMNESER", "AKANEVOJEPERRIORGANIZIM"].includes(
      (value || "").normalize("NFD").toUpperCase().replace(/[^A-Z0-9]+/g, "").replace(/^(?:MANUAL)?\d*/, ""),
    ),
  )
}

export function ReportReorganizationReasons({ reasons }: { reasons?: ReorganizationReason[] | null }) {
  return (
    <details className="group/reasons mt-4 overflow-hidden rounded-md border">
      <summary className="flex cursor-pointer list-none items-center justify-between gap-3 bg-muted/50 px-3 py-2 text-xs font-semibold focus-visible:outline-2 focus-visible:-outline-offset-2 focus-visible:outline-ring [&::-webkit-details-marker]:hidden">
        ARSYET E DETYRAVE
        <span aria-hidden="true" className="text-base leading-none group-open/reasons:hidden">+</span>
        <span aria-hidden="true" className="hidden text-base leading-none group-open/reasons:inline">−</span>
      </summary>
      <Table aria-label="Arsyet e detyrave">
        <TableHeader>
          <TableRow>
            <TableHead>Data</TableHead>
            <TableHead>Personi</TableHead>
            <TableHead>Detyra</TableHead>
            <TableHead>Arsyeja</TableHead>
            <TableHead>Komenti</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {reasons?.map((item, index) => (
            <TableRow key={index}>
              <TableCell className="whitespace-nowrap">{item.day}</TableCell>
              <TableCell className="whitespace-normal">{item.person}</TableCell>
              <TableCell className="whitespace-normal break-words">{reasonTaskTitle(item.title)}</TableCell>
              <TableCell className="whitespace-normal">{item.reason}</TableCell>
              <TableCell className="whitespace-pre-wrap break-words">{getPlainMarkedText(item.comment) || "—"}</TableCell>
            </TableRow>
          ))}
          {!reasons?.length && (
            <TableRow>
              <TableCell colSpan={5} className="whitespace-normal text-muted-foreground">
                {reasons
                  ? "Nuk ka arsye të ruajtura për periudhën e këtij raporti."
                  : "Ky raport është ruajtur pa të dhënat e arsyeve."}
              </TableCell>
            </TableRow>
          )}
        </TableBody>
      </Table>
    </details>
  )
}
