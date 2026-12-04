import assert from "node:assert/strict"
import { test } from "node:test"
import { readFileSync } from "node:fs"
import vm from "node:vm"
import ts from "typescript"

function load() {
  const module = { exports: {} }
  const source = readFileSync(new URL("../src/lib/knowledge-doc-types.ts", import.meta.url), "utf8")
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } })
  vm.runInNewContext(outputText, { module, exports: module.exports })
  return module.exports
}

const lib = load()

test("the five types have short codes, Albanian names and their own folder", () => {
  assert.deepEqual(lib.DOC_TYPES.map((type) => type.code).join(","), "DEF,RR,CHK,TRJ,PRM")
  assert.deepEqual(lib.DOC_TYPES.map((type) => type.folder).join(","),
    "01_DEFINIME,02_RREGULLORE,03_CHECKLISTA,04_TRAJNIME,05_PROMPTS")
  assert.equal(lib.docType("RR").name, "Rregullore")
  assert.equal(lib.docType("UDH"), undefined)  // work steps are a checklist now
  assert.equal(lib.docType("XYZ"), undefined)
})

test("an approved document is kept in the folder of its type", () => {
  assert.equal(lib.knowledgeFolder("PX_GLOBAL", "DEF"), "00_PX_BASICS/01_DEFINIME")
  assert.equal(lib.knowledgeFolder("MST", "CHK"), "02_PROJECTS/MST/03_CHECKLISTA")
  assert.equal(lib.knowledgeFolder("GD", "PRM"), "07_DEPARTMENTS/GD/05_PROMPTS")
  assert.equal(lib.knowledgeFolder("MST", null), "02_PROJECTS/MST")
})

test("a name shows the code first and the title in capitals", () => {
  assert.equal(lib.knowledgeTitle("Barazimi i detyrave  kur GA është me Bordin", "RR"),
    "RR: BARAZIMI I DETYRAVE KUR GA ËSHTË ME BORDIN")
  assert.equal(lib.knowledgeTitle("Ngjyrat e detyrave", null), "NGJYRAT E DETYRAVE")
  assert.equal(lib.knowledgeTitle("Shkurtesat", "XYZ"), "SHKURTESAT")
})

test("IDs sort by level, type and number; documents without an ID come last", () => {
  const ids = ["PX-RR-010", null, "GA-RR-001", "PX-RR-002", "PX-DEF-001"]
  assert.deepEqual([...ids].sort(lib.compareKnowledgeIds), ["GA-RR-001", "PX-DEF-001", "PX-RR-002", "PX-RR-010", null])
})
