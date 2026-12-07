import assert from "node:assert/strict"
import { test } from "node:test"
import { readFileSync } from "node:fs"
import vm from "node:vm"
import ts from "typescript"

function load() {
  const module = { exports: {} }
  const source = readFileSync(new URL("../src/lib/knowledge-document.ts", import.meta.url), "utf8")
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } })
  vm.runInNewContext(outputText, { module, exports: module.exports })
  return module.exports
}

const { splitDocumentDetails, detailParts } = load()

test("detail lines under the title move below the text", () => {
  const content = "# Skedarët RAR nuk lejohen\n\n**Lloji i dokumentit:** RR · Rregullore\n**Burimi:** Shënim nga Raport BZ\n"
    + "**Data:** 04.12.2026, 20:54\n\n## Përmbajtja\n\nSkedarët RAR nuk lejohen.\n"
  const { text, details } = splitDocumentDetails(content)
  assert.equal(text, "# Skedarët RAR nuk lejohen\n\n## Përmbajtja\n\nSkedarët RAR nuk lejohen.\n")
  assert.deepEqual([...details], ["**Lloji i dokumentit:** RR · Rregullore", "**Burimi:** Shënim nga Raport BZ", "**Data:** 04.12.2026, 20:54"])
  assert.deepEqual({ ...detailParts(details[1]) }, { label: "Burimi", value: "Shënim nga Raport BZ" })
})

test("listed detail lines are recognised and text without details stays as it is", () => {
  const { text, details } = splitDocumentDetails("# GA njohuri\n\n- **Lloji:** Njohuri e re\n- **Për:** Ngjyrë\n\nTeksti.\n")
  assert.equal(text, "# GA njohuri\n\nTeksti.\n")
  assert.deepEqual([...details], ["**Lloji:** Njohuri e re", "**Për:** Ngjyrë"])
  const plain = "# Titulli\n\nTeksti me **Bold:** në mes.\n"
  assert.equal(splitDocumentDetails(plain).text, plain)
  assert.equal(splitDocumentDetails(plain).details.length, 0)
})
