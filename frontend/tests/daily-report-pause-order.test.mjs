import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

const source = readFileSync(new URL("../src/lib/task-pause.ts", import.meta.url), "utf8")
const exports = {}
new Function("exports", ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText)(exports)

test("daily reports keep the existing order inside active, paused and done groups", () => {
  const day = "2026-12-02"
  const pause = [{ from: "2026-12-01", until: day }]
  const rows = [
    { id: "started-pause", status: "IN_PROGRESS", pause_periods: pause },
    { id: "done-project", statusKey: "DONE", pause_periods: pause },
    { id: "first-active", status: "TODO" },
    { id: "legacy-pause", status: "PAUSED" },
    { id: "expired", status: "IN_PROGRESS", pause_periods: [{ from: "2026-11-30", until: "2026-12-01" }] },
    { id: "done-system", status: "done" },
  ]

  const ordered = exports.orderDailyReportTasks(rows, day)
  assert.deepEqual(ordered.map((row) => row.id), [
    "first-active", "expired", "started-pause", "legacy-pause", "done-project", "done-system",
  ])
})
