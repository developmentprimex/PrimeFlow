"use client"

import { useCallback, useEffect, useState, type FormEvent } from "react"
import { toast } from "sonner"

import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"

const ruleKinds = {
  eligibility: "E drejta për pushim vjetor",
  monthly_accrual: "Shtesa mujore e PV-së",
  absence_deduction: "Zbritje për mungesa",
  lateness_deduction: "Zbritje për vonesa",
  other: "Rregull tjetër",
} as const

type RuleKind = keyof typeof ruleKinds
type Rule = {
  id: string
  title: string
  kind: RuleKind
  description: string
  threshold_months: number | null
  monthly_days: string | null
  updated_at: string
}
type Draft = Pick<Rule, "title" | "description" | "kind"> & { id?: string; months: string; days: string }

const rulesPath = "/annual-leave-requests/rules"
const updatedDate = new Intl.DateTimeFormat("sq-AL", { dateStyle: "short", timeZone: "Europe/Budapest" })
const orderRules = (rules: Rule[]) => rules.sort((a, b) => a.title.localeCompare(b.title, "sq"))

function summarizeRule(rule: Rule) {
  if (rule.threshold_months != null) {
    return `${ruleKinds[rule.kind]} · ${rule.threshold_months} muaj nga fillimi i punës`
  }
  if (rule.monthly_days != null) return `${ruleKinds[rule.kind]} · ${rule.monthly_days.replace(".", ",")} ditë / muaj`
  return ruleKinds[rule.kind]
}

export default function AnnualLeaveRulesPage() {
  const { user, apiFetch } = useAuth()
  const [rules, setRules] = useState<Rule[] | null>(null)
  const [loadError, setLoadError] = useState(false)
  const [draft, setDraft] = useState<Draft | null>(null)
  const [saving, setSaving] = useState(false)
  const [saveError, setSaveError] = useState("")
  const isAdmin = user?.role === "ADMIN"
  const canView = isAdmin || user?.role === "MANAGER"

  const load = useCallback(async (signal?: AbortSignal) => {
    setLoadError(false)
    try {
      const response = await apiFetch(rulesPath, { signal, cache: "no-store" })
      if (!response.ok) throw new Error()
      const data: Rule[] = await response.json()
      if (!signal?.aborted) setRules(orderRules(data))
    } catch {
      if (!signal?.aborted) setLoadError(true)
    }
  }, [apiFetch])

  useEffect(() => {
    const controller = new AbortController()
    if (canView) void load(controller.signal)
    return () => controller.abort()
  }, [canView, load, user?.id])

  function openEditor(rule?: Rule) {
    setSaveError("")
    setDraft(rule ? {
      id: rule.id, title: rule.title, description: rule.description, kind: rule.kind,
      months: rule.threshold_months?.toString() ?? "", days: rule.monthly_days ?? "",
    } : { title: "", description: "", kind: "eligibility", months: "", days: "" })
  }

  async function save(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    if (saving || !draft) return
    const title = draft.title.trim()
    const description = draft.description.trim()
    if (!title) {
      setSaveError("Plotëso titullin.")
      return
    }
    setSaving(true)
    setSaveError("")
    try {
      const response = await apiFetch(draft.id ? `${rulesPath}/${draft.id}` : rulesPath, {
        method: draft.id ? "PUT" : "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          title, description, kind: draft.kind,
          threshold_months: draft.kind === "eligibility" && draft.months !== "" ? Number(draft.months) : null,
          monthly_days: draft.kind === "monthly_accrual" && draft.days !== "" ? Number(draft.days) : null,
        }),
      })
      if (!response.ok) throw new Error()
      const rule: Rule = await response.json()
      setRules(current => orderRules([...(current ?? []).filter(item => item.id !== rule.id), rule]))
      setDraft(null)
      toast.success("Rregulli u ruajt.")
    } catch {
      setSaveError("Rregulli nuk u ruajt. Provo sërish.")
    } finally {
      setSaving(false)
    }
  }

  return (
    <section aria-labelledby="pv-rules-heading" className="mx-auto max-w-6xl space-y-5 p-4 md:p-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 id="pv-rules-heading" className="text-2xl font-semibold tracking-tight">Rregullat e PV-së</h1>
        {isAdmin && rules && <Button onClick={() => openEditor()}>Shto rregull</Button>}
      </div>
      {user && !canView && <p role="alert" className="text-sm">Rregullat e PV-së janë të disponueshme për administratorët dhe menaxherët.</p>}
      {canView && <>
        <p className="text-sm text-muted-foreground">PrimeFlow llogarit PV-në automatikisht nga data e fillimit të punës, raporti dhe PV-të e miratuara. Rregullat më poshtë ruhen si dokumentim.</p>
        {!rules && !loadError && <p role="status" className="text-sm">Duke ngarkuar…</p>}
        {loadError && (
          <div role="alert" className="flex items-center gap-3 text-sm">
            Rregullat nuk u ngarkuan.
            <Button size="sm" variant="outline" onClick={() => void load()}>Provo sërish</Button>
          </div>
        )}
        {rules && (
          <Table
            aria-label="Rregullat e PV-së"
            containerClassName="rounded-md border-2 border-foreground/60"
            className="border-separate border-spacing-0 tabular-nums [&_:is(th,td)]:border-r [&_:is(th,td)]:border-b [&_:is(th,td)]:border-foreground/25 [&_:is(th,td)]:px-3 [&_tr>:last-child]:border-r-0 [&_tbody>tr:last-child>td]:border-b-0"
          >
            <TableHeader className="bg-muted/60 text-xs uppercase tracking-wide [&_th]:font-semibold">
              <TableRow>
                <TableHead scope="col" className="w-12 min-w-12 text-center">Nr.</TableHead>
                <TableHead scope="col">Rregulli</TableHead>
                <TableHead scope="col">Përditësuar</TableHead>
                {isAdmin && <TableHead scope="col" className="text-right">Veprimet</TableHead>}
              </TableRow>
            </TableHeader>
            <TableBody>
              {rules.length === 0 && <TableRow><TableCell colSpan={isAdmin ? 4 : 3} className="py-4 text-muted-foreground">Ende s’ka rregulla të ruajtura.</TableCell></TableRow>}
              {rules.map((rule, index) => (
                <TableRow key={rule.id}>
                  <TableCell className="text-center text-muted-foreground">{index + 1}</TableCell>
                  <TableCell className="py-3 whitespace-normal wrap-break-word">
                    <p className="font-medium">{rule.title}</p>
                    <p className="text-xs text-muted-foreground">{summarizeRule(rule)}</p>
                    {rule.description && <p className="mt-1 whitespace-pre-wrap text-muted-foreground">{rule.description}</p>}
                  </TableCell>
                  <TableCell>{updatedDate.format(new Date(rule.updated_at))}</TableCell>
                  {isAdmin && <TableCell className="text-right">
                    <Button variant="outline" size="sm" onClick={() => openEditor(rule)} aria-label={`Edito ${rule.title}`}>Edito</Button>
                  </TableCell>}
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </>}
      <Dialog open={Boolean(draft) && isAdmin} onOpenChange={open => { if (!open && !saving) setDraft(null) }}>
        {draft && <DialogContent>
          <DialogHeader>
            <DialogTitle>{draft.id ? "Edito rregullin" : "Shto rregull"}</DialogTitle>
            <DialogDescription>Vlerat dhe mënyra e zbatimit mund të plotësohen më vonë.</DialogDescription>
          </DialogHeader>
          <form className="space-y-4" onSubmit={save}>
            <div className="space-y-2">
              <Label htmlFor="pv-rule-kind">Lloji i rregullit</Label>
              <Select value={draft.kind} disabled={saving} onValueChange={(kind: RuleKind) => setDraft({ ...draft, kind })}>
                <SelectTrigger id="pv-rule-kind" className="w-full"><SelectValue /></SelectTrigger>
                <SelectContent>
                  {Object.entries(ruleKinds).map(([value, label]) => <SelectItem key={value} value={value}>{label}</SelectItem>)}
                </SelectContent>
              </Select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="pv-rule-title">Titulli</Label>
              <Input id="pv-rule-title" required maxLength={160} disabled={saving} value={draft.title}
                onChange={event => setDraft({ ...draft, title: event.target.value })} />
            </div>
            {draft.kind === "eligibility" && <div className="space-y-2">
              <Label htmlFor="pv-rule-months">Muaj nga fillimi i punës</Label>
              <Input id="pv-rule-months" type="number" min={0} max={2147483647} step={1} disabled={saving} aria-describedby="pv-rule-months-hint"
                value={draft.months} onChange={event => setDraft({ ...draft, months: event.target.value })} />
              <p id="pv-rule-months-hint" className="text-xs text-muted-foreground">Vendos një numër të plotë, p.sh. 6.</p>
            </div>}
            {draft.kind === "monthly_accrual" && <div className="space-y-2">
              <Label htmlFor="pv-rule-days">Ditë pushimi që shtohen në muaj</Label>
              <Input id="pv-rule-days" type="number" inputMode="decimal" min={0} max={999.99} step={0.01} disabled={saving}
                aria-describedby="pv-rule-days-hint" value={draft.days}
                onChange={event => setDraft({ ...draft, days: event.target.value })} />
              <p id="pv-rule-days-hint" className="text-xs text-muted-foreground">Përdor deri në dy shifra dhjetore, p.sh. 1,67.</p>
            </div>}
            <div className="space-y-2">
              <Label htmlFor="pv-rule-description">{draft.kind.endsWith("_deduction") ? "Mënyra e zbritjes" : "Përshkrimi"}</Label>
              <Textarea id="pv-rule-description" maxLength={4000} disabled={saving} value={draft.description}
                onChange={event => setDraft({ ...draft, description: event.target.value })} />
            </div>
            {saveError && <p role="alert" className="text-sm text-destructive">{saveError}</p>}
            <DialogFooter>
              <Button type="button" variant="outline" disabled={saving} onClick={() => setDraft(null)}>Anulo</Button>
              <Button type="submit" disabled={saving}>{saving ? "Duke ruajtur…" : "Ruaj"}</Button>
            </DialogFooter>
          </form>
        </DialogContent>}
      </Dialog>
    </section>
  )
}
