import assert from "node:assert/strict"
import { test } from "node:test"
import { readFileSync } from "node:fs"
import vm from "node:vm"
import ts from "typescript"

function load() {
  const module = { exports: {} }
  const source = readFileSync(new URL("../src/lib/text-diff.ts", import.meta.url), "utf8")
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2022 } })
  vm.runInNewContext(outputText, { module, exports: module.exports, Uint32Array })
  return module.exports
}

const lib = load()
const plain = (value) => JSON.parse(JSON.stringify(value))
const diffLines = (...args) => plain(lib.diffLines(...args))
const diffWords = (...args) => plain(lib.diffWords(...args))
const visibleRows = (...args) => plain(lib.visibleRows(...args))
const kinds = (summary) => summary.rows.map((row) => row.kind).join(",")

test("identical texts have only unchanged rows", () => {
  const result = diffLines("a\nb\n", "a\nb")
  assert.equal(kinds(result), "same,same")
  assert.deepEqual([result.added, result.removed, result.changed], [0, 0, 0])
})

test("an edited line pairs old and new side by side, keeping line numbers", () => {
  const result = diffLines("Titulli\nNgjyra: e kuqe\nFund", "Titulli\nNgjyra: blu\nFund")
  assert.equal(kinds(result), "same,changed,same")
  const changed = result.rows[1]
  assert.deepEqual([changed.left, changed.right, changed.leftNo, changed.rightNo], ["Ngjyra: e kuqe", "Ngjyra: blu", 2, 2])
  assert.equal(result.changed, 1)
})

test("added and removed lines are counted and placed on their own side", () => {
  const result = diffLines("a\nb\nc", "a\nc\nd\ne")
  assert.equal(kinds(result), "same,removed,same,added,added")
  assert.deepEqual([result.added, result.removed], [2, 1])
  assert.equal(result.rows[3].rightNo, 3)
})

test("a new document shows every line as added", () => {
  const result = diffLines("", "x\ny")
  assert.equal(result.added, 2)
})

test("word marks show only the changed words", () => {
  const { left, right } = diffWords("Ngjyra kryesore: e kuqe", "Ngjyra kryesore: blu")
  assert.deepEqual(left.filter((part) => part.changed).map((part) => part.text.trim()).join(" "), "e kuqe")
  assert.deepEqual(right.filter((part) => part.changed).map((part) => part.text.trim()).join(" "), "blu")
  assert.equal(left.map((part) => part.text).join(""), "Ngjyra kryesore: e kuqe")
})

test("folding keeps two lines of context around each change", () => {
  const before = Array.from({ length: 20 }, (_, index) => `rreshti ${index}`).join("\n")
  const after = before.replace("rreshti 10", "rreshti 10 i ri")
  const shown = visibleRows(diffLines(before, after).rows)
  assert.deepEqual(shown.map((value, index) => value ? index : -1).filter((index) => index >= 0), [8, 9, 10, 11, 12])
})
