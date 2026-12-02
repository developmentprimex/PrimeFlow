import Link from "next/link"
import type { MiraTaskUpdate } from "@/lib/types"
import { dailyRlzReasonLabel } from "@/lib/daily-rlz-ui"

export function MiraTaskUpdates({ updates, showDate = false }: {
  updates?: MiraTaskUpdate[]
  showDate?: boolean
}) {
  if (!updates?.length) return null
  return <ul className="mt-1 space-y-1">
    {updates.map(update => <li key={update.id} className="break-words rounded border border-violet-300 px-2 py-1 text-xs">
      <Link href={update.source_url} className="font-semibold underline" title="Hap fragmentin e transkriptit">Mira</Link>
      {showDate && <time dateTime={update.date} className="ml-1 text-muted-foreground">
        {update.date.split("-").reverse().join(".")}
      </time>}
      <p>{update.reason && <strong>{dailyRlzReasonLabel(update.reason)} · </strong>}{update.comment}</p>
      {update.continuation && <p>Vazhdon në PM: {update.continuation === "PO" ? "Po" : "Jo"}</p>}
    </li>)}
  </ul>
}
