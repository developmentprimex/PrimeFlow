"use client"

import { useEffect, useState } from "react"

import { useAuth } from "@/lib/auth"

export type KnowledgeIdItem = {
  knowledge_id: string
  doc_type: string
  type_name: string
  title: string
  display_title: string
  files_path: string
  project_id: string
  source_date: string | null
}

const key = (path: string) => path.toLocaleLowerCase("en")

/** Knowledge IDs by Files path (case-insensitive, as on the Windows share). Missing IDs are simply not shown. */
export function useKnowledgeIds(revision = 0) {
  const { apiFetch } = useAuth()
  const [ids, setIds] = useState<Map<string, KnowledgeIdItem>>(() => new Map())
  useEffect(() => {
    const controller = new AbortController()
    void apiFetch("/knowledge/proposals/ids", { cache: "no-store", signal: controller.signal })
      .then(async (response) => {
        if (!response.ok) return
        const body: { ids?: KnowledgeIdItem[] } = await response.json()
        if (!controller.signal.aborted && Array.isArray(body.ids)) {
          setIds(new Map(body.ids.map((item) => [key(item.files_path), item])))
        }
      })
      .catch(() => undefined)
    return () => controller.abort()
  }, [apiFetch, revision])
  return (path: string) => ids.get(key(path))
}
