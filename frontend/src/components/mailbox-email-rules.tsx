"use client"

import * as React from "react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"

const endpoint = "/microsoft-mail/rules/info-px"
const categories = {
  app_notification: "Njoftime nga aplikacionet",
  routine_report: "Raporte automatike rutinë",
  auto_confirmation: "Konfirmime automatike",
  marketing: "Newsletter dhe marketing",
  duplicate: "Kopje të njoftimeve",
  other: "Tjetër",
}
const subjectModes = { starts_with: "Fillon me", contains: "Përmban" }

type RuleInput = {
  name: string
  category: keyof typeof categories
  sender_address: string | null
  subject_mode: keyof typeof subjectModes | null
  subject_text: string | null
}

type Rule = RuleInput & { id: string; is_active: boolean }
type Preview = {
  messages: { subject: string; sender: string; received_datetime: string }[]
  has_more: boolean
}

const previewDate = new Intl.DateTimeFormat("sq", { dateStyle: "short", timeStyle: "short" })

async function readResponse<T>(response: Response, fallback: string): Promise<T> {
  const data = await response.json().catch(() => null)
  if (!response.ok || data === null) {
    throw new Error(typeof data?.detail === "string" ? data.detail : fallback)
  }
  return data as T
}

export function MailboxEmailRules() {
  const { apiFetch } = useAuth()
  const [rules, setRules] = React.useState<Rule[] | null>(null)
  const [loadError, setLoadError] = React.useState<string | null>(null)
  const [reload, setReload] = React.useState(0)
  const [editing, setEditing] = React.useState<Rule | "new" | null>(null)
  const [changingStatus, setChangingStatus] = React.useState<string | null>(null)

  React.useEffect(() => {
    const request = new AbortController()
    void apiFetch(endpoint, { signal: request.signal, cache: "no-store" })
      .then((response) => readResponse<Rule[]>(response, "Lista e rregullave nuk u ngarkua."))
      .then((data) => { if (!request.signal.aborted) setRules(data) })
      .catch((error: unknown) => {
        if (!request.signal.aborted) setLoadError(error instanceof Error ? error.message : "Lista e rregullave nuk u ngarkua.")
      })
    return () => request.abort()
  }, [apiFetch, reload])

  const applySavedRule = (rule: Rule) => {
    setRules((current) => [...(current ?? []).filter((entry) => entry.id !== rule.id), rule]
      .sort((first, second) => first.name.localeCompare(second.name, "sq")))
  }

  const toggleStatus = async (rule: Rule) => {
    setChangingStatus(rule.id)
    try {
      const response = await apiFetch(`${endpoint}/${rule.id}/status`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !rule.is_active }),
      })
      const saved = await readResponse<Rule>(response, "Statusi i rregullit nuk u ruajt.")
      applySavedRule(saved)
      toast.success(saved.is_active ? "Rregulli u aktivizua." : "Rregulli u çaktivizua.")
    } catch (error) {
      toast.error(error instanceof Error ? error.message : "Statusi i rregullit nuk u ruajt.")
    } finally {
      setChangingStatus(null)
    }
  }

  return (
    <Card>
      <CardHeader className="gap-3 sm:flex sm:flex-row sm:items-start sm:justify-between">
        <div className="space-y-1">
          <h1 className="font-semibold">Rregullat e emailit</h1>
          <CardDescription>INFO PX · info@primexeu.com. Rregullat aktive vlejnë për të gjithë në PrimeFlow.</CardDescription>
        </div>
        <Button size="sm" disabled={rules === null || changingStatus !== null} onClick={() => setEditing("new")}>
          Shto rregull
        </Button>
      </CardHeader>
      <CardContent className="space-y-3">
        {loadError ? (
          <div className="flex flex-wrap items-center gap-2" role="alert">
            <span className="text-sm text-destructive">{loadError}</span>
            <Button variant="outline" size="sm" onClick={() => {
              setLoadError(null)
              setReload((value) => value + 1)
            }}>
              Provo përsëri
            </Button>
          </div>
        ) : rules === null ? (
          <p className="text-sm text-muted-foreground" role="status">Po ngarkohen rregullat…</p>
        ) : rules.length === 0 ? (
          <p className="text-sm text-muted-foreground">Ende s’ka rregulla të personalizuara.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Rregulli</TableHead>
                <TableHead>Kushtet</TableHead>
                <TableHead>Statusi</TableHead>
                <TableHead className="text-right">Veprimet</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {rules.map((rule) => (
                <TableRow key={rule.id}>
                  <TableCell className="min-w-36 whitespace-normal break-words">
                    <div className="font-medium">{rule.name}</div>
                    <div className="text-xs text-muted-foreground">{categories[rule.category]}</div>
                  </TableCell>
                  <TableCell className="min-w-40 whitespace-normal break-all">
                    {rule.sender_address && <div>{rule.sender_address}</div>}
                    {rule.subject_mode && <div>{subjectModes[rule.subject_mode]} “{rule.subject_text}”</div>}
                  </TableCell>
                  <TableCell>
                    <Badge variant={rule.is_active ? "default" : "secondary"}>{rule.is_active ? "Aktiv" : "Joaktiv"}</Badge>
                  </TableCell>
                  <TableCell>
                    <div className="flex justify-end gap-2">
                      <Button variant="outline" size="sm" disabled={changingStatus !== null} onClick={() => setEditing(rule)}>
                        Edito
                      </Button>
                      <Button variant="outline" size="sm" disabled={changingStatus !== null} onClick={() => void toggleStatus(rule)}>
                        {changingStatus === rule.id ? "Po ruhet…" : rule.is_active ? "Çaktivizo" : "Aktivizo"}
                      </Button>
                    </div>
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </CardContent>
      {editing && (
        <RuleEditor
          rule={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={(rule) => {
            applySavedRule(rule)
            setEditing(null)
          }}
        />
      )}
    </Card>
  )
}

function RuleEditor({ rule, onClose, onSaved }: { rule: Rule | null; onClose: () => void; onSaved: (rule: Rule) => void }) {
  const { apiFetch } = useAuth()
  const [name, setName] = React.useState(rule?.name ?? "")
  const [category, setCategory] = React.useState<RuleInput["category"]>(rule?.category ?? "app_notification")
  const [sender, setSender] = React.useState(rule?.sender_address ?? "")
  const [subjectMode, setSubjectMode] = React.useState<NonNullable<RuleInput["subject_mode"]>>(rule?.subject_mode ?? "contains")
  const [subject, setSubject] = React.useState(rule?.subject_text ?? "")
  const [preview, setPreview] = React.useState<Preview | null>(null)
  const [pending, setPending] = React.useState<"save" | "preview" | null>(null)
  const [error, setError] = React.useState<string | null>(null)
  const senderInput = React.useRef<HTMLInputElement>(null)

  const conditions = {
    sender_address: sender.trim() || null,
    subject_text: subject.trim() || null,
    subject_mode: subject.trim() ? subjectMode : null,
  }
  const hasCondition = Boolean(conditions.sender_address || conditions.subject_text)

  const submit = async (action: "save" | "preview") => {
    if (pending || !hasCondition || !senderInput.current?.reportValidity()) return
    setPending(action)
    setError(null)
    const isPreview = action === "preview"
    const fallback = isPreview ? "Prova e rregullit dështoi." : "Rregulli nuk u ruajt."
    if (isPreview) setPreview(null)
    try {
      const path = isPreview ? `${endpoint}/preview` : rule ? `${endpoint}/${rule.id}` : endpoint
      const response = await apiFetch(path, {
        method: isPreview || !rule ? "POST" : "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(isPreview ? conditions : { ...conditions, name: name.trim(), category }),
      })
      if (isPreview) {
        setPreview(await readResponse<Preview>(response, fallback))
      } else {
        const saved = await readResponse<Rule>(response, fallback)
        onSaved(saved)
        toast.success("Rregulli u ruajt.")
      }
    } catch (error) {
      setError(error instanceof Error ? error.message : fallback)
    } finally {
      setPending(null)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => { if (!open && !pending) onClose() }}>
      <DialogContent className="max-h-[90dvh] overflow-y-auto sm:max-w-xl">
        <DialogHeader>
          <DialogTitle>{rule ? "Edito rregullin" : "Shto rregull"}</DialogTitle>
          <DialogDescription>
            Kur plotëson dërguesin dhe subjektin, emaili duhet të përputhet me të dyja kushtet.
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(event) => {
          event.preventDefault()
          if (name.trim()) void submit("save")
        }}>
          <div className="grid gap-3 sm:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="email-rule-name">Emri</Label>
              <Input id="email-rule-name" value={name} maxLength={120} required disabled={!!pending} onChange={(event) => setName(event.target.value)} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="email-rule-category">Kategoria</Label>
              <Select value={category} disabled={!!pending} onValueChange={(value) => setCategory(value as RuleInput["category"])}>
                <SelectTrigger id="email-rule-category" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {Object.entries(categories).map(([value, label]) => <SelectItem key={value} value={value}>{label}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
          </div>
          <div className="space-y-2">
            <Label htmlFor="email-rule-sender">Adresa e saktë e dërguesit</Label>
            <Input
              ref={senderInput} id="email-rule-sender" type="email" value={sender} maxLength={254} disabled={!!pending}
              onChange={(event) => { setSender(event.target.value); setPreview(null) }}
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="email-rule-subject">Fraza në subjekt</Label>
            <div className="grid gap-2 sm:grid-cols-[9rem_1fr]">
              <Select
                value={subjectMode} disabled={!!pending}
                onValueChange={(value) => { setSubjectMode(value as typeof subjectMode); setPreview(null) }}
              >
                <SelectTrigger aria-label="Mënyra e përputhjes së subjektit" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {Object.entries(subjectModes).map(([value, label]) => <SelectItem key={value} value={value}>{label}</SelectItem>)}
                </SelectContent>
              </Select>
              <Input
                id="email-rule-subject" value={subject} maxLength={255} disabled={!!pending}
                onChange={(event) => { setSubject(event.target.value); setPreview(null) }}
              />
            </div>
          </div>
          {error && <p className="text-sm text-destructive" role="alert">{error}</p>}
          {preview && (
            <div className="space-y-2 rounded-md border p-3 text-sm" aria-live="polite">
              <div className="font-medium">Përputhjet gjatë 7 ditëve të fundit</div>
              {preview.messages.length === 0 ? (
                <p className="text-muted-foreground">Asnjë email nuk përputhet.</p>
              ) : (
                <ul className="max-h-48 divide-y overflow-y-auto">
                  {preview.messages.map((message, index) => (
                    <li key={index} className="space-y-0.5 break-words py-2">
                      <div>{message.subject}</div>
                      <div className="text-xs text-muted-foreground">{message.sender} · {previewDate.format(new Date(message.received_datetime))}</div>
                    </li>
                  ))}
                </ul>
              )}
              {preview.has_more && <p className="text-muted-foreground">Po shfaqen 25 përputhjet më të fundit.</p>}
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="outline" disabled={!hasCondition || !!pending} onClick={() => void submit("preview")}>
              {pending === "preview" ? "Po provohet…" : "Provo rregullin"}
            </Button>
            <Button type="submit" disabled={!name.trim() || !hasCondition || !!pending}>
              {pending === "save" ? "Po ruhet…" : rule ? "Ruaj" : "Ruaj si joaktiv"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
