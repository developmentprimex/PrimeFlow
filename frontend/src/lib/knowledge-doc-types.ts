// Knowledge document types and IDs. An ID reads LEVEL-TYPE-NNN, e.g. GA-RR-001 or PX-DEF-003:
// the Knowledge service gives the number at approval, per level and type, and an update keeps it.

export const DOC_TYPES = [
  { code: "DEF", name: "Definim", hint: "Çfarë është diçka dhe si funksionon" },
  { code: "RR", name: "Rregullore", hint: "Rregull që duhet zbatuar patjetër" },
  { code: "UDH", name: "Udhëzues", hint: "Hapat e një pune" },
  { code: "CHK", name: "Checklistë", hint: "Pika që kontrollohen një nga një" },
  { code: "TRJ", name: "Trajnim", hint: "Material për mësim" },
  { code: "PRM", name: "Prompt", hint: "Prompt për AI" },
] as const

export type DocTypeCode = (typeof DOC_TYPES)[number]["code"]

export function docType(code: unknown) {
  return DOC_TYPES.find((type) => type.code === code)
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
