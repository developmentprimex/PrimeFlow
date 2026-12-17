"use client"

import { ChevronDown } from "lucide-react"
import { Button } from "@/components/ui/button"
import {
  DropdownMenu, DropdownMenuCheckboxItem, DropdownMenuContent,
  DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"

type Person = { id: string; full_name?: string | null; username?: string | null }

export function DepartmentUserFilter({ people, selectedIds, onChange }: {
  people: Person[]
  selectedIds: string[]
  onChange: (ids: string[]) => void
}) {
  const selected = new Set(selectedIds)
  const personLabel = (person: Person) => person.full_name || person.username || "-"
  const names = people.filter((person) => selected.has(person.id)).map(personLabel)
  const label = names.length > 1 ? `${names.length} selected` : names[0] || "All users"

  return <DropdownMenu>
    <DropdownMenuTrigger asChild>
      <Button type="button" variant="outline" aria-label={`Filter by person: ${label}`} title={names.join(", ") || undefined}
        className="h-8 w-full justify-between rounded-xl border-slate-200 text-xs font-normal sm:h-9 sm:w-48 sm:text-sm">
        <span className="truncate">{label}</span>
        <ChevronDown aria-hidden="true" className="size-4 opacity-50" />
      </Button>
    </DropdownMenuTrigger>
    <DropdownMenuContent align="start" className="max-h-[var(--radix-dropdown-menu-content-available-height)] min-w-48 overflow-y-auto">
      <DropdownMenuCheckboxItem checked={!selected.size} onCheckedChange={() => onChange([])}
        onSelect={(event) => event.preventDefault()}>All users</DropdownMenuCheckboxItem>
      {people.length > 0 && <DropdownMenuSeparator />}
      {people.map((person) => <DropdownMenuCheckboxItem key={person.id} checked={selected.has(person.id)}
        onSelect={(event) => event.preventDefault()}
        onCheckedChange={(checked) => onChange(checked
          ? [...selectedIds, person.id]
          : selectedIds.filter((id) => id !== person.id))}>
        {personLabel(person)}
      </DropdownMenuCheckboxItem>)}
    </DropdownMenuContent>
  </DropdownMenu>
}
