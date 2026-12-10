"use client"

import { useState } from "react"
import { ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { DropdownMenu, DropdownMenuContent, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { personInitials } from "@/lib/person-initials"
import type { UserLookup } from "@/lib/types"

export function pxJavUserName(user: UserLookup) {
  return user.full_name || user.username || user.email
}

export function PxJavUserPicker({ users, selected, onChange, label, disabled, legacyText, placeholder = "—" }: {
  users: UserLookup[]
  selected: string[]
  onChange: (ids: string[]) => void
  label: string
  disabled?: boolean
  legacyText?: string | null
  placeholder?: string
}) {
  const [open, setOpen] = useState(false)
  const [search, setSearch] = useState("")
  const query = search.trim().toLowerCase()
  const names = selected.flatMap((id) => {
    const user = users.find((entry) => entry.id === id)
    return user ? [pxJavUserName(user)] : []
  })
  const shown = users.filter((user) => (user.is_active || selected.includes(user.id))
    && [user.full_name, user.username, user.email, personInitials(pxJavUserName(user))]
      .some((value) => value?.toLowerCase().includes(query)))
  return (
    <DropdownMenu open={open} onOpenChange={(value) => { setOpen(value); if (!value) setSearch("") }}>
      <DropdownMenuTrigger asChild>
        <Button type="button" size="sm" variant="ghost" disabled={disabled} aria-label={label}
          title={names.join(", ") || legacyText || label}
          className="h-auto min-h-6 w-full justify-between gap-1 px-1.5 py-0.5 text-[11px]">
          <span className="flex min-w-0 flex-wrap gap-1">
            {names.length ? names.map((name, index) => (
              <span key={index} className="rounded bg-muted px-1 font-semibold" title={name}>{personInitials(name)}</span>
            )) : <span className="truncate">{legacyText || placeholder}</span>}
          </span>
          <ChevronDown className="size-3 shrink-0" aria-hidden="true" />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" aria-label={label} className="w-60 p-1.5"
        onCloseAutoFocus={(event) => { if (disabled) event.preventDefault() }}>
        <Input autoFocus placeholder="Kërko përdorues" aria-label="Kërko përdorues" value={search}
          onChange={(event) => setSearch(event.target.value)} onKeyDown={(event) => {
            if (event.key !== "Escape" && event.key !== "Tab") event.stopPropagation()
          }} className="mb-1 h-8" />
        <div className="max-h-64 overflow-y-auto">
          {shown.map((user) => {
            const name = pxJavUserName(user)
            const description = user.username && user.username !== name ? `${name} (${user.username})` : name
            return (
              <label key={user.id} title={description}
                className="flex min-h-8 cursor-pointer items-center gap-2 rounded px-2 py-1 hover:bg-muted">
                <Checkbox aria-label={description} checked={selected.includes(user.id)} disabled={disabled}
                  onCheckedChange={(checked) => onChange(checked === true
                    ? [...selected, user.id] : selected.filter((id) => id !== user.id))} />
                <span className="rounded bg-muted px-1 text-xs font-semibold">{personInitials(name)}</span>
              </label>
            )
          })}
          {!shown.length && <p className="px-2 py-1 text-xs text-muted-foreground">S’ka përdorues.</p>}
        </div>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
