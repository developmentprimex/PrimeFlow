"use client"

import { useEffect, useState } from "react"
import { ChevronDown, Download, Mail, RefreshCw } from "lucide-react"
import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { cn } from "@/lib/utils"

const API = "/ga-assistant/reports"
const PAGE_SIZE = 20
const reportKinds = ["1H", "M1", "M2", "M3"] as const
const statusLabels: Record<string, string> = {
  SENT: "Dërguar",
  ALREADY_SENT: "Dërguar",
  FAILED: "Dërgimi dështoi",
  PENDING: "Në pritje",
  RUNNING: "Duke u përgatitur",
}

type Report = {
  id: string
  kind: (typeof reportKinds)[number]
  date: string
  slot: string
  subject: string
  status: string
  finished_at: string | null
}

type ReportDetails = Report & {
  recipient_emails: string[]
  summary: string | null
  full_text: string | null
  attachment_name: string | null
}

const deliveryTime = new Intl.DateTimeFormat("en-GB", {
  timeZone: "Europe/Tirane", dateStyle: "short", timeStyle: "short",
})

function formatDate(day: string) {
  return day.split("-").reverse().join(".")
}

function Status({ report }: { report: Report }) {
  const sent = report.status === "SENT" || report.status === "ALREADY_SENT"
  return <span className={cn(
    "inline-flex shrink-0 rounded-full bg-muted px-2.5 py-1 text-xs font-medium text-muted-foreground",
    sent && "bg-emerald-50 text-emerald-800 dark:bg-emerald-950 dark:text-emerald-200",
    report.status === "FAILED" && "bg-destructive/10 text-destructive",
  )}>{statusLabels[report.status] ?? report.status}</span>
}

export function GaReportsTab({ initialDate = "", initialReportId = null }: {
  initialDate?: string
  initialReportId?: string | null
}) {
  const { apiFetch } = useAuth()
  const [kind, setKind] = useState("")
  const [date, setDate] = useState(initialDate)
  const [page, setPage] = useState(0)
  const [refresh, setRefresh] = useState(0)
  const [reports, setReports] = useState<Report[]>([])
  const [hasMore, setHasMore] = useState(false)
  const [selectedId, setSelectedId] = useState<string | null>(initialReportId)
  const [details, setDetails] = useState<ReportDetails | null>(null)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState("")
  const [detailError, setDetailError] = useState("")
  const [downloading, setDownloading] = useState(false)

  useEffect(() => {
    const controller = new AbortController()
    async function load() {
      setLoading(true)
      setError("")
      const params = new URLSearchParams({ offset: String(page * PAGE_SIZE), limit: String(PAGE_SIZE) })
      if (kind) params.set("kind", kind)
      if (date) params.set("day", date)
      try {
        const response = await apiFetch(`${API}?${params}`, { signal: controller.signal, cache: "no-store" })
        if (!response.ok) throw new Error("Raportet nuk u ngarkuan.")
        const data: { reports: Report[]; has_more: boolean } = await response.json()
        if (controller.signal.aborted) return
        setReports(data.reports)
        setHasMore(data.has_more)
        setSelectedId(current => data.reports.some(report => report.id === current) ? current : data.reports[0]?.id ?? null)
      } catch (cause) {
        if (controller.signal.aborted) return
        setReports([])
        setSelectedId(null)
        setHasMore(false)
        setError(cause instanceof Error ? cause.message : "Raportet nuk u ngarkuan.")
      } finally {
        if (!controller.signal.aborted) setLoading(false)
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, date, kind, page, refresh])

  useEffect(() => {
    if (!selectedId) return
    const controller = new AbortController()
    async function load() {
      setDetails(null)
      setDetailError("")
      try {
        const response = await apiFetch(`${API}/${selectedId}`, { signal: controller.signal, cache: "no-store" })
        if (!response.ok) throw new Error("Raporti nuk u ngarkua.")
        const data: ReportDetails = await response.json()
        if (!controller.signal.aborted) setDetails(data)
      } catch {
        if (!controller.signal.aborted) setDetailError("Raporti nuk u ngarkua.")
      }
    }
    void load()
    return () => controller.abort()
  }, [apiFetch, refresh, selectedId])

  async function downloadAttachment(report: ReportDetails) {
    setDownloading(true)
    setDetailError("")
    try {
      const response = await apiFetch(`${API}/${report.id}/attachment`, { cache: "no-store" })
      if (!response.ok) throw new Error("Shkarkimi dështoi.")
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = report.attachment_name ?? "Raporti-GA.html"
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      setDetailError("Raporti i plotë nuk u shkarkua.")
    } finally {
      setDownloading(false)
    }
  }

  const active = details?.id === selectedId ? details : null

  return (
    <section aria-labelledby="ga-reports-title" className="mt-5 w-full max-w-6xl space-y-5 pb-8">
      <header className="flex flex-wrap items-center justify-between gap-3">
        <h2 id="ga-reports-title" className="text-xl font-semibold tracking-tight">Raportet e Ganës</h2>
        <Button type="button" variant="outline" onClick={() => setRefresh(value => value + 1)} disabled={loading}>
          <RefreshCw className={cn("size-4", loading && "animate-spin")} aria-hidden="true" /> Rifresko
        </Button>
      </header>

      <div className="flex flex-wrap items-end gap-3">
        <label className="grid gap-1 text-sm font-medium">
          Lloji i raportit
          <select value={kind} onChange={event => { setKind(event.target.value); setPage(0) }}
            className="h-9 min-w-32 rounded-md border bg-background px-2 font-normal">
            <option value="">Të gjitha</option>
            {reportKinds.map(value => <option value={value} key={value}>{value}</option>)}
          </select>
        </label>
        <label className="grid gap-1 text-sm font-medium">
          Data
          <input type="date" value={date} onChange={event => { setDate(event.target.value); setPage(0) }}
            className="h-9 rounded-md border bg-background px-2 font-normal" />
        </label>
        {date && <Button type="button" variant="ghost" onClick={() => { setDate(""); setPage(0) }}>Pastro datën</Button>}
      </div>

      {error ? <p role="alert" className="rounded-lg border p-4 text-sm text-destructive">{error}</p>
        : loading ? <p role="status" className="text-sm text-muted-foreground">Po ngarkohen raportet…</p>
        : !reports.length ? <p className="rounded-lg border p-4 text-sm text-muted-foreground">
          {date || kind ? "Nuk u gjet asnjë raport për filtrat e zgjedhur." : "Ende nuk ka dërgesa nga Asistenti GA."}
        </p>
        : <div className="grid items-start gap-4 lg:grid-cols-[minmax(230px,300px)_minmax(0,1fr)]">
          <section aria-label="Lista e raporteve" className="overflow-hidden rounded-lg border">
            <ul className="max-h-[38vh] divide-y overflow-y-auto lg:max-h-[65vh]">
              {reports.map(report => (
                <li key={report.id}>
                  <button type="button" aria-current={selectedId === report.id}
                    onClick={() => { setSelectedId(report.id); setDetailError("") }}
                    className={cn("flex w-full items-center justify-between gap-3 border-l-2 border-transparent px-3 py-3 text-left hover:bg-muted/60",
                      selectedId === report.id && "border-l-primary bg-muted")}>
                    <span>
                      <span className="block text-sm font-semibold">{report.kind === "1H" ? `1H · ${report.slot}` : report.kind}</span>
                      <span className="text-xs text-muted-foreground">{formatDate(report.date)}</span>
                    </span>
                    <Status report={report} />
                  </button>
                </li>
              ))}
            </ul>
            {(page > 0 || hasMore) && <div className="flex justify-between gap-2 border-t p-2">
              <Button type="button" variant="ghost" size="sm" disabled={page === 0}
                onClick={() => setPage(value => value - 1)}>Mbrapa</Button>
              <Button type="button" variant="ghost" size="sm" disabled={!hasMore}
                onClick={() => setPage(value => value + 1)}>Më shumë</Button>
            </div>}
          </section>
          <section aria-label="Detajet e raportit" className="min-w-0 rounded-lg border">
            {active ? <>
              <header className="flex flex-wrap items-start justify-between gap-3 border-b px-4 py-4 sm:px-5">
                <div className="min-w-0 space-y-1">
                  <h2 className="break-words font-semibold">{active.subject}</h2>
                  {active.recipient_emails.length > 0 && <p className="break-words text-xs text-muted-foreground">
                    Për {active.recipient_emails.join(", ")}
                  </p>}
                  {active.finished_at && <p className="text-xs text-muted-foreground">{deliveryTime.format(new Date(active.finished_at))}</p>}
                </div>
                <Status report={active} />
              </header>
              <div className="space-y-4 px-4 py-4 sm:px-5">
                {active.summary ? <div className="space-y-2">
                  <h3 className="flex items-center gap-2 text-sm font-semibold"><Mail className="size-4" aria-hidden="true" /> Emaili</h3>
                  <p className="whitespace-pre-wrap break-words text-sm leading-6">{active.summary}</p>
                </div> : <p className="text-sm text-muted-foreground">Përmbajtja e kësaj dërgese nuk është ruajtur.</p>}
                {active.full_text && <details key={active.id} className="group rounded-md border">
                  <summary className="flex cursor-pointer list-none items-center justify-between gap-2 px-3 py-2 text-sm font-medium">
                    Raporti i plotë
                    <ChevronDown className="size-4 transition-transform group-open:rotate-180" aria-hidden="true" />
                  </summary>
                  <div className="space-y-3 border-t px-3 py-3">
                    {active.attachment_name && <Button type="button" variant="outline" size="sm" disabled={downloading}
                      onClick={() => void downloadAttachment(active)}>
                      <Download className="size-4" aria-hidden="true" /> Shkarko bashkëngjitjen
                    </Button>}
                    <p className="whitespace-pre-wrap break-words text-sm leading-6">{active.full_text}</p>
                  </div>
                </details>}
                {detailError && <p role="alert" className="text-sm text-destructive">{detailError}</p>}
              </div>
            </> : detailError ? <p role="alert" className="p-4 text-sm text-destructive">{detailError}</p>
              : <p role="status" className="p-4 text-sm text-muted-foreground">Po hapet raporti…</p>}
          </section>
        </div>}
    </section>
  )
}
