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
  "@/lib/daily-rlz-ui": { DAILY_RLZ_REASONS: [["PV", "PV"], ["OTHER", "Tjetër"]] },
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
  const control = (id) => {
    const element = render(id).props.children
    return element.type(element.props).props.children
  }
  const select = (id) => control(id)[1]
  assert.equal(select("eligible").type, "select")
  assert.equal(select("eligible").props.value, "PO")
  assert.equal(select("pending").props.value, "")
  await select("eligible").props.onChange({ currentTarget: { value: "PO" } })
  await select("eligible").props.onChange({ currentTarget: { value: "JO" } })
  assert.deepEqual(saves, [])
  const dialog = () => control("eligible")[2]
  assert.equal(dialog().props.open, true)
  const form = () => dialog().props.children.props.children[1]
  form().props.onSubmit({ preventDefault() {} })
  assert.deepEqual(saves, [])
  form().props.children[1].props.onChange({ target: { value: " Arsyetim " } })
  form().props.onSubmit({ preventDefault() {} })
  assert.deepEqual(saves, [])
  const reasonSelect = form().props.children[0].props.children[1]
  assert.equal(reasonSelect.props.required, true)
  reasonSelect.props.onChange({ target: { value: "OTHER" } })
  form().props.onSubmit({ preventDefault() {} })
  await new Promise(setImmediate)
  assert.equal(dialog().props.open, false)
  await select("pending").props.onChange({ currentTarget: { value: "PO" } })
  assert.deepEqual(saves, [["eligible", "JO", "Arsyetim", "OTHER"], ["pending", "PO", undefined, undefined]])
})

test("M2/M3 delivery renders independent choices and prints the JO comment", async () => {
  const deliverySource = readFileSync(new URL("../src/components/daily-task-delivery.tsx", import.meta.url), "utf8")
  const code = ts.transpileModule(deliverySource, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
  }).outputText
  const module = {}
  new Function("require", "exports", code)((name) => name === "@/components/daily-pm-continuation" ? component : modules[name], module)
  const saves = []
  const delivery = { key: "report", rows: { eligible: { M2: { choice: "PO", comment: "" }, M3: { choice: "JO", comment: "Dështoi ngarkimi" } } },
    save: (...args) => { saves.push(args); return true } }
  const props = { title: "Detyra", delivery }
  assert.equal(module.DailyTaskDeliveryCell({ ...props, taskId: "not-marked" }).props.children, "—")
  const [m2, m3] = module.DailyTaskDeliveryCell({ ...props, taskId: "eligible" }).props.children
  assert.match(m2.props.className, /bg-green-/)
  assert.match(m3.props.className, /bg-red-/)
  await m3.props.children[1].props.saveChoice("PO")
  assert.deepEqual(saves, [["eligible", "M3", "PO", undefined]])
  assert.equal(module.deliveryAnswerText(delivery.rows.eligible), "M2: PO\nM3: JO · Dështoi ngarkimi")
})
