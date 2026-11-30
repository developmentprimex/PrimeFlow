"use client"

import DepartmentKanban from "./department-kanban"
import { Suspense } from "react"
import { useSearchParams } from "next/navigation"

function FinanceTasks() {
  const params = useSearchParams()
  return <DepartmentKanban mine={params.get("view") === "mine"} />
}

export default function FinanceDepartmentPage() {
  return <Suspense><FinanceTasks /></Suspense>
}
