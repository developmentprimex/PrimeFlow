import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { dirname, join } from "node:path"
import { test } from "node:test"
import { chromium } from "@playwright/test"
import ts from "typescript"

const require = createRequire(import.meta.url)
const runtime = (name, file) => readFileSync(join(dirname(require.resolve(name)), "cjs", file), "utf8")
const compile = (path) => ts.transpileModule(readFileSync(new URL(path, import.meta.url), "utf8"), {
  compilerOptions: { module: ts.ModuleKind.CommonJS, jsx: ts.JsxEmit.React },
}).outputText

test("the STATUSI menu starts a dated pause and can remove it again", async () => {
  const browser = await chromium.launch({ channel: "chrome", headless: true })
  try {
    const page = await browser.newPage()
    await page.setContent('<div id="root"></div>')
    await page.evaluate(({ runtimes, sources }) => {
      const modules = {}
      const load = ([name, source]) => {
        const module = { exports: {} }
        new Function("require", "module", "exports", "process", source)(
          (dependency) => modules[dependency], module, module.exports, { env: { NODE_ENV: "production" } },
        )
        modules[name] = module.exports
      }
      runtimes.forEach(load)
      const { createElement: h, useState } = modules.react
      const task = { id: "task-1", title: "Review the documents", status: "IN_PROGRESS" }
      window.requests = []
      modules.sonner = { toast: { success() {}, error(message) { throw new Error(message) } } }
      modules["lucide-react"] = { Calendar: () => null, Pause: () => null }
      modules["@/lib/utils"] = { cn: (...classes) => classes.filter(Boolean).join(" ") }
      modules["@/components/ui/button"] = { Button: ({ variant, size, ...props }) => h("button", props) }
      modules["@/components/ui/label"] = { Label: "label" }
      modules["@/components/ui/textarea"] = { Textarea: "textarea" }
      modules["@/components/ui/dialog"] = {
        Dialog: ({ open, children }) => open ? h("div", { role: "dialog" }, children) : null,
        DialogContent: "div", DialogHeader: "header", DialogTitle: "h2",
        DialogDescription: "p", DialogFooter: "footer",
      }
      modules["@/lib/auth"] = { useAuth: () => ({
        apiFetch: async (path, options) => {
          const body = JSON.parse(options.body)
          window.requests.push({ path, ...body })
          const { shiftTaskPauseDay } = modules["@/lib/task-pause"]
          return { ok: true, json: async () => ({
            ...task, pause_periods: body.pause_days ? [{
              from: body.pause_from, until: shiftTaskPauseDay(body.pause_from, body.pause_days - 1),
            }] : [],
          }) }
        },
      }) }
      sources.forEach(load)
      function Fixture() {
        const [current, setCurrent] = useState(task)
        return h(modules.editor.DailyTaskStatusEditor, {
          task: current, status: current.status, label: "IN PROGRESS", users: [],
          pausedOnReportDay: modules["@/lib/task-pause"].isTaskPausedOnDay(current, modules["@/lib/task-pause"].currentTaskPauseDay()),
          onSaved: setCurrent,
        })
      }
      modules["react-dom/client"].createRoot(document.querySelector("#root")).render(h(Fixture))
    }, {
      runtimes: [
        ["react", runtime("react", "react.production.js")],
        ["scheduler", runtime("scheduler", "scheduler.production.js")],
        ["react-dom", runtime("react-dom", "react-dom.production.js")],
        ["react-dom/client", runtime("react-dom", "react-dom-client.production.js")],
      ],
      sources: [
        ["@/components/ui/date-input", compile("../src/components/ui/date-input.tsx")],
        ["@/components/ui/input", compile("../src/components/ui/input.tsx")],
        ["@/lib/task-pause", compile("../src/lib/task-pause.ts")],
        ["@/lib/task-confirmation", compile("../src/lib/task-confirmation.ts")],
        ["@/components/task-pause-field", compile("../src/components/task-pause-field.tsx")],
        ["editor", compile("../src/components/daily-task-status-editor.tsx")],
      ],
    })
    const status = page.getByRole("combobox", { name: /Statusi i detyrës/ })
    const dialog = page.getByRole("dialog")
    await status.selectOption({ label: "Pauzë" })
    assert.equal(await dialog.getByRole("button", { name: "Ruaj", exact: true }).isDisabled(), true)
    await dialog.getByRole("button", { name: "Anulo" }).click()
    assert.equal(await page.evaluate(() => window.requests.length), 0)
    await status.selectOption({ label: "Pauzë" })
    const from = dialog.getByLabel("Nga", { exact: true })
    const until = dialog.getByLabel("Deri", { exact: true })
    const today = (await from.inputValue()).split("/").reverse().join("-")
    const dayAfter = (days) => new Date(Date.parse(today) + days * 86_400_000).toISOString().slice(0, 10)
    const displayDay = (days) => dayAfter(days).split("-").reverse().join("/")
    await from.fill(displayDay(1))
    await until.fill(displayDay(3))
    assert.equal(await until.inputValue(), displayDay(3))
    await dialog.getByLabel("Komenti i pauzës").fill("Presim dokumentet")
    await dialog.getByRole("button", { name: "Ruaj", exact: true }).click()
    await dialog.waitFor({ state: "hidden" })
    assert.equal(await status.inputValue(), "IN_PROGRESS")
    await status.selectOption({ label: "Ndrysho pauzën" })
    await dialog.getByRole("button", { name: "Ndrysho datat" }).click()
    assert.equal(await from.inputValue(), displayDay(1))
    assert.equal(await until.inputValue(), displayDay(3))
    await dialog.getByRole("button", { name: "Hiq pauzën" }).click()
    await dialog.getByRole("button", { name: "Ruaj", exact: true }).click()
    await dialog.waitFor({ state: "hidden" })
    assert.equal(await status.inputValue(), "IN_PROGRESS")
    assert.deepEqual(await page.evaluate(() => window.requests), [
      { path: "/tasks/task-1", pause_from: dayAfter(1), pause_days: 3, pause_comment: "Presim dokumentet" },
      { path: "/tasks/task-1", pause_days: null },
    ])
  } finally {
    await browser.close()
  }
})
