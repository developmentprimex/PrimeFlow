"use client"

import * as React from "react"
import { CheckCircle2, ListPlus, Loader2, Plus, ShieldCheck, Trash2, Users, XCircle } from "lucide-react"
import { toast } from "sonner"

import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Checkbox } from "@/components/ui/checkbox"
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { useAuth } from "@/lib/auth"

type SendMode = "none" | "approval" | "direct"
type Member = { user_id: string; full_name: string; email: string; send_mode: SendMode; is_approver: boolean }
type Access = { send_mode: SendMode; is_approver: boolean }

const SEND_LABEL: Record<SendMode, string> = { none: "Vetëm lexim", approval: "Me aprovim", direct: "Direkt" }
type Mailbox = { id: string; email: string; display_name: string; is_active: boolean; members: Member[] }
type UserLookup = { id: string; email: string; full_name: string | null; is_active: boolean }

const base = "/shared-mailboxes/admin/mailboxes"

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  const data = await response.json().catch(() => null)
  if (!response.ok) throw new Error(typeof data?.detail === "string" ? data.detail : fallback)
  return data as T
}

export function SharedMailboxAccess() {
  const { apiFetch } = useAuth()
  const [permissions, setPermissions] = React.useState<Permissions | null>(null)
  const [mailboxes, setMailboxes] = React.useState<Mailbox[] | null>(null)
  const [users, setUsers] = React.useState<UserLookup[]>([])
  const [editing, setEditing] = React.useState<Mailbox | null>(null)
  const [adding, setAdding] = React.useState(false)
  const [bulkAdding, setBulkAdding] = React.useState(false)
  const [checks, setChecks] = React.useState<Record<string, { ok: boolean; detail: string } | "loading">>({})

  const load = React.useCallback(async () => {
    try {
      const allowed = await readJson<Permissions>(await apiFetch("/shared-mailboxes/permissions", { cache: "no-store" }), "Lejet nuk u ngarkuan.")
      setPermissions(allowed)
      if (!allowed.can_manage) return
      const [boxes, people] = await Promise.all([
        apiFetch(base, { cache: "no-store" }).then((r) => readJson<Mailbox[]>(r, "Mailbox-at nuk u ngarkuan.")),
        apiFetch("/users/lookup", { cache: "no-store" }).then((r) => readJson<UserLookup[]>(r, "Përdoruesit nuk u ngarkuan.")),
      ])
      setMailboxes(boxes)
      setUsers(people.sort((a, b) => (a.full_name || a.email).localeCompare(b.full_name || b.email)))
    } catch (e) {
      setMailboxes([])
      toast.error((e as Error).message)
    }
  }, [apiFetch])

  React.useEffect(() => {
    void load()
  }, [load])

  const replace = (box: Mailbox) => setMailboxes((prev) => prev?.map((b) => (b.id === box.id ? box : b)) ?? [box])

  async function toggleActive(box: Mailbox) {
    try {
      replace(await readJson<Mailbox>(await apiFetch(`${base}/${box.id}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ is_active: !box.is_active }),
      }), "Nuk u ruajt."))
    } catch (e) {
      toast.error((e as Error).message)
    }
  }

  async function remove(box: Mailbox) {
    if (!window.confirm(`Ta heq ${box.email} nga PrimeFlow? Email-at në Microsoft 365 nuk fshihen.`)) return
    const response = await apiFetch(`${base}/${box.id}`, { method: "DELETE" })
    if (!response.ok) {
      toast.error("Nuk u hoq.")
      return
    }
    setMailboxes((prev) => prev?.filter((b) => b.id !== box.id) ?? [])
  }

  async function check(box: Mailbox) {
    setChecks((c) => ({ ...c, [box.id]: "loading" }))
    try {
      const result = await readJson<{ ok: boolean; detail: string }>(await apiFetch(`${base}/${box.id}/check`, { cache: "no-store" }), "Kontrolli dështoi.")
      setChecks((c) => ({ ...c, [box.id]: result }))
    } catch (e) {
      setChecks((c) => ({ ...c, [box.id]: { ok: false, detail: (e as Error).message } }))
    }
  }

  if (permissions === null) {
    return <div className="flex items-center gap-2 p-6 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Duke ngarkuar…</div>
  }
  if (!permissions.can_manage) {
    return <p className="p-6 text-sm text-muted-foreground">Qasjen në email-at e përbashkët e menaxhojnë vetëm pronarët dhe menaxherët që ata caktojnë.</p>
  }

  return (
    <div className="space-y-4">
    <Card>
      <CardHeader className="flex flex-row items-start justify-between gap-4">
        <div>
          <CardTitle>Qasja në email-at e përbashkët</CardTitle>
          <CardDescription>
            Zgjidh kush e hap secilin shared mailbox në PrimeFlow. Të tjerët nuk e shohin fare.
            Një mailbox i ri duhet të jetë shënuar më parë në Exchange me <code>CustomAttribute1 = PrimeFlow</code>.
          </CardDescription>
        </div>
        <div className="flex shrink-0 gap-2">
          <Button variant="outline" onClick={() => setBulkAdding(true)}><ListPlus className="size-4" /> Shto disa njëherësh</Button>
          <Button onClick={() => setAdding(true)}><Plus className="size-4" /> Shto mailbox</Button>
        </div>
      </CardHeader>
      <CardContent>
        {mailboxes === null ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground"><Loader2 className="size-4 animate-spin" /> Duke ngarkuar…</div>
        ) : mailboxes.length === 0 ? (
          <p className="text-sm text-muted-foreground">Ende nuk ka asnjë mailbox. Shto p.sh. nlp@primexeu.com.</p>
        ) : (
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Mailbox</TableHead>
                <TableHead>Kush ka qasje</TableHead>
                <TableHead>Lidhja</TableHead>
                <TableHead className="text-right">Veprime</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {mailboxes.map((box) => {
                const status = checks[box.id]
                return (
                  <TableRow key={box.id} className={box.is_active ? "" : "opacity-60"}>
                    <TableCell>
                      <div className="font-medium">{box.display_name}</div>
                      <div className="text-xs text-muted-foreground">{box.email}</div>
                      {!box.is_active && <Badge variant="secondary" className="mt-1">Joaktiv</Badge>}
                    </TableCell>
                    <TableCell>
                      {box.members.length === 0 ? (
                        <span className="text-sm text-muted-foreground">Askush</span>
                      ) : (
                        <div className="flex flex-wrap gap-1">
                          {box.members.map((m) => (
                            <Badge key={m.user_id} variant={m.is_approver ? "secondary" : "outline"} title={m.email}>
                              {m.full_name} · {m.is_approver ? "përgjegjës" : SEND_LABEL[m.send_mode].toLowerCase()}
                            </Badge>
                          ))}
                        </div>
                      )}
                    </TableCell>
                    <TableCell>
                      {status === "loading" ? (
                        <Loader2 className="size-4 animate-spin text-muted-foreground" />
                      ) : status ? (
                        <span className={`flex items-center gap-1 text-xs ${status.ok ? "text-green-600" : "text-destructive"}`}>
                          {status.ok ? <CheckCircle2 className="size-4" /> : <XCircle className="size-4" />} {status.detail}
                        </span>
                      ) : (
                        <Button size="sm" variant="ghost" onClick={() => void check(box)}>Kontrollo</Button>
                      )}
                    </TableCell>
                    <TableCell className="space-x-1 text-right whitespace-nowrap">
                      <Button size="sm" variant="outline" onClick={() => setEditing(box)}><Users className="size-4" /> Qasja</Button>
                      <Button size="sm" variant="ghost" onClick={() => void toggleActive(box)}>{box.is_active ? "Çaktivizo" : "Aktivizo"}</Button>
                      <Button size="icon-sm" variant="ghost" aria-label="Hiq" onClick={() => void remove(box)}><Trash2 className="size-4" /></Button>
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        )}
      </CardContent>

      {adding && (
        <AddMailboxDialog
          onClose={() => setAdding(false)}
          onAdded={(box) => {
            setAdding(false)
            setMailboxes((prev) => [...(prev ?? []), box].sort((a, b) => a.display_name.localeCompare(b.display_name)))
            setEditing(box)
          }}
        />
      )}
      {bulkAdding && (
        <BulkAddDialog
          onClose={() => setBulkAdding(false)}
          onDone={() => void load()}
        />
      )}
      {editing && (
        <MembersDialog
          mailbox={editing}
          users={users}
          onClose={() => setEditing(null)}
          onSaved={(box) => {
            replace(box)
            setEditing(null)
          }}
        />
      )}
    </Card>
    <Managers isOwner={permissions.is_owner} users={users} />
    </div>
  )
}

type Permissions = { can_manage: boolean; is_owner: boolean }
type Manager = { user_id: string; full_name: string; email: string; is_owner: boolean }

// Owners (SHARED_MAIL_OWNERS on the server) always manage access and choose who else may.
function Managers({ isOwner, users }: { isOwner: boolean; users: UserLookup[] }) {
  const { apiFetch } = useAuth()
  const [managers, setManagers] = React.useState<Manager[] | null>(null)
  const [choice, setChoice] = React.useState("")
  const [saving, setSaving] = React.useState(false)

  React.useEffect(() => {
    void apiFetch("/shared-mailboxes/admin/managers", { cache: "no-store" })
      .then((r) => readJson<Manager[]>(r, "Menaxherët nuk u ngarkuan."))
      .then(setManagers)
      .catch((e: Error) => toast.error(e.message))
  }, [apiFetch])

  async function save(ids: string[]) {
    setSaving(true)
    try {
      setManagers(await readJson<Manager[]>(await apiFetch("/shared-mailboxes/admin/managers", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(ids),
      }), "Menaxherët nuk u ruajtën."))
      setChoice("")
    } catch (e) {
      toast.error((e as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const added = managers?.filter((m) => !m.is_owner).map((m) => m.user_id) ?? []
  const candidates = users.filter((u) => u.is_active && !managers?.some((m) => m.user_id === u.id))

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2"><ShieldCheck className="size-5" /> Kush menaxhon qasjen</CardTitle>
        <CardDescription>
          Pronarët dhe menaxherët shtojnë mailbox-a dhe zgjedhin kush ka qasje në secilin. Vetëm pronarët shtojnë ose heqin menaxherë.
        </CardDescription>
      </CardHeader>
      <CardContent className="space-y-3">
        {managers === null ? (
          <Loader2 className="size-4 animate-spin text-muted-foreground" />
        ) : (
          <div className="flex flex-wrap gap-2">
            {managers.map((m) => (
              <Badge key={m.user_id} variant={m.is_owner ? "default" : "outline"} className="gap-1 py-1" title={m.email}>
                {m.full_name} · {m.is_owner ? "pronar" : "menaxher"}
                {isOwner && !m.is_owner && (
                  <button
                    type="button"
                    aria-label={`Hiq ${m.full_name}`}
                    disabled={saving}
                    className="ml-1 rounded hover:bg-black/10"
                    onClick={() => void save(added.filter((id) => id !== m.user_id))}
                  >
                    <XCircle className="size-3.5" />
                  </button>
                )}
              </Badge>
            ))}
          </div>
        )}
        {isOwner && (
          <div className="flex items-center gap-2">
            <Select value={choice} onValueChange={setChoice}>
              <SelectTrigger className="w-72"><SelectValue placeholder="Zgjidh personin…" /></SelectTrigger>
              <SelectContent>
                {candidates.map((u) => (
                  <SelectItem key={u.id} value={u.id}>{u.full_name || u.email}</SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button variant="outline" disabled={!choice || saving} onClick={() => void save([...added, choice])}>
              {saving ? <Loader2 className="size-4 animate-spin" /> : <Plus className="size-4" />} Shto menaxher
            </Button>
          </div>
        )}
      </CardContent>
    </Card>
  )
}

function AddMailboxDialog({ onClose, onAdded }: { onClose: () => void; onAdded: (box: Mailbox) => void }) {
  const { apiFetch } = useAuth()
  const [email, setEmail] = React.useState("")
  const [name, setName] = React.useState("")
  const [saving, setSaving] = React.useState(false)

  async function submit(e: React.FormEvent) {
    e.preventDefault()
    setSaving(true)
    try {
      onAdded(await readJson<Mailbox>(await apiFetch(base, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email: email.trim(), display_name: name.trim() || email.split("@")[0].toUpperCase() }),
      }), "Mailbox-i nuk u shtua."))
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Shto shared mailbox</DialogTitle>
          <DialogDescription>PrimeFlow kontrollon menjëherë që Microsoft 365 e lejon këtë mailbox.</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-3">
          <div className="space-y-1">
            <Label htmlFor="smb-email">Adresa</Label>
            <Input id="smb-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} placeholder="nlp@primexeu.com" required autoFocus />
          </div>
          <div className="space-y-1">
            <Label htmlFor="smb-name">Emri në PrimeFlow</Label>
            <Input id="smb-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="NLP" maxLength={120} />
          </div>
          <div className="flex justify-end gap-2">
            <Button type="button" variant="ghost" onClick={onClose} disabled={saving}>Anulo</Button>
            <Button type="submit" disabled={saving}>{saving && <Loader2 className="size-4 animate-spin" />} Shto</Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function MembersDialog({ mailbox, users, onClose, onSaved }: {
  mailbox: Mailbox
  users: UserLookup[]
  onClose: () => void
  onSaved: (box: Mailbox) => void
}) {
  const { apiFetch } = useAuth()
  const [access, setAccess] = React.useState<Record<string, Access>>(() =>
    Object.fromEntries(mailbox.members.map((m) => [m.user_id, { send_mode: m.send_mode, is_approver: m.is_approver }])),
  )
  const [filter, setFilter] = React.useState("")
  const [saving, setSaving] = React.useState(false)

  const shown = users.filter((u) => {
    const q = filter.trim().toLowerCase()
    return !q || (u.full_name || "").toLowerCase().includes(q) || u.email.toLowerCase().includes(q)
  })
  // Members first, so it is clear at a glance who already has access.
  shown.sort((a, b) => Number(Boolean(access[b.id])) - Number(Boolean(access[a.id])))

  function setUser(id: string, value: Access | null) {
    setAccess((prev) => {
      const next = { ...prev }
      if (value) next[id] = value
      else delete next[id]
      return next
    })
  }
  const values = Object.values(access)
  const missingApprover = values.some((v) => v.send_mode === "approval" && !v.is_approver) && !values.some((v) => v.is_approver)

  async function save() {
    setSaving(true)
    try {
      onSaved(await readJson<Mailbox>(await apiFetch(`${base}/${mailbox.id}/members`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(Object.entries(access).map(([user_id, v]) => ({ user_id, ...v }))),
      }), "Qasja nuk u ruajt."))
      toast.success("Qasja u ruajt.")
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Qasja në {mailbox.display_name}</DialogTitle>
          <DialogDescription>{mailbox.email} · {Object.keys(access).length} persona me qasje</DialogDescription>
        </DialogHeader>
        <Input value={filter} onChange={(e) => setFilter(e.target.value)} placeholder="Kërko personin…" />
        <div className="max-h-[50vh] overflow-y-auto rounded-md border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Personi</TableHead>
                <TableHead className="w-20 text-center">Qasje</TableHead>
                <TableHead className="w-40">Dërgimi</TableHead>
                <TableHead className="w-24 text-center">Aprovon</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {shown.map((u) => {
                const current = access[u.id]
                return (
                  <TableRow key={u.id}>
                    <TableCell>
                      <div className="text-sm">{u.full_name || u.email}</div>
                      <div className="text-xs text-muted-foreground">{u.email}</div>
                    </TableCell>
                    <TableCell className="text-center">
                      <Checkbox
                        aria-label={`Qasje për ${u.full_name || u.email}`}
                        checked={Boolean(current)}
                        onCheckedChange={(v) => setUser(u.id, v === true ? { send_mode: "approval", is_approver: false } : null)}
                      />
                    </TableCell>
                    <TableCell>
                      {current?.is_approver ? (
                        <span className="text-sm text-muted-foreground">Direkt (përgjegjës)</span>
                      ) : (
                        <Select
                          value={current?.send_mode ?? "none"}
                          disabled={!current}
                          onValueChange={(v) => setUser(u.id, { send_mode: v as SendMode, is_approver: false })}
                        >
                          <SelectTrigger className="h-8 w-36" aria-label={`Dërgimi për ${u.full_name || u.email}`}><SelectValue /></SelectTrigger>
                          <SelectContent>
                            {(Object.keys(SEND_LABEL) as SendMode[]).map((mode) => (
                              <SelectItem key={mode} value={mode}>{SEND_LABEL[mode]}</SelectItem>
                            ))}
                          </SelectContent>
                        </Select>
                      )}
                    </TableCell>
                    <TableCell className="text-center">
                      <Checkbox
                        aria-label={`Aprovon për ${u.full_name || u.email}`}
                        disabled={!current}
                        checked={Boolean(current?.is_approver)}
                        onCheckedChange={(v) =>
                          setUser(u.id, { send_mode: v === true ? "direct" : current?.send_mode ?? "approval", is_approver: v === true })
                        }
                      />
                    </TableCell>
                  </TableRow>
                )
              })}
            </TableBody>
          </Table>
        </div>
        <ul className="space-y-0.5 text-xs text-muted-foreground">
          <li><strong>Qasje:</strong> e sheh këtë mailbox dhe lexon email-at.</li>
          <li><strong>Me aprovim:</strong> shkruan, përgjigjet ose përcjell, por email-i dërgohet vetëm pasi ta aprovojë një përgjegjës.</li>
          <li><strong>Direkt:</strong> dërgon menjëherë. <strong>Aprovon:</strong> është përgjegjës, aprovon ose refuzon email-at e të tjerëve dhe dërgon vetë direkt.</li>
        </ul>
        {missingApprover && <p className="text-sm text-destructive">Shëno të paktën një person si “Aprovon”, përndryshe email-at “Me aprovim” nuk dërgohen dot.</p>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose} disabled={saving}>Anulo</Button>
          <Button onClick={() => void save()} disabled={saving || missingApprover}>{saving && <Loader2 className="size-4 animate-spin" />} Ruaj</Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}

type BulkResult = { email: string; status: "added" | "exists" | "error"; detail: string | null }

const EMAIL_RE = /^[^@\s,;<>"]+@[^@\s,;<>"]+\.[^@\s,;<>"]+$/

// Accepts one mailbox per line: an address alone, "address, name", or the CSV the Exchange script writes.
function parseMailboxes(text: string) {
  const found = new Map<string, { email: string; display_name: string | null }>()
  for (const line of text.split(/\r?\n/)) {
    const cells = line.split(/[,;\t]/).map((c) => c.trim().replace(/^"|"$/g, "").trim()).filter(Boolean)
    const email = cells.find((c) => EMAIL_RE.test(c))
    if (!email) continue
    const name = cells.find((c) => c !== email) ?? null
    found.set(email.toLowerCase(), { email: email.toLowerCase(), display_name: name })
  }
  return [...found.values()]
}

const RESULT_LABEL: Record<BulkResult["status"], string> = { added: "U shtua", exists: "Ishte shtuar", error: "Nuk u shtua" }

function BulkAddDialog({ onClose, onDone }: { onClose: () => void; onDone: () => void }) {
  const { apiFetch } = useAuth()
  const [text, setText] = React.useState("")
  const [saving, setSaving] = React.useState(false)
  const [results, setResults] = React.useState<BulkResult[] | null>(null)
  const parsed = React.useMemo(() => parseMailboxes(text), [text])

  async function readFile(file: File) {
    setText(await file.text())
  }

  async function submit() {
    setSaving(true)
    try {
      const data = await readJson<BulkResult[]>(await apiFetch(`${base}/bulk`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(parsed),
      }), "Mailbox-at nuk u shtuan.")
      setResults(data)
      onDone()
    } catch (err) {
      toast.error((err as Error).message)
    } finally {
      setSaving(false)
    }
  }

  const added = results?.filter((r) => r.status === "added").length ?? 0

  return (
    <Dialog open onOpenChange={(open) => !open && !saving && onClose()}>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Shto disa mailbox-a njëherësh</DialogTitle>
          <DialogDescription>
            Ngjit listën (një adresë në rresht, ose “adresa, emri”) ose zgjidh CSV-në që nxjerr skripti
            <code className="mx-1">deploy/m365-shared-mailboxes-for-primeflow.ps1</code>
            për të gjitha shared mailbox-at e development@primexeu.com.
          </DialogDescription>
        </DialogHeader>
        {results === null ? (
          <>
            <Textarea
              value={text}
              onChange={(e) => setText(e.target.value)}
              rows={10}
              placeholder={"nlp@primexeu.com, NLP\nstd@primexeu.com, STD\nfrg@primexeu.com"}
              className="font-mono text-xs"
              autoFocus
            />
            <div className="flex items-center gap-3">
              <Input type="file" accept=".csv,.txt" className="max-w-xs" onChange={(e) => e.target.files?.[0] && void readFile(e.target.files[0])} />
              <span className="text-sm text-muted-foreground">{parsed.length} adresa të gjetura</span>
            </div>
            <p className="text-xs text-muted-foreground">
              PrimeFlow kontrollon secilin te Microsoft 365. Ata që nuk janë shënuar me <code>CustomAttribute1 = PrimeFlow</code> nuk shtohen.
            </p>
            <div className="flex justify-end gap-2">
              <Button variant="ghost" onClick={onClose} disabled={saving}>Anulo</Button>
              <Button onClick={() => void submit()} disabled={saving || parsed.length === 0}>
                {saving && <Loader2 className="size-4 animate-spin" />} Shto {parsed.length || ""}
              </Button>
            </div>
          </>
        ) : (
          <>
            <p className="text-sm">
              U shtuan <strong>{added}</strong> nga {results.length}. Tani hap <strong>Qasja</strong> te secili për të zgjedhur personat.
            </p>
            <div className="max-h-[50vh] overflow-y-auto rounded-md border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Mailbox</TableHead>
                    <TableHead>Rezultati</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {results.map((r) => (
                    <TableRow key={r.email}>
                      <TableCell className="text-sm">{r.email}</TableCell>
                      <TableCell>
                        <span className={`flex items-center gap-1 text-xs ${r.status === "error" ? "text-destructive" : r.status === "added" ? "text-green-600" : "text-muted-foreground"}`}>
                          {r.status === "error" ? <XCircle className="size-4" /> : <CheckCircle2 className="size-4" />}
                          {RESULT_LABEL[r.status]}{r.detail ? `: ${r.detail}` : ""}
                        </span>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
            <div className="flex justify-end">
              <Button onClick={onClose}>Mbyll</Button>
            </div>
          </>
        )}
      </DialogContent>
    </Dialog>
  )
}
