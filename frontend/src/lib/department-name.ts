import type { Department } from "@/lib/types"

export function formatDepartmentName(name?: string | null) {
  if (!name) return ""
  return name === "Project Content Manager" ? "Product Content" : name
}

/** Compact lowercase tags for dense tables (e.g. dev, pcm, gds). */
export function departmentTableTag(department: Department | null | undefined): string {
  if (!department) return "—"
  const name = (department.name || "").toLowerCase()
  const code = (department.code || "").trim().toLowerCase()

  if (code === "dev" || name.includes("development") || name.includes("zhvillim")) return "dev"
  if (name.includes("graphic") && name.includes("design")) return "gds"
  if (
    name.includes("project content") ||
    (name.includes("product") && name.includes("content"))
  ) {
    return "pcm"
  }

  if (code && code.length <= 4 && /^[a-z0-9]+$/i.test(code)) return code.toLowerCase()
  return (department.name || "?").slice(0, 3).toLowerCase()
}

/** Department abbreviations used in Realization's DEP column. */
export function realizationDepartmentTag(department: { name?: string | null; code?: string | null } | null | undefined): string {
  if (!department) return "—"
  const name = (department.name || "").toLowerCase()
  const code = (department.code || "").trim().toUpperCase()
  if (code === "DEV" || name.includes("development") || name.includes("zhvillim")) return "DEV"
  if (["GD", "GDS"].includes(code) || (name.includes("graphic") && name.includes("design"))) return "GD"
  if (code === "PCM" || name.includes("project content") || (name.includes("product") && name.includes("content"))) return "PCM"
  return code || (department.name || "—").slice(0, 3).toUpperCase()
}

export function compareDepartments(
  first: Parameters<typeof realizationDepartmentTag>[0],
  second: Parameters<typeof realizationDepartmentTag>[0]
) {
  return departmentRank(first) - departmentRank(second) || (first?.name || "").localeCompare(second?.name || "")
}

const departmentRanks = new Map<string, number>([
  ["DEV", 0], ["DEVELOPMENT", 0], ["ZHV", 0], ["ZHVILLIM", 0],
  ["GD", 1], ["GDS", 1], ["DSG", 1], ["GRAPHIC DESIGN", 1], ["DIZAJN", 1],
  ["PCM", 2], ["PRODUCT CONTENT", 2], ["PROJECT CONTENT", 2],
  ["PRODUCT CONTENT MANAGER", 2], ["PROJECT CONTENT MANAGER", 2],
  ["GA", 3], ["FIN", 4], ["FINANCE", 4],
])

export const OTHER_DEPARTMENT_RANK = 5

export function departmentRank(department: Parameters<typeof realizationDepartmentTag>[0]) {
  const code = department?.code?.trim().toUpperCase() ?? ""
  const name = department?.name?.trim().toUpperCase() ?? ""
  return departmentRanks.get(code) ?? departmentRanks.get(name) ??
    departmentRanks.get(realizationDepartmentTag(department)) ?? OTHER_DEPARTMENT_RANK
}
