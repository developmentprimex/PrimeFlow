// Knowledge document types and IDs. An ID reads LEVEL-TYPE-NNN, e.g. PX-DEF-003 or GD-CHK-012:
// the Knowledge service gives the number at approval, per level and type, and an update keeps it.
// Each type has its own folder in PX, every project and every department.

export const DOC_TYPES = [
  { code: "DEF", name: "Definim", hint: "Çfarë është diçka dhe si funksionon", folder: "01_DEFINIME" },
  { code: "RR", name: "Rregullore", hint: "Rregull që duhet zbatuar patjetër", folder: "02_RREGULLORE" },
  { code: "CHK", name: "Checklistë", hint: "Si punohet një detyrë hap pas hapi, edhe KO1/KO2", folder: "03_CHECKLISTA" },
  { code: "TRJ", name: "Trajnim", hint: "Material për mësim", folder: "04_TRAJNIME" },
  { code: "PRM", name: "Prompt", hint: "Prompt për AI", folder: "05_PROMPTS" },
  { code: "TPL", name: "Template", hint: "Model bazë për t'u plotësuar", folder: "06_TEMPLATES" },
  { code: "BRM", name: "Burim", hint: "Material reference: lexohet e citohet, por nuk është rregull", folder: "07_BURIME" },
] as const

export type DocTypeCode = (typeof DOC_TYPES)[number]["code"]

export function docType(code: unknown) {
  return DOC_TYPES.find((type) => type.code === code)
}

/** Knowledge units kept under 07_DEPARTMENTS in Files; every other unit is a project. */
const DEPARTMENTS = new Set(["GD", "PCM", "ZHV"])

/** Where an approved document of this type is kept: 00_PX_BASICS/01_DEFINIME, 02_PROJECTS/MST/03_CHECKLISTA, ... */
export function knowledgeFolder(project: string, code?: string | null): string {
  const unit = project === "PX_GLOBAL" ? "00_PX_BASICS" : `${DEPARTMENTS.has(project) ? "07_DEPARTMENTS" : "02_PROJECTS"}/${project}`
  const folder = docType(code)?.folder
  return folder ? `${unit}/${folder}` : unit
}

/** "RR: BARAZIMI I DETYRAVE" — the code first, the title in capitals. */
export function knowledgeTitle(title: string, code?: string | null): string {
  const text = title.split(/\s+/).filter(Boolean).join(" ").toLocaleUpperCase("sq")
  return docType(code) ? `${code}: ${text}` : text
}

/** Order for lists: by ID (level, type, number), documents without an ID last. */
export function compareKnowledgeIds(a?: string | null, b?: string | null): number {
  if (!a || !b) return a ? -1 : b ? 1 : 0
  return a.localeCompare(b, "en", { numeric: true })
}
