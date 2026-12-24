import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { test } from "node:test"
import ts from "typescript"

function load(name, dependencies = {}) {
  const source = readFileSync(new URL(`../src/lib/${name}.ts`, import.meta.url), "utf8")
  const output = ts.transpileModule(source, {
    compilerOptions: { module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020 },
  }).outputText
  const exports = {}
  new Function("exports", "require", output)(exports, name => dependencies[name])
  return exports
}

const { suggestMeetingPages } = load("meeting-page-suggestions", {
  "./meeting-client-label": load("meeting-client-label"),
})
const clients = [["px", "PX"], ["tt", "Trendteam"], ["nlp", "NLP"]]
const page = (id, client_id, title) => ({ id, client_id, title })
const row = (id, title, client_id = null, extra = {}) => ({
  meeting: { id, title, client_id, department_id: "sales" }, kind: "EXTERNAL", ...extra,
})

test("suggests the page of a repeated daily title and recognizes a client code after PX", () => {
  const pages = [
    page("nlp-page", "nlp", "NLP protocol"),
    page("tt-page", "tt", "Trendteam Weekly"),
    page("px-page", "px", "PX Weekly"),
  ]
  const rows = [
    row("linked", "PX_NLP_DAILY MEETING_13:30", "nlp", { note_page_id: "nlp-page" }),
    row("daily", "PX NLP DAILY Meeting 13:30", "nlp"),
    row("weekly", "PX_TT_WEEKLY MEETING_10:00"),
    row("substring", "ATT Weekly meeting"),
    row("manual", "PX_TT_WEEKLY MEETING_10:00", null, { note_page_manually_set: true }),
  ]
  const { suggestions, automatic } = suggestMeetingPages(rows, pages, clients)
  assert.deepEqual([...suggestions], [
    ["daily", "nlp-page"], ["weekly", "tt-page"],
  ])
  assert.deepEqual([...automatic], [["daily", "nlp-page"]])
})

test("uses a unique page title but leaves ambiguous pages or client codes for manual selection", () => {
  const pages = [
    page("weekly-10", "tt", "TT Weekly 10:00"),
    page("weekly-11", "tt", "TT Weekly 11:00"),
    page("logistics", "nlp", "Logistics Review"),
    page("general", "nlp", "GENERAL"),
  ]
  const rows = [
    row("explicit", "PX-TT Weekly 11:00"),
    row("ambiguous", "TT Weekly"),
    row("two-clients", "TT NLP Weekly"),
    row("page-title", "Logistics Review – follow-up"),
    row("generic", "General"),
    row("wrong-client", "TT Weekly 11:00", "nlp"),
  ]
  const { suggestions, automatic } = suggestMeetingPages(rows, pages, clients)
  assert.deepEqual([...suggestions], [
    ["explicit", "weekly-11"], ["page-title", "logistics"],
  ])
  assert.deepEqual([...automatic], [["explicit", "weekly-11"]])
})
