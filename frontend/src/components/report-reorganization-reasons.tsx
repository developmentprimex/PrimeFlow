import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { getPlainMarkedText } from "@/lib/note-markup"

export type ReorganizationReason = {
  day: string
  person: string
  title: string
  reason: string
  comment: string
}

export function ReorganizationReasonSummary({ reasons }: { reasons?: ReorganizationReason[] | null }) {
  const lines = new Set(reasons?.map(({ person, reason, title }) => {
    const initials = (person.match(/\p{L}+/gu) ?? []).map((part) => Array.from(part)[0]).join("").toUpperCase()
    return `${initials || "-"}: ${reason.toUpperCase()}- ${getPlainMarkedText(title).trim().replace(/\s+/g, " ")}`
  }))
  if (!lines.size) return null
  return (
    <span className="block whitespace-pre-line break-words px-3 py-2 text-sm">
      {Array.from(lines).join("\n")}
    </span>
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
              <TableCell className="whitespace-normal break-words">{getPlainMarkedText(item.title)}</TableCell>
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
