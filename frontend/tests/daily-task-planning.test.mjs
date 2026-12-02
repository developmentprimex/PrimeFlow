import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

const source = readFileSync(new URL("../src/lib/daily-task-planning.ts", import.meta.url), "utf8")
const exports = {}
new Function("exports", ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText)(exports)

test("NLL choices retain the labels used by each task group", () => {
  const values = (kind) => exports.dailyTaskSubtypeOptions(kind).map(({ value }) => value)
  assert.deepEqual(values("PRJK"), ["-", "BLL", "1H", "R1", "P"])
  assert.deepEqual(values("FT"), ["N", "BLL", "1H", "R1", "P:"])
  assert.deepEqual(values("SYS"), [])
})

test("changing NLL sends mutually exclusive flags without editing priority or dates", () => {
  assert.deepEqual(exports.dailyTaskSubtypePatch("R1"), {
    is_bllok: false, is_1h_report: false, is_r1: true, is_personal: false,
  })
  for (const value of ["P", "P:"]) {
    assert.deepEqual(exports.dailyTaskSubtypePatch(value), {
      is_bllok: false, is_1h_report: false, is_r1: false, is_personal: true,
    })
  }
  assert.deepEqual(exports.dailyTaskSubtypePatch("-"), {
    is_bllok: false, is_1h_report: false, is_r1: false, is_personal: false,
  })
})

test("the AM/PM choice clears the explicit period", () => {
  assert.deepEqual(exports.dailyTaskPeriodOptions().map(({ value }) => value), ["", "AM", "PM"])
  assert.equal(exports.dailyTaskPeriodOptions()[0].label, "AM/PM")
  assert.deepEqual(exports.dailyTaskPeriodPatch("PM"), { finish_period: "PM" })
  assert.deepEqual(exports.dailyTaskPeriodPatch(""), { finish_period: null })
})

const componentSource = readFileSync(new URL("../src/components/daily-task-planning-cells.tsx", import.meta.url), "utf8")
const componentCode = ts.transpileModule(componentSource, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.ReactJSX },
}).outputText

test("the row saves each column independently and reports a rejected change", async () => {
  const requests = [], saved = [], errors = []
  const updatedTask = { id: "task-1", title: "Example", is_r1: true }
  const modules = {
    react: { useRef: (current) => ({ current }), useState: (initial) => [initial, () => {}] },
    "react/jsx-runtime": {
      jsx: (type, props) => ({ type, props }),
      jsxs: (type, props) => ({ type, props }),
      Fragment: Symbol("Fragment"),
    },
    sonner: { toast: { success() {}, error: (message) => errors.push(message) } },
    "@/lib/daily-task-planning": exports,
    "@/lib/task-completion": { taskResponseError: async (response) => (await response.json()).detail },
    "@/lib/auth": { useAuth: () => ({
      apiFetch: async (path, { method, body }) => {
        requests.push({ path, method, body: JSON.parse(body) })
        return requests.length === 1
          ? { ok: true, json: async () => updatedTask }
          : { ok: false, json: async () => ({ detail: "Forbidden" }) }
      },
    }) },
  }
  const component = {}
  new Function("require", "exports", "window", componentCode)(
    (name) => modules[name], component, { dispatchEvent() {} },
  )
  const props = {
    task: { id: "task-1", title: "Example", finish_period: "AM" },
    editable: true,
    kind: "PRJK",
    subtype: "1H",
    period: "AM",
    onSaved: (task) => saved.push(task),
  }
  const select = (kind, cell) => component.DailyTaskPlanningCells({ ...props, kind })
    .props.children[cell].props.children
  assert.deepEqual([select("SYS", 0), select("SYS", 1)], ["1H", "AM"])
  assert.equal(requests.length, 0)
  const change = async (cell, value) => {
    select("PRJK", cell).props.children[1].props.onChange({ target: { value } })
    await new Promise(setImmediate)
  }
  await change(0, "R1")
  await change(1, "PM")
  assert.deepEqual(requests, [
    { path: "/tasks/task-1", method: "PATCH", body: exports.dailyTaskSubtypePatch("R1") },
    { path: "/tasks/task-1", method: "PATCH", body: { finish_period: "PM" } },
  ])
  assert.deepEqual(saved, [updatedTask])
  assert.deepEqual(errors, ["Forbidden"])
})
