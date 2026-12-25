import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

test("a visible report refreshes after a saved status, on return, and for changes from another device", () => {
  const source = readFileSync(new URL("../src/lib/meeting-status-sync.ts", import.meta.url), "utf8")
  const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.CommonJS } }).outputText
  const window = new EventTarget()
  const document = new EventTarget()
  let timer
  window.setInterval = (callback, interval) => {
    assert.equal(interval, 60_000)
    timer = callback
    return 1
  }
  window.clearInterval = () => { timer = null }
  window.localStorage = { setItem(key) {
    window.dispatchEvent(Object.assign(new Event("storage"), { key }))
  } }
  const sync = {}
  new Function("exports", "window", "document", code)(sync, window, document)
  let calls = 0
  document.visibilityState = "visible"
  const unsubscribe = sync.subscribeToMeetingRefresh(() => { calls++ })
  sync.notifyMeetingStatusChanged()
  assert.equal(calls, 1)
  timer()
  assert.equal(calls, 2)
  document.visibilityState = "hidden"
  sync.notifyMeetingStatusChanged()
  timer()
  assert.equal(calls, 2)
  document.visibilityState = "visible"
  document.dispatchEvent(new Event("visibilitychange"))
  assert.equal(calls, 3)
  unsubscribe()
  sync.notifyMeetingStatusChanged()
  window.dispatchEvent(new Event("focus"))
  assert.equal(calls, 3)
  assert.equal(timer, null)
})
