"use client"

import { useCallback, useEffect, useState } from "react"

import { Button } from "@/components/ui/button"
import { useAuth } from "@/lib/auth"
import { StaffBalances, type Employee } from "../annual-leave-requests/balances"

export default function AnnualLeaveBalancesPage() {
  const { user, apiFetch } = useAuth()
  const [staff, setStaff] = useState<Employee[] | null>(null)
  const [error, setError] = useState("")
  const [forbidden, setForbidden] = useState(false)

  const load = useCallback(async (signal?: AbortSignal) => {
    setError("")
    try {
      const response = await apiFetch("/annual-leave-requests/balances", { signal, cache: "no-store" })
      if (signal?.aborted) return
      if (response.status === 403) {
        setStaff(null)
        setForbidden(true)
        return
      }
      if (!response.ok) throw new Error("Bilancet nuk u ngarkuan.")
      const data: Employee[] = await response.json()
      if (!signal?.aborted) setStaff(data)
    } catch {
      if (!signal?.aborted) setError("Bilancet nuk u ngarkuan.")
    }
  }, [apiFetch])

  useEffect(() => {
    const controller = new AbortController()
    if (user?.id) void load(controller.signal)
    return () => controller.abort()
  }, [load, user?.id])

  return (
    <section aria-labelledby="staff-leave-heading" className="min-w-0 space-y-6 p-4 md:p-6">
      <h1 id="staff-leave-heading" className="text-2xl font-semibold tracking-tight">Pushimi vjetor i stafit</h1>
      {forbidden && <p role="alert" className="text-sm">Nuk ke qasje te pushimi vjetor i stafit.</p>}
      {error && (
        <div role="alert" className="flex flex-wrap items-center gap-3 text-sm">
          <p>{error}</p>
          <Button size="sm" variant="outline" onClick={() => void load()}>Provo sërish</Button>
        </div>
      )}
      {!staff && !error && !forbidden && <p role="status" className="text-sm text-muted-foreground">Duke ngarkuar…</p>}
      {staff && <StaffBalances staff={staff} reload={load} />}
    </section>
  )
}
