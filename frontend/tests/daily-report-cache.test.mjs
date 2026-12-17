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

test("refresh after save bypasses older requests and updates the stored report", async () => {
  const source = readFileSync(new URL("../src/lib/use-daily-report-loader.ts", import.meta.url), "utf8")
  const { outputText } = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } })
  const requests = []
  const applied = []
  const writes = []
  let applyInitialReport
  const modules = {
    react: {
      useState: initial => [initial, () => {}],
      useRef: initial => ({ current: initial }),
      useCallback: callback => callback,
      useLayoutEffect: effect => effect(),
      useEffect: effect => effect(),
    },
    "@/lib/daily-report-cache": {
      loadDailyReportWithCache: async (_key, request, apply, isCurrent) => {
        const report = await request()
        applyInitialReport = () => { if (isCurrent()) apply(report) }
      },
    },
    "@/lib/persistent-page-cache": {
      writePersistentPageCache: (key, report) => writes.push({ key, report }),
    },
  }
  const exports = {}
  new Function("require", "exports", outputText)(name => modules[name], exports)
  const { refresh } = exports.useDailyReportLoader({
    apiFetch: (path, options) => {
      const request = deferred()
      requests.push({ path, options, ...request })
      return request.promise
    },
    scope: "viewer|department|person|2026-12-17",
    enabled: true,
    day: "2026-12-17",
    departmentId: "department",
    userId: "person",
    apply: report => applied.push(report),
  })

  const postSave = refresh()
  assert.equal(requests[0].options.signal.aborted, true)
  assert.equal(requests[1].options.cache, "no-store")
  assert.equal(requests[1].path, "/reports/daily?day=2026-12-17&department_id=department&user_id=person")

  const savedReport = { day: "2026-12-17", slot: "11:00" }
  requests[1].resolve({ ok: true, json: async () => savedReport })
  await postSave
  requests[0].resolve({ ok: true, json: async () => ({ slot: "10:00" }) })
  await new Promise(resolve => setImmediate(resolve))
  applyInitialReport()
  assert.deepEqual(applied, [savedReport])
  assert.deepEqual(writes, [{ key: "daily-report|viewer|department|person|2026-12-17", report: savedReport }])
})
