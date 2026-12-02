import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

function deferred() {
  let resolve
  const promise = new Promise(set => { resolve = set })
  return { promise, resolve }
}

function fixture() {
  const source = readFileSync(new URL("../src/lib/daily-report-cache.ts", import.meta.url), "utf8")
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } })
  const cached = deferred()
  const fresh = deferred()
  const applied = []
  const writes = []
  const exports = {}
  new Function("require", "exports", outputText)(() => ({
    readPersistentPageCache: () => cached.promise,
    writePersistentPageCache: (key, report) => writes.push({ key, report }),
  }), exports)
  let active = true
  let requested = false
  const loaded = exports.loadDailyReportWithCache("viewer|department|person|day", () => {
    requested = true
    return fresh.promise
  }, report => applied.push(report), () => active)
  assert.equal(requested, true, "network starts before local storage has responded")
  return { cached, fresh, applied, writes, loaded, cancel: () => { active = false } }
}

test("fresh slots can render first and a late cached report cannot replace them", async () => {
  const { cached, fresh, applied, writes, loaded } = fixture()
  const report = { day: "2026-12-02", slot: "11:00" }
  fresh.resolve(report)
  await loaded
  assert.deepEqual(applied, [report])
  cached.resolve({ day: "2026-12-02", slot: "10:00" })
  await cached.promise
  assert.deepEqual(applied, [report])
  assert.deepEqual(writes, [{ key: "viewer|department|person|day", report }])
})

test("cached slots render while waiting for the network and cancellation prevents a late update", async () => {
  const { cached, fresh, applied, writes, loaded, cancel } = fixture()
  const report = { day: "2026-12-02", slot: "10:00" }
  cached.resolve(report)
  await cached.promise
  assert.deepEqual(applied, [report])
  cancel()
  fresh.resolve({ day: "2026-12-02", slot: "11:00" })
  await loaded
  assert.deepEqual(applied, [report])
  assert.deepEqual(writes, [])
})

test("an unavailable report clears the cached slots and is never written to storage", async () => {
  const { cached, fresh, applied, writes, loaded } = fixture()
  const report = { day: "2026-12-02", slot: "10:00" }
  cached.resolve(report)
  await cached.promise
  fresh.resolve(null)
  await loaded
  assert.deepEqual(applied, [report, null])
  assert.deepEqual(writes, [])
})
