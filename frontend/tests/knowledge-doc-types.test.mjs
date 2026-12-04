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

test("the six types have short codes and Albanian names", () => {
  assert.deepEqual(lib.DOC_TYPES.map((type) => type.code).join(","), "DEF,RR,UDH,CHK,TRJ,PRM")
  assert.equal(lib.docType("RR").name, "Rregullore")
  assert.equal(lib.docType("XYZ"), undefined)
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
