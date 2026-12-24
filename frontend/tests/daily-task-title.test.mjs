import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { test } from "node:test"
import { renderToStaticMarkup } from "react-dom/server"
import ts from "typescript"

const source = readFileSync(new URL("../src/lib/note-markup.tsx", import.meta.url), "utf8")
const exports = {}
new Function("require", "exports", ts.transpileModule(source, {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React },
}).outputText)(createRequire(import.meta.url), exports)

test("Claude point badges preserve text selection, numbering and completion marks", () => {
  const { renderMarkedNoteContent, renderParsedMarkedRange, parseMarkedNoteContent } = exports
  const content = "SMM DSHB\n[[added]]Shtuar nga Claude · 1. LinkedIn[[/added]]\n" +
    "[[done]][[added]]Shtuar nga Claude · 2. Expo[[/added]][[/done]] 10:43\n" +
    "Manual Shtuar nga Claude · quoted"
  const parsed = parseMarkedNoteContent(content)
  const html = renderToStaticMarkup(renderMarkedNoteContent(content))
  assert.equal((html.match(/data-claude-point/g) || []).length, 2)
  assert.equal(html.replace(/<[^>]+>/g, ""), parsed.text)
  assert.match(html, /line-through[^>]*>2\. Expo/)
  assert.match(html, /1\. LinkedIn<\/span><span[^>]*data-claude-point/)
  assert.match(html, /hidden=""[^>]*>Shtuar nga Claude · <\/span>/)
  assert.equal(renderToStaticMarkup(renderParsedMarkedRange(parsed, 0, 8)), "SMM DSHB")
})

test("strikes the selected span in the shared title and keeps existing formatting", () => {
  const { toggleMarkedTextSelection } = exports
  const content = "Title\nCheck [[added]]these[[/added]] details\nKeep this line"
  const result = toggleMarkedTextSelection(content, "Check these details", { start: 6, end: 11 })
  assert.equal(result, "Title\nCheck [[done]][[added]]these[[/added]][[/done]] details\nKeep this line")
  assert.equal(toggleMarkedTextSelection(result, "Check these details", { start: 6, end: 11 }), content)
})

test("rejects changed, ambiguous and empty selections", () => {
  const { toggleMarkedTextSelection } = exports
  assert.equal(toggleMarkedTextSelection("old\nold", "old", { start: 0, end: 3 }), null)
  assert.equal(toggleMarkedTextSelection("new", "old", { start: 0, end: 3 }), null)
  assert.equal(toggleMarkedTextSelection("Text", "Text", { start: 1, end: 1 }), null)
})

test("all three department reports place the Deadline control in the title cell", () => {
  for (const department of ["development", "graphic-design", "project-content-manager"]) {
    const page = readFileSync(new URL(`../src/app/(app)/departments/${department}/department-kanban.tsx`, import.meta.url), "utf8")
    assert.match(page, /<DailyTaskTitleCell[\s\S]*?actions=\{[\s\S]*?<DailyTaskDeadlineButton\b/, department)
  }
  const dates = readFileSync(new URL("../src/components/daily-task-dates.tsx", import.meta.url), "utf8")
  assert.doesNotMatch(dates.split("export function DailyTaskDates")[1], /aria-label="Deadline Important"/)
})
