"use client"

import * as React from "react"
import { Eye, EyeOff, ListFilter } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader } from "@/components/ui/card"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { DropdownMenu, DropdownMenuContent, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useAuth } from "@/lib/auth"

const endpoint = "/microsoft-mail/rules/mailboxes"
const mailboxes = {
  "info-px": "INFO PX · info@primexeu.com",
  it: "EM IT · it@forestdream.de",
  hf: "HOMEFACE · info@homeface.de",
  "px-eu": "PX EU · primex.eu@gmail.com",
  all: "Të gjitha kutitë",
}
const mailboxFilterOptions = [
  { value: "any", label: "Të gjitha" },
  ...Object.entries(mailboxes).map(([value, label]) => ({
    value,
    label: value === "all" ? "Rregulla për çdo kuti" : label.split(" · ")[0],
  })),
]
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
  source: keyof typeof mailboxes
  category: keyof typeof categories
  sender_address: string | null
  subject_mode: keyof typeof subjectModes | null
  subject_text: string | null
}

type Rule = RuleInput & { id: string; is_active: boolean; creator_initials: string | null }
type Preview = {
  source: Exclude<RuleInput["source"], "all">
  error: string | null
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

function RuleTableFilter({ label, value, options, onChange }: {
  label: string
  value: string
  options: { value: string; label: string }[]
  onChange: (value: string) => void
}) {
  const selected = options.find((option) => option.value === value)
  const description = selected ? `${label} (${selected.label})` : label

  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant={value === "any" ? "ghost" : "secondary"} size="icon-sm" className="size-7"
          aria-label={description} title={description}>
          <ListFilter aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-44">
        <DropdownMenuRadioGroup value={value} onValueChange={onChange}>
          {options.map((option) => (
            <DropdownMenuRadioItem key={option.value} value={option.value}>{option.label}</DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}

export function MailboxEmailRules() {
  const { apiFetch } = useAuth()
  const [rules, setRules] = React.useState<Rule[] | null>(null)
  const [loadError, setLoadError] = React.useState<string | null>(null)
  const [reload, setReload] = React.useState(0)
  const [editing, setEditing] = React.useState<Rule | "new" | null>(null)
  const [changingStatus, setChangingStatus] = React.useState<string | null>(null)
  const [mailboxFilter, setMailboxFilter] = React.useState("any")
  const [creatorFilter, setCreatorFilter] = React.useState("any")
  const [showInactive, setShowInactive] = React.useState(false)
  const creators = [...new Set((rules ?? []).flatMap((rule) => rule.creator_initials ? [rule.creator_initials] : []))]
    .sort((first, second) => first.localeCompare(second, "sq"))
  const creatorOptions = [
    { value: "any", label: "Të gjithë krijuesit" },
    ...creators.map((initials) => ({ value: initials, label: initials })),
  ]
  if (rules?.some((rule) => !rule.creator_initials)) {
    creatorOptions.push({ value: "unknown", label: "Autor i panjohur" })
  }
  const visibleRules = (rules ?? []).filter((rule) => (
    (showInactive || rule.is_active) &&
    (mailboxFilter === "any" || rule.source === mailboxFilter) &&
    (creatorFilter === "any" || (rule.creator_initials || "unknown") === creatorFilter)
  ))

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
    setRules((current) => {
      const entries = current ?? []
      return entries.some((entry) => entry.id === rule.id)
        ? entries.map((entry) => entry.id === rule.id ? rule : entry)
        : [...entries, rule]
    })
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
          <h1 className="text-lg font-semibold tracking-tight">Rregullat e emailit</h1>
          <CardDescription>Rregullat aktive vlejnë për kutitë postare të zgjedhura dhe për të gjithë në PrimeFlow.</CardDescription>
        </div>
        <div className="flex shrink-0 flex-wrap items-center gap-2">
          {rules && rules.length > 0 && (
            <Button
              variant="outline"
              size="sm"
              className="border-red-200 bg-red-50 text-red-800 hover:bg-red-100 hover:text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-300 dark:hover:bg-red-900 dark:hover:text-red-200"
              onClick={() => setShowInactive((value) => !value)}
            >
              {showInactive ? <EyeOff aria-hidden="true" /> : <Eye aria-hidden="true" />}
              {showInactive ? "Fshih joaktivet" : "Shfaq joaktivet"}
            </Button>
          )}
          <Button size="sm" disabled={rules === null || changingStatus !== null} onClick={() => setEditing("new")}>
            Shto rregull
          </Button>
        </div>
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
          <Table containerClassName="rounded-lg border" className="min-w-[46rem]">
            <TableHeader className="bg-muted/60 [&_th]:px-4 [&_th]:text-xs [&_th]:font-semibold [&_th]:uppercase">
              <TableRow className="hover:bg-transparent">
                <TableHead>Kategoria</TableHead>
                <TableHead className="py-2" aria-label="Kutia postare">
                  <div className="flex items-center gap-1.5">
                    <span>Kutia postare</span>
                    <RuleTableFilter label="Filtro sipas kutisë postare" value={mailboxFilter} options={mailboxFilterOptions} onChange={setMailboxFilter} />
                  </div>
                </TableHead>
                <TableHead>Kushtet</TableHead>
                <TableHead className="py-2 text-center" aria-label="Krijuar nga">
                  <div className="flex items-center justify-center gap-1.5">
                    <span>Krijuar nga</span>
                    <RuleTableFilter label="Filtro sipas krijuesit" value={creatorFilter} options={creatorOptions} onChange={setCreatorFilter} />
                  </div>
                </TableHead>
                <TableHead>Statusi</TableHead>
                <TableHead className="text-right">Veprimet</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody className="[&_td]:px-4 [&_td]:py-3">
              {visibleRules.length === 0 && (
                <TableRow>
                  <TableCell colSpan={6} className="text-center text-muted-foreground">
                    {showInactive ? "Nuk ka rregulla për këtë përzgjedhje." : "Nuk ka rregulla aktive për këtë përzgjedhje."}
                  </TableCell>
                </TableRow>
              )}
              {visibleRules.map((rule) => {
                const [mailbox, address] = mailboxes[rule.source].split(" · ")
                return (
                  <TableRow key={rule.id}>
                    <TableCell className="min-w-36 whitespace-normal font-medium">
                      {categories[rule.category]}
                    </TableCell>
                    <TableCell className="min-w-36 whitespace-normal">
                      <div className="font-medium">{mailbox}</div>
                      {address && <div className="break-all text-xs text-muted-foreground">{address}</div>}
                    </TableCell>
                    <TableCell className="min-w-40 whitespace-normal [overflow-wrap:anywhere]">
                      {rule.sender_address && <div>{rule.sender_address}</div>}
                      {rule.subject_mode && <div>{subjectModes[rule.subject_mode]} “{rule.subject_text}”</div>}
                    </TableCell>
                    <TableCell className="text-center">
                      {rule.creator_initials ? <Badge variant="outline">{rule.creator_initials}</Badge> : <span aria-label="Autor i panjohur">—</span>}
                    </TableCell>
                    <TableCell>
                      <Badge variant="outline" className={rule.is_active
                        ? "border-emerald-200 bg-emerald-50 text-emerald-800 dark:border-emerald-800 dark:bg-emerald-950 dark:text-emerald-300"
                        : "border-red-200 bg-red-50 text-red-800 dark:border-red-800 dark:bg-red-950 dark:text-red-300"
                      }>
                        <span aria-hidden="true" className="size-1.5 rounded-full bg-current" />
                        {rule.is_active ? "Aktiv" : "Joaktiv"}
                      </Badge>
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
                )
              })}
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
  const [source, setSource] = React.useState<RuleInput["source"] | "">(rule?.source ?? "")
  const [category, setCategory] = React.useState<RuleInput["category"]>(rule?.category ?? "app_notification")
  const [sender, setSender] = React.useState(rule?.sender_address ?? "")
  const [subjectMode, setSubjectMode] = React.useState<NonNullable<RuleInput["subject_mode"]>>(rule?.subject_mode ?? "contains")
  const [subject, setSubject] = React.useState(rule?.subject_text ?? "")
  const [preview, setPreview] = React.useState<Preview[] | null>(null)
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
    if (pending || !source || !hasCondition || !senderInput.current?.reportValidity()) return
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
        body: JSON.stringify(isPreview ? { ...conditions, source } : { ...conditions, source, category }),
      })
      if (isPreview) {
        setPreview(await readResponse<Preview[]>(response, fallback))
      } else {
        const saved = await readResponse<Rule>(response, fallback)
        onSaved(saved)
        toast.success(rule ? "Rregulli u ruajt." : "Rregulli u ruajt si joaktiv.")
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
            Mjafton adresa e dërguesit ose një frazë në subjekt. Nëse i plotëson të dyja, emaili duhet të përputhet me të dy kushtet.
          </DialogDescription>
        </DialogHeader>
        <form className="space-y-4" onSubmit={(event) => {
          event.preventDefault()
          void submit("save")
        }}>
          <div className="space-y-2">
            <Label htmlFor="email-rule-mailbox">Kutia postare</Label>
            <Select value={source} disabled={!!pending} onValueChange={(value) => {
              setSource(value as RuleInput["source"])
              setPreview(null)
            }}>
              <SelectTrigger id="email-rule-mailbox" className="w-full"><SelectValue placeholder="Zgjidh kutinë postare" /></SelectTrigger>
              <SelectContent>
                {Object.entries(mailboxes).map(([value, label]) => <SelectItem key={value} value={value}>{label}</SelectItem>)}
              </SelectContent>
            </Select>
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
              <div className="max-h-60 space-y-3 overflow-y-auto">
                {preview.map((result) => (
                  <section key={result.source} className="space-y-1">
                    <h3 className="font-medium">{mailboxes[result.source]}</h3>
                    {result.error ? <p className="text-destructive">{result.error}</p> : result.messages.length === 0 ? (
                      <p className="text-muted-foreground">Asnjë email nuk përputhet.</p>
                    ) : (
                      <ul className="divide-y">
                        {result.messages.map((message, index) => (
                          <li key={index} className="space-y-0.5 break-words py-2">
                            <div>{message.subject}</div>
                            <div className="text-xs text-muted-foreground">{message.sender} · {previewDate.format(new Date(message.received_datetime))}</div>
                          </li>
                        ))}
                      </ul>
                    )}
                    {result.has_more && <p className="text-muted-foreground">Po shfaqen 25 përputhjet më të fundit.</p>}
                  </section>
                ))}
              </div>
            </div>
          )}
          <div className="flex flex-wrap justify-end gap-2">
            <Button type="button" variant="outline" disabled={!source || !hasCondition || !!pending} onClick={() => void submit("preview")}>
              {pending === "preview" ? "Po provohet…" : "Provo rregullin"}
            </Button>
            <Button type="submit" disabled={!source || !hasCondition || !!pending}>
              {pending === "save" ? "Po ruhet…" : rule ? "Ruaj" : "Ruaj si joaktiv"}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}
