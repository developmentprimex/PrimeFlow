"use client"

import { useCallback, useEffect, useState } from "react"

import type { UserLookup } from "@/lib/types"
import { useVisibleRefresh } from "@/lib/use-visible-refresh"

export function useActiveDepartmentUsers(apiFetch: (path: string, init?: RequestInit) => Promise<Response>) {
  const [users, setUsers] = useState<UserLookup[]>([])
  const refresh = useCallback(async () => {
    const response = await apiFetch("/users/lookup", { cache: "no-store" })
    if (!response.ok) return
    const roster = (await response.json()) as UserLookup[]
    setUsers(roster.filter((user) => user.is_active))
  }, [apiFetch])

  useEffect(() => {
    void refresh().catch((error) => console.error("Failed to load active users:", error))
  }, [refresh])

  useVisibleRefresh(refresh)
  return users
}
