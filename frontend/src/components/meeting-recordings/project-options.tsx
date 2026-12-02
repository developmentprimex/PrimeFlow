import type { Department, Project } from "@/lib/types"
import { compareDepartments } from "@/lib/department-name"

export function RecordingProjectOptions({ projects, departments }: {
  projects: Project[]
  departments: Department[]
}) {
  const byId = new Map(departments.map(department => [department.id, department]))
  const groups = new Map<string, Project[]>()
  for (const project of projects) {
    const department = project.department_id || ""
    const group = groups.get(department) || []
    group.push(project)
    groups.set(department, group)
  }
  const label = (id: string) => id ? byId.get(id)?.name || "Departament tjetër" : "Pa departament"
  const title = (project: Project) => project.display_title || project.title || project.name || project.id
  return <>{[...groups].sort(([a], [b]) => {
    return Number(!a) - Number(!b) || compareDepartments(byId.get(a), byId.get(b))
  }).map(([id, items]) => <optgroup key={id} label={label(id)}>
    {[...items].sort((a, b) => title(a).localeCompare(title(b), "sq", { numeric: true }))
      .map(project => <option key={project.id} value={project.id}>{title(project)}</option>)}
  </optgroup>)}</>
}
