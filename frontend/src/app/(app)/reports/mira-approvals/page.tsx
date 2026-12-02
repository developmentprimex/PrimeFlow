"use client"

import Link from "next/link"
import { MiraReportInbox } from "@/components/mira/report-proposals"
import { useAuth } from "@/lib/auth"
import { useReportDate } from "@/lib/report-link-date"

function today() {
  return new Intl.DateTimeFormat("en-CA", { timeZone: "Europe/Tirane", year: "numeric", month: "2-digit", day: "2-digit" }).format(new Date())
}

export default function MiraApprovalsPage() {
  const { user, loading } = useAuth()
  const [day, setDay] = useReportDate(today)
  return <div className="space-y-4">
    <Link className="text-sm underline" href="/reports">Raportet</Link>
    <h1 className="text-2xl font-semibold">Për aprovim nga Mira</h1>
    {loading ? <p>Duke ngarkuar…</p> : user && ["ADMIN", "MANAGER"].includes(user.role) ? <>
      <label className="flex items-center gap-2 text-sm">
        Data e raportit
        <input type="date" value={day} onChange={event => { if (event.target.value) setDay(event.target.value) }}
          className="rounded-md border bg-background p-2" />
      </label>
      <MiraReportInbox key={day} day={day} />
    </> : <p>Kjo pamje është për administratorët dhe menaxherët e raporteve.</p>}
  </div>
}
