import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { dirname, join } from "node:path"
import { test } from "node:test"
import { chromium } from "@playwright/test"
import ts from "typescript"

const require = createRequire(import.meta.url)
const readRuntime = (name, file) => readFileSync(join(dirname(require.resolve(name)), "cjs", file), "utf8")
const compile = (path) => ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React },
}).outputText

test("system planning is read-only and regular rows retain deadline and strike controls", async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true })
  try {
    const page = await browser.newPage()
    page.setDefaultTimeout(5000)
    await page.setContent('<div id="root"></div><section aria-label="System task planning"></section><input aria-label="Editable text" value="Keep Cut"><section aria-label="Linked note"></section>')
    await page.evaluate(({ sources, editorSource, planningSource }) => {
      const modules = {}
      const runtimeRequire = (name) => modules[name]
      const load = (name, source) => {
        const module = { exports: {} }
        new Function("require", "module", "exports", "process", source)(
          runtimeRequire, module, module.exports, { env: { NODE_ENV: "production" } },
        )
        modules[name] = module.exports
      }
      for (const [name, source] of sources) load(name, source)
      const { createElement: h, useState } = modules.react
      const task = { id: "test-task", title: "Title\nSelect this text", assigned_to: "owner" }
      const linkedTask = { id: "linked-task", title: "Title\nCOM: New comment", assigned_to: "owner", plan_note_origin_id: "note" }
      const note = { content: "Title\nSource details", updated_at: "2026-12-08T08:00:00Z" }
      window.requests = []
      modules["@/lib/utils"] = { cn: (...classes) => classes.filter(Boolean).join(" ") }
      modules.sonner = { toast: { success() {}, error(message) { throw new Error(message) } } }
      modules["@/lib/auth"] = {
        useAuth: () => ({
          user: { id: "owner" },
          apiFetch: async (path, options) => {
            if (path === "/plan-notes/note") return { ok: true, json: async () => note }
            const body = JSON.parse(options.body)
            window.requests.push({ path, ...body })
            if (path === "/plan-notes/note/task-bundle") return { ok: true, json: async () => ({ note: { content: body.content } }) }
            return { ok: true, json: async () => ({ ...task, title: body.title }) }
          },
        }),
      }
      modules["@/components/ui/table"] = { TableCell: "td" }
      modules["@/components/note-email-preview"] = { EmailTaskMarker: () => null }
      modules["@/components/claude-source-badge"] = { ClaudeSourceBadge: "span" }
      modules["@/components/ui/button"] = { Button: "button" }
      modules["@/components/ui/dialog"] = { Dialog: () => null }
      load("planning", planningSource)
      load("editor", editorSource)
      const points = document.createElement("table")
      points.id = "claude-points"
      document.body.append(points)
      const title = "SMM DSHB\n[[added]]Shtuar nga Claude · 1. LinkedIn[[/added]]\n[[done]][[added]]Shtuar nga Claude · 2. Expo[[/added]][[/done]]"
      modules["react-dom/client"].createRoot(points).render(
        h("tbody", null, h("tr", null, h(modules.editor.DailyTaskTitleCell, {
          title, task: { id: "points", title }, onSaved: () => {},
        }))),
      )
      function Fixture() {
        const [current, setCurrent] = useState(task)
        return h("table", null, h("tbody", null, h("tr", null, h(modules.editor.DailyTaskTitleCell, {
          title: current.title,
          task: current,
          actions: h(modules.planning.DailyTaskDeadlineButton, {
            task: current,
            editable: true,
            onSaved: async () => {
              const { is_deadline_important } = window.requests.at(-1)
              setCurrent({ ...current, is_deadline_important })
            },
          }),
          onSaved: ({ task }) => {
            if (window.requests.length > 2) setCurrent(task)
          },
        }))))
      }
      modules["react-dom/client"].createRoot(document.querySelector("#root")).render(h(Fixture))
      modules["react-dom/client"].createRoot(document.querySelector('[aria-label="Linked note"]')).render(
        h("table", null, h("tbody", null, h("tr", null, h(modules.editor.DailyTaskTitleCell, {
          title: note.content, task: linkedTask, onSaved: () => {},
        })))),
      )
      const systemTaskPlanning = {
        task: { id: "system-task", title: "System task", system_template_origin_id: "template", start_date: "2026-12-02", due_date: "2026-12-03" },
        editable: true,
        onSaved: async () => {},
      }
      modules["react-dom/client"].createRoot(document.querySelector("section")).render(
        h(modules.react.Fragment, null,
          h(modules.planning.DailyTaskDeadlineButton, systemTaskPlanning),
          h(modules.planning.DailyTaskDates, systemTaskPlanning),
        ),
      )
    }, {
      sources: [
        ["react", readRuntime("react", "react.production.js")],
        ["scheduler", readRuntime("scheduler", "scheduler.production.js")],
        ["react-dom", readRuntime("react-dom", "react-dom.production.js")],
        ["react-dom/client", readRuntime("react-dom", "react-dom-client.production.js")],
        ["@/lib/dates", compile("../src/lib/dates.ts")],
        ["@/lib/note-markup", compile("../src/lib/note-markup.tsx")],
        ["@/lib/source-note-saved", compile("../src/lib/source-note-saved.ts")],
      ],
      editorSource: compile("../src/components/daily-task-title-cell.tsx"),
      planningSource: compile("../src/components/daily-task-dates.tsx"),
    })
    const css = readFileSync(new URL("../src/app/globals.css", import.meta.url), "utf8")
    await page.addStyleTag({ content: css.match(/span\.claude-origin[^{]*\{[^}]*\}/g).join("\n") })
    const points = page.locator("#claude-points")
    const badges = points.locator("[data-claude-point]")
    await badges.first().waitFor()
    assert.equal(await badges.count(), 2)
    assert.doesNotMatch(await points.innerText(), /Shtuar nga Claude/)
    assert.match(await points.innerText(), /1\. LinkedIn[\s\S]*2\. Expo/)
    assert.equal(await badges.first().getAttribute("title"), "Shtuar nga Claude")
    assert.equal(await badges.first().evaluate(el => el.previousSibling.textContent), "1. LinkedIn")
    assert.equal(await badges.first().evaluate(el => getComputedStyle(el).backgroundColor), "rgb(255, 237, 213)")
    await points.getByRole("button", { name: "Palos detyrën" }).click()
    assert.equal(await badges.count(), 0)
    await points.getByRole("button", { name: "Hap detyrën" }).click()
    assert.equal(await badges.count(), 2)
    const systemPlanning = page.getByRole("region", { name: "System task planning" })
    await systemPlanning.getByText("02/12/2026", { exact: true }).waitFor()
    await systemPlanning.getByText("03/12/2026", { exact: true }).waitFor()
    assert.equal(await systemPlanning.getByRole("button").count(), 0)
    const cell = page.locator("#root").getByRole("cell")
    const deadline = cell.getByRole("button", { name: "Deadline Important" })
    assert.equal(await deadline.textContent(), "DL")
    for (const pressed of [true, false]) {
      await deadline.click()
      await cell.getByRole("button", { name: "Deadline Important", pressed }).waitFor()
      assert.equal(await cell.getByRole("button", { name: "Hap detyrën" }).getAttribute("aria-expanded"), "false")
    }
    assert.deepEqual(await page.evaluate(() => window.requests.splice(0)), [
      { path: "/tasks/test-task", is_deadline_important: true },
      { path: "/tasks/test-task", is_deadline_important: false },
    ])
    await cell.click({ position: { x: 4, y: 4 } })
    await cell.getByRole("button", { name: "Palos detyrën" }).waitFor()
    const selectText = async (text, target = cell) => {
      const { x, y, width, height } = await target.evaluate((element, text) => {
        const walker = document.createTreeWalker(element, NodeFilter.SHOW_TEXT)
        let node
        while ((node = walker.nextNode())) {
          const start = node.textContent.indexOf(text)
          if (start < 0) continue
          const range = document.createRange()
          range.setStart(node, start)
          range.setEnd(node, start + text.length)
          return range.getBoundingClientRect().toJSON()
        }
        throw new Error("Text selection target missing")
      }, text)
      await page.mouse.move(x + 0.25, y + height / 2)
      await page.mouse.down()
      await page.mouse.move(x + width - 0.25, y + height / 2, { steps: 10 })
      await page.mouse.up()
      assert.equal(await page.evaluate(() => window.getSelection().toString()), text)
    }
    // A selected title can be visible even when the browser still has focus elsewhere.
    await cell.evaluate((element) => {
      element.addEventListener("mouseup", () => document.activeElement?.blur(), { capture: true, once: true })
    })
    await selectText("this")
    await page.keyboard.press("Control+X")
    await page.waitForFunction(() => window.requests.length === 1 && document.querySelector("#root .line-through"))
    assert.equal(await cell.locator(".line-through").textContent(), "this")
    await page.keyboard.press("Control+X")
    await page.waitForFunction(() => window.requests.length === 2 && !document.querySelector("#root .line-through"))
    await page.keyboard.press("Control+Shift+X")
    assert.equal(await page.evaluate(() => window.requests.length), 2)
    await page.keyboard.press("Control+X")
    assert.equal(await page.evaluate(() => window.requests.length), 2)
    await selectText("this")
    await cell.getByRole("button", { name: "Strike / Undo" }).click()
    await page.waitForFunction(() => window.requests.length === 3 && document.querySelector("#root .line-through"))
    const input = page.getByRole("textbox", { name: "Editable text" })
    await input.focus()
    await input.evaluate((element) => element.setSelectionRange(4, 8))
    await page.keyboard.press("Control+X")
    assert.equal(await input.inputValue(), "Keep")
    assert.deepEqual(await page.evaluate(() => window.requests), [
      { path: "/tasks/test-task", expected_title: "Title\nSelect this text", title: "Title\nSelect [[done]]this[[/done]] text" },
      { path: "/tasks/test-task", expected_title: "Title\nSelect [[done]]this[[/done]] text", title: "Title\nSelect this text" },
      { path: "/tasks/test-task", expected_title: "Title\nSelect this text", title: "Title\nSelect [[done]]this[[/done]] text" },
    ])
    const linkedCell = page.getByRole("region", { name: "Linked note" }).getByRole("cell")
    await linkedCell.getByRole("button", { expanded: true }).waitFor()
    assert.match(await linkedCell.textContent(), /Title\nCOM: New comment\nSource details/)
    await selectText("details", linkedCell)
    await linkedCell.getByRole("button", { name: "Strike / Undo" }).click()
    await linkedCell.locator(".line-through").waitFor()
    assert.deepEqual(await page.evaluate(() => window.requests.at(-1)), {
      path: "/plan-notes/note/task-bundle", expected_updated_at: "2026-12-08T08:00:00Z",
      content: "Title\nSource [[done]]details[[/done]]",
    })
  } finally {
    await browser.close()
  }
})
