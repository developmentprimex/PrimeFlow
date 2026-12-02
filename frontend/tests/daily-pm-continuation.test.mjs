import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

const path = new URL("../src/components/daily-pm-continuation.tsx", import.meta.url)
const compiled = ts.transpileModule(readFileSync(path, "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText
const element = (type, props) => ({ type, props })
let values = []
let stateIndex = 0
const modules = {
  react: { useState: (value) => {
    const index = stateIndex++
    return [values[index] ?? value, (next) => { values[index] = next }]
  } },
  "react/jsx-runtime": { jsx: element, jsxs: element, Fragment: Symbol("Fragment") },
  "@/components/ui/button": { Button: "button" },
  "@/components/ui/textarea": { Textarea: "textarea" },
  "@/components/ui/dialog": Object.fromEntries(
    ["Dialog", "DialogContent", "DialogDescription", "DialogFooter", "DialogHeader", "DialogTitle"].map((name) => [name, name]),
  ),
}
const component = {}
new Function("require", "exports", compiled)((name) => modules[name], component)

test("only eligible rows offer the dropdown and the saved choice colors the whole cell", async () => {
  const saves = []
  const continuation = { choices: { eligible: "PO", declined: "JO", pending: null }, save: (...args) => { saves.push(args); return true } }
  const render = (taskId) => {
    stateIndex = 0
    return component.DailyPmContinuationCell({ taskId, title: "Detyra", continuation })
  }
  assert.equal(render("ineligible").props.children, "—")
  assert.equal(render(undefined).props.children, "—")

  assert.match(render("eligible").props.className, /bg-green-/)
  assert.match(render("declined").props.className, /bg-red-/)
  assert.doesNotMatch(render("pending").props.className, /bg-(green|red)-/)
  const select = (id) => render(id).props.children[1]
  assert.equal(select("eligible").type, "select")
  assert.equal(select("eligible").props.value, "PO")
  assert.equal(select("pending").props.value, "")
  await select("eligible").props.onChange({ currentTarget: { value: "PO" } })
  await select("eligible").props.onChange({ currentTarget: { value: "JO" } })
  assert.deepEqual(saves, [])
  const dialog = () => render("eligible").props.children[2]
  assert.equal(dialog().props.open, true)
  const form = () => dialog().props.children.props.children[1]
  form().props.onSubmit({ preventDefault() {} })
  assert.deepEqual(saves, [])
  form().props.children[0].props.onChange({ target: { value: " Arsyetim " } })
  form().props.onSubmit({ preventDefault() {} })
  await new Promise(setImmediate)
  assert.equal(dialog().props.open, false)
  await select("pending").props.onChange({ currentTarget: { value: "PO" } })
  assert.deepEqual(saves, [["eligible", "JO", "Arsyetim"], ["pending", "PO", undefined]])
})
