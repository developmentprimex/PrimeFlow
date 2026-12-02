import { Suspense } from "react"
import { KnowledgeWorkspace } from "@/components/knowledge/knowledge-workspace"

export default function KnowledgeIndexPage() {
  return <Suspense fallback={<p role="status">Po ngarkohet Knowledge PX…</p>}><KnowledgeWorkspace /></Suspense>
}
