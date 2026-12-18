"use client"

import { useCallback, useEffect, useState, type FormEvent } from "react"
import { toast } from "sonner"
import { specialLeaveLabels, type SpecialLeaveType } from "@/lib/special-leave"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"
import { PersonalBalance, type Balance } from "./balances"

type RequestStatus = "pending" | "approved" | "rejected"
type Decision = Exclude<RequestStatus, "pending">
type Settlement = {
  day: string
  actual_start: string | null
  actual_end: string | null
  overtime_minutes: number
}

type LeaveRequest = {
  id: string
  number: number
  requester_user_id: string
  requester_name: string
  reviewer_name: string
  department_name: string
  leave_type: SpecialLeaveType | null
  start_date: string
  end_date: string
  start_time: string | null
  end_time: string | null
  return_date: string | null
  note: string | null
  status: RequestStatus
  decision_note: string | null
  decided_at: string | null
  created_at: string
  settlements: Settlement[]
}

type Inbox = {
  balance: Balance | null
  reviewer_name: string | null
  submission_block: string | null
  earliest_start_date: string
  can_review: boolean
  requests: LeaveRequest[]
}

const statusLabels: Record<RequestStatus, string> = {
  pending: "Në pritje",
  approved: "Miratuar",
  rejected: "Refuzuar",
}

const statusStyles: Record<RequestStatus, string> = {
  pending: "border-amber-500 text-amber-800 dark:text-amber-300",
  approved: "border-emerald-500 text-emerald-800 dark:text-emerald-300",
  rejected: "border-rose-500 text-rose-800 dark:text-rose-300",
}

const dateTimeFormat = new Intl.DateTimeFormat("sq-AL", { dateStyle: "short", timeStyle: "short" })

function formatDate(date: string) {
  return date.split("-").reverse().join(".")
}

function formatPeriod(request: LeaveRequest) {
  const start = formatDate(request.start_date)
  if (request.start_time && request.end_time) {
    return `${start} · ${request.start_time.slice(0, 5)}–${request.end_time.slice(0, 5)}`
  }
  if (request.start_date === request.end_date) return `${start} · Gjithë ditën`
  return `${start} – ${formatDate(request.end_date)}`
}

async function readError(response: Response, fallback: string) {
  const body = await response.json().catch(() => null)
  if (typeof body?.detail === "string") return body.detail
  if (Array.isArray(body?.detail) && typeof body.detail[0]?.msg === "string") {
    return body.detail[0].msg.replace(/^Value error, /, "")
  }
  return fallback
}

function LeaveSettlement({ request, canEdit, onSave }: {
  request: LeaveRequest
  canEdit: boolean
  onSave: (settlement: Settlement) => void
}) {
  const { apiFetch } = useAuth()
  const [day, setDay] = useState(request.start_date)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState("")
  const current = request.settlements?.find(item => item.day === day)
  const timed = request.start_time !== null

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (busy) return
    const fields = new FormData(event.currentTarget)
    setBusy(true)
    setError("")
    try {
      const response = await apiFetch(`/annual-leave-requests/${request.id}/settlements/${day}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          actual_start: fields.get("actual_start") || null,
          actual_end: fields.get("actual_end") || null,
          overtime_minutes: Number(fields.get("overtime_minutes") || 0),
        }),
      })
      if (!response.ok) throw new Error(await readError(response, "Barazimi nuk u ruajt."))
      onSave(await response.json())
      toast.success("Barazimi u ruajt.")
    } catch (error) {
      setError(error instanceof Error ? error.message : "Barazimi nuk u ruajt.")
    } finally {
      setBusy(false)
    }
  }

  return (
    <section aria-label="Barazimi i mungesës" className="space-y-3 border-t pt-3 text-sm">
      {request.settlements?.length > 0 && (
        <ul className="space-y-1">
          {request.settlements.map(item => (
            <li key={item.day}>
              {formatDate(item.day)} · {item.actual_start && item.actual_end
                ? `${item.actual_start.slice(0, 5)}–${item.actual_end.slice(0, 5)}`
                : "Gjithë ditën"} · {item.overtime_minutes} min të kompensuara
            </li>
          ))}
        </ul>
      )}
      {canEdit && (
        <form key={day + JSON.stringify(current)} className="space-y-3" onSubmit={save}>
          <div className="space-y-2">
            <Label htmlFor="leave-settlement-day">Data e barazimit</Label>
            <Input id="leave-settlement-day" type="date" min={request.start_date} max={request.end_date}
              value={day} disabled={busy} required onChange={event => {
                setError("")
                setDay(event.target.value)
              }} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div className="space-y-2">
              <Label htmlFor="leave-actual-start">Dalja faktike</Label>
              <Input id="leave-actual-start" name="actual_start" type="time" required={timed} disabled={busy}
                defaultValue={current?.actual_start?.slice(0, 5) ?? request.start_time?.slice(0, 5)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="leave-actual-end">Kthimi faktik</Label>
              <Input id="leave-actual-end" name="actual_end" type="time" required={timed} disabled={busy}
                defaultValue={current?.actual_end?.slice(0, 5) ?? request.end_time?.slice(0, 5)} />
            </div>
          </div>
          {!timed && <p className="text-muted-foreground">Për mungesë gjithëditore, lëri orët bosh.</p>}
          <div className="space-y-2">
            <Label htmlFor="leave-overtime-minutes">Minuta të kompensuara nga orët plus</Label>
            <Input id="leave-overtime-minutes" name="overtime_minutes" type="number" min={0} max={480}
              disabled={busy} defaultValue={current?.overtime_minutes ?? 0} />
          </div>
          {error && <p role="alert" className="text-destructive">{error}</p>}
          <Button type="submit" disabled={busy || !day}>Ruaj barazimin</Button>
        </form>
      )}
    </section>
  )
}

function RequestList({
  requests, emptyText, onOpen,
}: {
  requests: LeaveRequest[]
  emptyText: string
  onOpen: (request: LeaveRequest) => void
}) {
  if (!requests.length) return <p className="text-sm text-muted-foreground">{emptyText}</p>
  return (
    <ul className="divide-y">
      {requests.map((request) => (
        <li key={request.id}>
          <button
            type="button"
            className="flex w-full flex-wrap items-start justify-between gap-2 rounded-md px-2 py-3 text-left hover:bg-muted focus-visible:outline-ring"
            onClick={() => onOpen(request)}
          >
            <span className="min-w-0">
              <span className="block text-sm font-medium">PV-{request.number} · {request.requester_name}</span>
              <span className="block text-sm">{request.leave_type ? specialLeaveLabels[request.leave_type] : "Pushim vjetor"}</span>
              <span className="block text-sm text-muted-foreground">{formatPeriod(request)}</span>
            </span>
            <Badge variant="outline" className={statusStyles[request.status]}>{statusLabels[request.status]}</Badge>
          </button>
        </li>
      ))}
    </ul>
  )
}

export default function AnnualLeaveRequestsPage() {
  const { user, apiFetch } = useAuth()
  const [inbox, setInbox] = useState<Inbox | null>(null)
  const [loadError, setLoadError] = useState("")
  const [duration, setDuration] = useState("full-day")
  const [leaveType, setLeaveType] = useState<SpecialLeaveType | "annual" | "">("")
  const [startDate, setStartDate] = useState("")
  const [endDate, setEndDate] = useState("")
  const [submitting, setSubmitting] = useState(false)
  const [selected, setSelected] = useState<LeaveRequest | null>(null)
  const [decisionNote, setDecisionNote] = useState("")
  const [deciding, setDeciding] = useState(false)

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoadError("")
    try {
      const response = await apiFetch("/annual-leave-requests?include_staff=false", { signal })
      if (!response.ok) throw new Error(await readError(response, "Kërkesat nuk u ngarkuan."))
      const data: Inbox = await response.json()
      if (!signal?.aborted) setInbox(data)
    } catch (error) {
      if (!signal?.aborted) setLoadError(error instanceof Error ? error.message : "Kërkesat nuk u ngarkuan.")
    }
  }, [apiFetch])

  useEffect(() => {
    const controller = new AbortController()
    if (user?.id) void load(controller.signal)
    return () => controller.abort()
  }, [load, user?.id])

  async function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (!inbox || inbox.submission_block || submitting || !leaveType) return
    const form = event.currentTarget
    const fields = new FormData(form)
    const withHours = duration === "hours"
    const firstDate = fields.get("start_date")
    setSubmitting(true)
    try {
      const response = await apiFetch("/annual-leave-requests", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          leave_type: leaveType === "annual" ? null : leaveType,
          start_date: firstDate,
          end_date: withHours ? firstDate : fields.get("end_date") || firstDate,
          start_time: withHours ? fields.get("start_time") : null,
          end_time: withHours ? fields.get("end_time") : null,
          return_date: fields.get("return_date") || null,
          note: fields.get("note") || null,
        }),
      })
      if (!response.ok) throw new Error(await readError(response, "Kërkesa nuk u dërgua."))
      const request: LeaveRequest = await response.json()
      setInbox((current) => current && { ...current, requests: [request, ...current.requests] })
      form.reset()
      setStartDate("")
      setEndDate("")
      setDuration("full-day")
      setLeaveType("")
      toast.success(`Kërkesa PV-${request.number} iu dërgua ${request.reviewer_name} për miratim.`)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Kërkesa nuk u dërgua.")
    } finally {
      setSubmitting(false)
    }
  }

  async function decide(status: Decision) {
    if (!selected || deciding) return
    setDeciding(true)
    try {
      const response = await apiFetch(`/annual-leave-requests/${selected.id}/decision`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ status, note: decisionNote || null }),
      })
      if (!response.ok) throw new Error(await readError(response, "Vendimi nuk u ruajt."))
      const request: LeaveRequest = await response.json()
      setInbox((current) => current && {
        ...current, requests: current.requests.map((item) => item.id === request.id ? request : item),
      })
      setSelected(request)
      if (status === "approved") void load()
      setDecisionNote("")
      toast.success(`Kërkesa PV-${request.number} ${status === "approved" ? "u miratua" : "u refuzua"}.`)
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Vendimi nuk u ruajt.")
    } finally {
      setDeciding(false)
    }
  }

  function openRequest(request: LeaveRequest) {
    setDecisionNote("")
    setSelected(request)
  }

  const ownRequests = inbox?.requests.filter((request) => request.requester_user_id === user?.id) ?? []
  const reviewRequests = inbox?.requests.filter((request) => request.requester_user_id !== user?.id) ?? []
  const canDecide = selected?.status === "pending" && selected.requester_user_id !== user?.id

  return (
    <section aria-labelledby="annual-leave-heading" className="mx-auto max-w-6xl space-y-6 p-4 md:p-6">
      <h1 id="annual-leave-heading" className="text-2xl font-semibold tracking-tight">Kërkesat për pushim vjetor</h1>
      {loadError ? (
        <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
          <p>{loadError}</p>
          <Button variant="outline" size="sm" onClick={() => void load()}>Provo sërish</Button>
        </div>
      ) : null}
      {!inbox && !loadError ? <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p> : null}
      {inbox ? (
        <div className="grid items-start gap-6 lg:grid-cols-2">
          <Card>
            <CardHeader><CardTitle>Kërkesë e re</CardTitle></CardHeader>
            <CardContent>
              <PersonalBalance balance={inbox.balance} />
              {inbox.submission_block ? (
                <p className="text-sm text-muted-foreground">{inbox.submission_block}</p>
              ) : (
                <form className="space-y-4" onSubmit={submit}>
                  <div className="flex flex-wrap gap-x-5 gap-y-1 text-sm text-muted-foreground">
                    <span><strong className="text-foreground">{user?.full_name}</strong></span>
                    <span>Miratuesi <strong className="text-foreground">{inbox.reviewer_name}</strong></span>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="leave-type">Lloji i pushimit</Label>
                    <Select required value={leaveType} onValueChange={value => setLeaveType(value as typeof leaveType)}>
                      <SelectTrigger id="leave-type"><SelectValue placeholder="Zgjidh llojin e pushimit" /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="annual">Pushim vjetor</SelectItem>
                        {Object.entries(specialLeaveLabels).map(([value, label]) => (
                          <SelectItem key={value} value={value}>{label}</SelectItem>
                        ))}
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="leave-duration">Kohëzgjatja</Label>
                    <Select value={duration} onValueChange={setDuration}>
                      <SelectTrigger id="leave-duration"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value="full-day">Gjithë ditën</SelectItem>
                        <SelectItem value="hours">Me orë</SelectItem>
                      </SelectContent>
                    </Select>
                  </div>
                  <div className="grid gap-4 sm:grid-cols-2">
                    <div className="space-y-2">
                      <Label htmlFor="leave-start">{duration === "hours" ? "Data" : "Data e fillimit"}</Label>
                      <Input id="leave-start" name="start_date" type="date" required min={inbox.earliest_start_date} value={startDate} onChange={(event) => {
                        setStartDate(event.target.value)
                        if (endDate && endDate < event.target.value) setEndDate("")
                      }} />
                      <p className="text-xs text-muted-foreground">Kërkesa bëhet të paktën 3 ditë kalendarike përpara.</p>
                    </div>
                    {duration === "full-day" ? (
                      <div className="space-y-2">
                        <Label htmlFor="leave-end">Data e përfundimit</Label>
                        <Input id="leave-end" name="end_date" type="date" min={startDate} value={endDate || startDate}
                          onChange={(event) => setEndDate(event.target.value)} />
                      </div>
                    ) : (
                      <>
                        <div className="space-y-2">
                          <Label htmlFor="leave-start-time">Nga ora</Label>
                          <Input id="leave-start-time" name="start_time" type="time" required />
                        </div>
                        <div className="space-y-2">
                          <Label htmlFor="leave-end-time">Deri në orën</Label>
                          <Input id="leave-end-time" name="end_time" type="time" required />
                        </div>
                      </>
                    )}
                    <div className="space-y-2">
                      <Label htmlFor="leave-return">Kthimi në punë <span className="text-muted-foreground">(opsional)</span></Label>
                      <Input id="leave-return" name="return_date" type="date"
                        min={duration === "hours" ? startDate : endDate || startDate} />
                    </div>
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="leave-note">Shënim <span className="text-muted-foreground">(opsional)</span></Label>
                    <Textarea id="leave-note" name="note" rows={3} maxLength={1000} />
                  </div>
                  <Button type="submit" disabled={submitting || !leaveType}>
                    {submitting ? "Duke dërguar…" : "Dërgo për miratim"}
                  </Button>
                </form>
              )}
            </CardContent>
          </Card>
          <div className="space-y-6">
            {inbox.can_review ? (
              <Card>
                <CardHeader><CardTitle>Kërkesat për shqyrtim</CardTitle></CardHeader>
                <CardContent>
                  <RequestList requests={reviewRequests} emptyText="Nuk ke kërkesa për shqyrtim." onOpen={openRequest} />
                </CardContent>
              </Card>
            ) : null}
            <Card>
              <CardHeader><CardTitle>Kërkesat e mia</CardTitle></CardHeader>
              <CardContent>
                <RequestList requests={ownRequests} emptyText="Nuk ke dërguar ende asnjë kërkesë." onOpen={openRequest} />
              </CardContent>
            </Card>
          </div>
        </div>
      ) : null}

      <Dialog open={selected !== null} onOpenChange={(open) => { if (!open && !deciding) setSelected(null) }}>
        {selected ? (
          <DialogContent className="max-h-[90dvh] overflow-y-auto">
            <DialogHeader>
              <DialogTitle>PV-{selected.number} · {selected.requester_name}</DialogTitle>
              <DialogDescription>
                {selected.department_name} · {selected.leave_type ? specialLeaveLabels[selected.leave_type] : "Pushim vjetor"} · {formatPeriod(selected)}
              </DialogDescription>
            </DialogHeader>
            <dl className="grid grid-cols-[auto_minmax(0,1fr)] items-start gap-x-4 gap-y-2 text-sm">
              <dt>Statusi</dt>
              <dd><Badge variant="outline" className={statusStyles[selected.status]}>{statusLabels[selected.status]}</Badge></dd>
              <dt>Dërguar</dt><dd>{dateTimeFormat.format(new Date(selected.created_at))}</dd>
              <dt>Miratuesi</dt><dd>{selected.reviewer_name}</dd>
              {selected.return_date ? <><dt>Kthimi në punë</dt><dd>{formatDate(selected.return_date)}</dd></> : null}
              {selected.note ? <><dt>Shënim</dt><dd className="whitespace-pre-wrap break-words">{selected.note}</dd></> : null}
              {selected.decided_at ? <><dt>Vendimi</dt><dd>{dateTimeFormat.format(new Date(selected.decided_at))}</dd></> : null}
              {selected.decision_note ? (
                <><dt>Shënimi i vendimit</dt><dd className="whitespace-pre-wrap break-words">{selected.decision_note}</dd></>
              ) : null}
            </dl>
            {selected.status === "approved" && !selected.leave_type && (selected.requester_user_id !== user?.id || selected.settlements?.length > 0) && (
              <LeaveSettlement key={selected.id} request={selected} canEdit={selected.requester_user_id !== user?.id}
                onSave={settlement => {
                  setSelected({
                    ...selected,
                    settlements: [...(selected.settlements ?? []).filter(item => item.day !== settlement.day), settlement]
                      .sort((a, b) => a.day.localeCompare(b.day)),
                  })
                  void load()
                }} />
            )}
            {canDecide ? (
              <>
                <div className="space-y-2">
                  <Label htmlFor="leave-decision-note">Shënimi i vendimit</Label>
                  <Textarea id="leave-decision-note" value={decisionNote} maxLength={1000}
                    placeholder="Plotëso arsyen nëse e refuzon kërkesën."
                    onChange={(event) => setDecisionNote(event.target.value)} />
                </div>
                <DialogFooter>
                  <Button variant="destructive" disabled={deciding || !decisionNote.trim()}
                    onClick={() => void decide("rejected")}>Refuzo</Button>
                  <Button disabled={deciding} onClick={() => void decide("approved")}>Mirato</Button>
                </DialogFooter>
              </>
            ) : null}
          </DialogContent>
        ) : null}
      </Dialog>
    </section>
  )
}
