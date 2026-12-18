import { useRef, useState } from "react"
import { Pencil } from "lucide-react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"
import { specialLeaveLabels, type SpecialLeaveType } from "@/lib/special-leave"

export type Balance = {
  as_of: string | null
  days: number
  accrued: number
  used: number
  remaining: number
  eligible_from: string | null
  block_days: number
  block_year: number
  compensated_hours: number
  unpaid_hours: number
  special_leave_days: Partial<Record<SpecialLeaveType, number>>
}
type ReportValue = string | number | boolean | null
type StaffReportBalance = Balance & { report_details: Record<string, ReportValue> | null }
const editableHours = {
  overtime_hours: "Orët plus",
  overtime_days: "Orët plus / ditë",
  compensated_hours: "Orë të kompensuara online",
  unpaid_hours: "Orë pa pagesë online",
} as const
type HourField = keyof typeof editableHours
export type Employee = {
  id: string; name: string; username: string | null
  employment_start_date: string | null
  balance: StaffReportBalance | null
  leave_hour_overrides?: Partial<Record<HourField, number>>
}
type Preview = {
  file: File
  as_of: string
  rows: { row: number; name: string; days: number; user_id: string | null }[]
}

const format = (value: number) => Number(value).toFixed(2).replace(".", ",")
const date = (value: string) => value.split("-").reverse().join(".")
const label = (person: Employee) => person.name + (person.username ? " · " + person.username : "")

const reportColumns = [
  { key: "employment_start_date", title: "Data e fillimit të punës", kind: "date" },
  { key: "overtime_hours", title: editableHours.overtime_hours },
  { key: "overtime_days", title: editableHours.overtime_days },
  { key: "added_leave", title: "PV i shtuar" },
  { key: "calculation_days", title: "Ditë për llogaritje" },
  { key: "used_leave_days", title: "Ditë të shfrytëzuara PV" },
  { key: "used_overtime_days", title: "Ditë të shfrytëzuara orë" },
  ...Object.entries(specialLeaveLabels).map(([key, title]) => ({ key, title, kind: undefined })),
]

function formatReportValue(value: ReportValue | undefined, kind?: string) {
  if (value == null) return "—"
  if (typeof value === "boolean") return value ? "Po" : "Jo"
  if (typeof value === "number") return format(value)
  if (kind === "date" && /^\d{4}-\d{2}-\d{2}$/.test(value)) return date(value)
  return value
}

export function PersonalBalance({ balance }: { balance: Balance | null }) {
  return (
    <div className="mb-4 space-y-1 rounded-lg bg-muted p-3 text-sm tabular-nums">
      {balance ? <>
        <p className="font-semibold">Pushim i mbetur · {format(balance.remaining)} ditë</p>
        {balance.as_of && <p>Bilanci më {date(balance.as_of)} · {format(balance.days)} ditë</p>}
        <p>PV i shtuar {balance.as_of ? "pas raportit" : "nga fillimi i punës"} · {format(balance.accrued)} ditë</p>
      </> : "Bilanci shfaqet kur regjistrohet data e fillimit të punës ose importohet kartela."}
    </div>
  )
}

export function StaffBalances({ staff, reload }: { staff: Employee[]; reload: () => Promise<void> }) {
  const { apiFetch, user } = useAuth()
  const canEdit = user?.role === "ADMIN" || user?.role === "MANAGER"
  const input = useRef<HTMLInputElement>(null)
  const [preview, setPreview] = useState<Preview | null>(null)
  const [busy, setBusy] = useState(false)
  const [exporting, setExporting] = useState(false)
  const [editing, setEditing] = useState<Employee | null>(null)
  const [startDate, setStartDate] = useState("")
  const [dateError, setDateError] = useState("")
  const [hourEdit, setHourEdit] = useState<{ id: string; field: HourField; value: string } | null>(null)
  const chosen = preview?.rows.filter(row => row.user_id) ?? []
  const duplicate = new Set(chosen.map(row => row.user_id)).size !== chosen.length
  const unresolved = preview?.rows.some(row => row.user_id === null)

  async function exportExcel() {
    setExporting(true)
    try {
      const response = await apiFetch("/annual-leave-requests/balances/export", { cache: "no-store" })
      if (!response.ok) throw new Error()
      const filename = response.headers.get("Content-Disposition")?.match(/filename\*=UTF-8''([^;]+)/i)?.[1]
      const url = URL.createObjectURL(await response.blob())
      const link = document.createElement("a")
      link.href = url
      link.download = filename ? decodeURIComponent(filename) : "PUSHIMI_VJETOR_I_STAFIT.xlsx"
      link.click()
      window.setTimeout(() => URL.revokeObjectURL(url), 1000)
    } catch {
      toast.error("Eksporti Excel dështoi.")
    } finally {
      setExporting(false)
    }
  }

  async function saveHours() {
    if (!hourEdit || busy) return
    const { id, field, value } = hourEdit
    const normalized = value.trim().replace(",", ".")
    if (normalized && !/^\d{1,7}(\.\d{1,2})?$/.test(normalized)) {
      toast.error("Shkruaj një numër pozitiv ose zero, me deri në dy shifra pas presjes.")
      return
    }
    setBusy(true)
    try {
      const response = await apiFetch(`/annual-leave-requests/balances/${id}/hours`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ field, value: normalized || null }),
      })
      if (!response.ok) throw new Error()
      setHourEdit(null)
      await reload()
      toast.success("Vlera u ruajt.")
    } catch {
      toast.error("Vlera nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  function renderHours(person: Employee, field: HourField, fallback?: ReportValue) {
    const manual = person.leave_hour_overrides?.[field]
    const value = manual ?? fallback
    const accessibleLabel = `${editableHours[field]} për ${person.name}`
    if (hourEdit?.id === person.id && hourEdit.field === field) {
      return (
        <form className="flex items-center justify-end gap-1" onSubmit={event => { event.preventDefault(); void saveHours() }}>
          <Input autoFocus className="w-24 text-right" inputMode="decimal" aria-label={accessibleLabel}
            placeholder="Vlera bazë" value={hourEdit.value} disabled={busy}
            onChange={event => setHourEdit({ ...hourEdit, value: event.target.value })}
            onKeyDown={event => { if (event.key === "Escape") setHourEdit(null) }} />
          <Button size="sm" type="submit" disabled={busy}>Ruaj</Button>
          <Button size="sm" type="button" variant="ghost" disabled={busy} onClick={() => setHourEdit(null)}>Anulo</Button>
        </form>
      )
    }
    if (!canEdit) return value == null ? null : formatReportValue(value)
    return (
      <Button variant="ghost" size="sm" disabled={busy || hourEdit !== null} aria-label={`Redakto ${accessibleLabel}`}
        title={manual !== undefined ? "Vlerë manuale" : undefined}
        onClick={() => setHourEdit({ id: person.id, field, value: value == null ? "" : String(value) })}>
        {formatReportValue(value)}
        <Pencil aria-hidden="true" className="size-3.5 text-muted-foreground" />
      </Button>
    )
  }

  async function saveStartDate() {
    if (!editing || !startDate || busy) return
    setBusy(true)
    setDateError("")
    try {
      const response = await apiFetch(`/annual-leave-requests/balances/${editing.id}/employment-start`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ employment_start_date: startDate }),
      })
      if (!response.ok) throw new Error()
      setEditing(null)
      await reload()
      toast.success("Data e fillimit të punës u ruajt.")
    } catch {
      setDateError("Data e fillimit të punës nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  async function upload(file: File, save = false) {
    setBusy(true)
    try {
      const form = new FormData()
      form.append("file", file)
      if (save) form.append("assignments", JSON.stringify(Object.fromEntries(chosen.map(r => [r.row, r.user_id]))))
      const response = await apiFetch("/annual-leave-requests/balances/import", { method: "POST", body: form })
      const result = await response.json()
      if (!response.ok) throw new Error(typeof result.detail === "string" ? result.detail : "Kontrollo skedarin Excel.")
      if (!save) {
        setPreview({ ...result, file })
        return
      }
      setPreview(null)
      toast.success("Bilance të importuara · " + result.count)
      await reload()
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Importi dështoi.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card>
      <CardHeader className="flex flex-wrap items-center justify-between gap-3">
        {preview && <CardTitle>Kontrolli i importit</CardTitle>}
        <input hidden ref={input} type="file" accept=".xlsx" onChange={event => {
          const file = event.target.files?.[0]
          event.target.value = ""
          if (file) void upload(file)
        }} />
        {!preview && (
          <div className="ml-auto flex flex-wrap gap-2">
            <Button variant="outline" disabled={busy} onClick={() => input.current?.click()}>
              {busy ? "Duke lexuar…" : "Importo Excel"}
            </Button>
            <Button variant="outline" disabled={busy || exporting || hourEdit !== null}
              onClick={() => void exportExcel()}>
              {exporting ? "Duke eksportuar…" : "Eksporto Excel"}
            </Button>
          </div>
        )}
      </CardHeader>
      <CardContent className="space-y-3 text-sm">
        {preview ? <>
          <p>Raporti i datës {date(preview.as_of)} · Verifiko llogaritë. Vetëm bilancet e zgjedhura do të zëvendësohen.</p>
          <div className="overflow-auto">
            <table className="w-full text-left [&_td]:py-2 [&_tr]:border-b">
              <thead><tr><th>Emri në Excel</th><th>Ditë</th><th>Llogaria në sistem</th></tr></thead>
              <tbody>{preview.rows.map(row => (
                <tr key={row.row}>
                  <td>{row.name}</td><td className="pr-4 tabular-nums">{format(row.days)}</td>
                  <td><Select disabled={busy} value={row.user_id ?? ""} onValueChange={value => {
                    setPreview({ ...preview, rows: preview.rows.map(r => r.row === row.row
                      ? { ...r, user_id: value === "skip" ? "" : value } : r) })
                  }}>
                    <SelectTrigger aria-label={row.name} className="w-full">
                      <SelectValue placeholder={row.user_id === "" ? "Kalo këtë rresht" : "Zgjidh llogarinë"} />
                    </SelectTrigger>
                    <SelectContent>
                      <SelectItem value="skip">Kalo këtë rresht</SelectItem>
                      {staff.map(p => <SelectItem key={p.id} value={p.id}>{label(p)}</SelectItem>)}
                    </SelectContent>
                  </Select></td>
                </tr>
              ))}</tbody>
            </table>
          </div>
          {duplicate && <p role="alert">Një llogari është zgjedhur disa herë.</p>}
          {unresolved && <p>Zgjidh një llogari për secilin emër ose kalo rreshtin.</p>}
          <div className="flex gap-2">
            <Button disabled={busy || duplicate || unresolved || !chosen.length} onClick={() => void upload(preview.file, true)}>
              {busy ? "Duke ruajtur…" : "Importo (" + chosen.length + ")"}
            </Button>
            <Button variant="outline" disabled={busy} onClick={() => setPreview(null)}>Anulo</Button>
          </div>
        </> : <>
          <p className="text-muted-foreground">Bilanci merr gjendjen nga raporti i fundit, shton PV-në e fituar dhe zbret PV-në e miratuar pas raportit. Për punonjësit pa raport, llogaritja nis nga data e fillimit të punës.</p>
          <Table
            aria-label="Pushimi vjetor i stafit"
            containerClassName="rounded-md border-2 border-foreground/60"
            className="border-separate border-spacing-0 tabular-nums [&_:is(th,td)]:border-r [&_:is(th,td)]:border-b [&_:is(th,td)]:border-foreground/25 [&_:is(th,td)]:px-3 [&_tr>:last-child]:border-r-0 [&_tbody>tr:last-child>td]:border-b-0"
          >
            <TableHeader className="bg-muted/60 text-xs uppercase tracking-wide [&_th]:font-semibold">
              <TableRow>
                <TableHead scope="col" className="sticky left-0 z-10 w-12 min-w-12 bg-muted text-center">Nr.</TableHead>
                <TableHead scope="col" className="sticky left-12 z-10 bg-muted">Punonjësi</TableHead>
                <TableHead scope="col">Emri i përdoruesit</TableHead>
                <TableHead scope="col" className="text-right">Data e raportit</TableHead>
                {reportColumns.map(({ key, title }) => (
                  <TableHead key={key} scope="col" className="text-right">{title}</TableHead>
                ))}
                <TableHead scope="col" className="text-right">Gjendja totale</TableHead>
                <TableHead scope="col" className="text-right">PV i shtuar automatikisht</TableHead>
                <TableHead scope="col" className="text-right">PV të zbritura</TableHead>
                <TableHead scope="col" className="text-right">{editableHours.compensated_hours}</TableHead>
                <TableHead scope="col" className="text-right">{editableHours.unpaid_hours}</TableHead>
                <TableHead scope="col" className="text-right">Ditë të mbetura</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {staff.map((person, index) => {
                const { id, name, username, balance, employment_start_date } = person
                return (
                <TableRow key={id} className="group">
                  <TableCell className="sticky left-0 z-10 w-12 min-w-12 bg-background text-center text-muted-foreground group-hover:bg-muted">{index + 1}</TableCell>
                  <TableCell className="sticky left-12 z-10 bg-background font-medium group-hover:bg-muted">{name}</TableCell>
                  <TableCell className="text-muted-foreground">{username ?? "—"}</TableCell>
                  <TableCell className={balance ? "text-right" : "text-muted-foreground"}>
                    {balance?.as_of ? date(balance.as_of) : "Pa raport"}
                  </TableCell>
                  {reportColumns.map(({ key, kind }) => (
                    <TableCell key={key} className="text-right">
                      {key === "employment_start_date" ? (
                        canEdit ? (
                          <Button variant="ghost" size="sm" aria-label={`Data e fillimit të punës për ${name}`} onClick={() => {
                            setDateError("")
                            setStartDate(employment_start_date ?? "")
                            setEditing(person)
                          }}>
                            {employment_start_date ? date(employment_start_date) : "Vendos datën"}
                            <Pencil aria-hidden="true" className="size-3.5 text-muted-foreground" />
                          </Button>
                        ) : formatReportValue(employment_start_date, kind)
                      ) : key === "overtime_hours" || key === "overtime_days" ? (
                        renderHours(person, key, balance?.report_details?.[key])
                      ) : balance && formatReportValue(
                        balance.special_leave_days?.[key as SpecialLeaveType] ?? balance.report_details?.[key], kind,
                      )}
                    </TableCell>
                  ))}
                  <TableCell className="text-right">{balance?.as_of && format(balance.days)}</TableCell>
                  <TableCell className="text-right">{balance && format(balance.accrued)}</TableCell>
                  <TableCell className="text-right">{balance && format(balance.used)}</TableCell>
                  <TableCell className="text-right">{renderHours(person, "compensated_hours", balance?.compensated_hours)}</TableCell>
                  <TableCell className="text-right">{renderHours(person, "unpaid_hours", balance?.unpaid_hours)}</TableCell>
                  <TableCell className="text-right font-semibold">{balance && format(balance.remaining)}</TableCell>
                </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </>}
      </CardContent>
      <Dialog open={editing !== null} onOpenChange={open => { if (!open && !busy) setEditing(null) }}>
        <DialogContent>
          <DialogHeader>
            <DialogTitle>Data e fillimit të punës</DialogTitle>
            <DialogDescription>{editing?.name}</DialogDescription>
          </DialogHeader>
          <form className="space-y-4" onSubmit={event => { event.preventDefault(); void saveStartDate() }}>
            <Label htmlFor="pv-employment-start">Data</Label>
            <Input id="pv-employment-start" type="date" required value={startDate} disabled={busy}
              onChange={event => setStartDate(event.target.value)} />
            {dateError && <p role="alert" className="text-sm text-destructive">{dateError}</p>}
            <DialogFooter><Button type="submit" disabled={busy}>Ruaj</Button></DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
    </Card>
  )
}
