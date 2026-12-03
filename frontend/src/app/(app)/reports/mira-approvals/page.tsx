import { redirect } from "next/navigation"

export default async function MiraApprovalsPage({ searchParams }: {
  searchParams: Promise<{ date?: string }>
}) {
  const { date } = await searchParams
  const params = new URLSearchParams({ tab: "propozimet" })
  if (date) params.set("date", date)
  redirect(`/mira?${params}`)
}
