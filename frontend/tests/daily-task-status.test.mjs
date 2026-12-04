import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

const source = readFileSync(new URL("../src/lib/task-confirmation.ts", import.meta.url), "utf8")
const exports = {}
new Function("exports", ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText)(exports)

test("inline status offers WFC only for supported tasks and preserves a legacy WFC value", () => {
  const options = (task, current = "TODO") =>
    exports.getInlineTaskStatusOptions(task, current).map(({ value }) => value)
  const basic = ["TODO", "IN_PROGRESS", "WAITING_CLIENT", "PAUSE", "DONE"]
  const withWfc = ["TODO", "IN_PROGRESS", "WAITING_CLIENT", "WAITING_CONFIRMATION", "PAUSE", "DONE"]
  assert.deepEqual(options({}), basic)
  assert.deepEqual(options({ is_1h_report: true }), withWfc)
  assert.deepEqual(options({ plan_note_origin_id: "note" }), withWfc)
  assert.deepEqual(options({ is_personal: true, system_template_origin_id: "system" }), basic)
  assert.deepEqual(options({ is_personal: true, system_task_slot_id: "slot" }), basic)
  assert.deepEqual(options({}, "WAITING_CONFIRMATION"), withWfc)
  assert.ok(!options({ question_origin_id: "question" }).includes("PAUSE"))
  assert.ok(!options({}, "DONE").includes("PAUSE"))
})

const editorSource = readFileSync(new URL("../src/components/daily-task-status-editor.tsx", import.meta.url), "utf8")
const saveSource = editorSource.slice(
  editorSource.indexOf("  async function saveStatus"),
  editorSource.indexOf("  const detailLabel"),
)
const saveCode = ts.transpileModule(saveSource, {
  compilerOptions: { target: ts.ScriptTarget.ES2020 },
}).outputText

const pauseExports = {}
new Function("exports", ts.transpileModule(readFileSync(new URL("../src/lib/task-pause.ts", import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS },
}).outputText)(pauseExports)

function setupSave(responses, detail = "", subjectUserId, pauseRange) {
  const requests = [], fields = [], saved = [], errors = []
  const state = {
    apiFetch: async (url, options) => {
      requests.push([url, options.method, JSON.parse(options.body)])
      const [ok, body] = responses.shift()
      return { ok, json: async () => body }
    },
    task: { id: "example", user_comment: "Previous result" },
    detail,
    subjectUserId,
    pauseRange,
    taskPausePayload: pauseExports.taskPausePayload,
    setSaving: () => {},
    setRequiredField: (field) => fields.push(field),
    setDetail: () => {},
    toast: { error: (error) => errors.push(error), success: () => {} },
    window: { dispatchEvent: () => {} },
    onSaved: (task) => saved.push(task),
  }
  const save = new Function(...Object.keys(state), saveCode + "return saveStatus")(...Object.values(state))
  return { save, requests, fields, saved, errors }
}

test("a delegated completion sends the selected person with the status and result comment", async () => {
  const result = setupSave([[true, {}], [true, { id: "example", status: "DONE" }]], "Finished", "colleague")
  await result.save("DONE", "comment")
  assert.deepEqual(result.requests, [
    ["/tasks/example/comment", "PATCH", { comment: "Finished", user_id: "colleague" }],
    ["/tasks/example", "PATCH", { status: "DONE", daily_report_user_id: "colleague" }],
  ])
})

test("saves just the selected status and preserves the previous row on an API error", async () => {
  const result = setupSave([[true, { id: "example", status: "IN_PROGRESS" }], [false, { detail: "Forbidden" }]])
  await result.save("IN_PROGRESS")
  await result.save("TODO")
  assert.deepEqual(result.requests, [
    ["/tasks/example", "PATCH", { status: "IN_PROGRESS" }],
    ["/tasks/example", "PATCH", { status: "TODO" }],
  ])
  assert.deepEqual(result.saved, [{ id: "example", status: "IN_PROGRESS" }])
  assert.deepEqual(result.errors, ["Forbidden"])
})

test("requests the result comment when required and saves it before retrying DONE", async () => {
  const result = setupSave([
    [false, { detail: { code: "RLZ_TASK_COMMENT_REQUIRED" } }],
    [true, {}],
    [true, { id: "example", status: "DONE" }],
  ], " Finished ")
  await result.save("DONE")
  assert.deepEqual(result.fields, ["comment"])
  assert.deepEqual(result.saved, [])
  await result.save("DONE", "comment")
  assert.deepEqual(result.requests, [
    ["/tasks/example", "PATCH", { status: "DONE" }],
    ["/tasks/example/comment", "PATCH", { comment: "Finished" }],
    ["/tasks/example", "PATCH", { status: "DONE" }],
  ])
  assert.deepEqual(result.saved, [{ id: "example", status: "DONE" }])
})

test("sends the selected confirmer with WFC INT", async () => {
  const result = setupSave([[true, { id: "example", status: "WAITING_CONFIRMATION" }]], "manager")
  await result.save("WAITING_CONFIRMATION", "confirmer")
  assert.deepEqual(result.requests, [
    ["/tasks/example", "PATCH", { status: "WAITING_CONFIRMATION", confirmation_assignee_id: "manager" }],
  ])
})

test("pausing sends the start date, inclusive duration and comment while preserving the work status", async () => {
  const range = { from: "2026-12-02", until: "2026-12-04" }
  const result = setupSave([[true, { id: "example", status: "IN_PROGRESS" }]], " Waiting for a decision ", "colleague", range)
  await result.save("PAUSE", "pause")
  assert.deepEqual(result.requests, [[
    "/tasks/example", "PATCH", {
      pause_from: "2026-12-02",
      pause_days: 3,
      pause_comment: "Waiting for a decision",
      daily_report_user_id: "colleague",
    },
  ]])
  assert.equal(result.saved[0].status, "IN_PROGRESS")
})

test("resuming clears the pause without changing the work status", async () => {
  const result = setupSave([[true, { id: "example", status: "TODO", pause_until: null }]], "", undefined, null)
  await result.save("PAUSE", "pause")
  assert.deepEqual(result.requests, [["/tasks/example", "PATCH", { pause_days: null }]])
})
