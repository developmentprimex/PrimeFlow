import { test, expect, type Locator, type Page } from "@playwright/test"
import { execFileSync } from "node:child_process"
import path from "node:path"

const backend = path.resolve(__dirname, "../../../backend")

test("GA staff points are shared across 1H, M1, M2 and M3", async ({ page }) => {
  const user = { id: "ga-test", username: "gane.arifaj", email: "ga@example.test", full_name: "GA", role: "ADMIN", is_active: true }
  const original = {
    author: "Stafi", content: "A e konfirmojmë porosinë?", attachments: [],
    created_at: "2026-11-26T09:00:00Z", url: "https://discord.com/channels/1/2/100",
  }
  let closed = false
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname.endsWith("/staff-discord/open-points")) {
      return route.fulfill({ json: {
        available: true, points: closed ? [] : [{ id: "100", waiting_for: "ga", original, reply: null, can_close: true }],
      } })
    }
    if (pathname.endsWith("/staff-discord/open-points/close")) {
      expect(route.request().postDataJSON()).toEqual({ message_id: "100" })
      closed = true
      return route.fulfill({ status: 204 })
    }
    if (/\/primeflow-1h-reports\/(recipients|schedules|runs|audit)$/.test(pathname)) {
      return route.fulfill({ json: [] })
    }
    return route.fulfill({ status: 404, json: { detail: "Test fixture" } })
  })

  for (const path of ["/admin/1h-reports", "/morning-report", "/after-break-report", "/meetings-report"]) {
    await page.goto(path)
    await expect(page.getByText("Pret GA", { exact: true })).toBeVisible()
    await expect(page.getByText(original.content)).toBeVisible()
  }
  await page.getByRole("button", { name: "Mbylle pikën" }).click()
  await expect(page.getByText("Nuk ka pika të hapura.")).toBeVisible()
  await page.goto("/admin/1h-reports")
  await expect(page.getByText("Nuk ka pika të hapura.")).toBeVisible()
})

for (const isGa of [true, false]) {
  test(`Plan comparison sidebar placement for ${isGa ? "GA" : "other staff"}`, async ({ page }) => {
    const username = isGa ? "gane.arifaj" : "other.staff"
    const user = { id: username, username, email: `${username}@example.test`, full_name: "Sidebar Test", role: "STAFF", is_active: true }
    await page.addInitScript(account => {
      localStorage.setItem("primex_access_token", "test-only-browser-token")
      localStorage.setItem("primex_user", JSON.stringify(account))
    }, user)
    await page.route("**/api/**", route => {
      const pathname = new URL(route.request().url()).pathname
      if (pathname === "/api/auth/me") return route.fulfill({ json: user })
      if (pathname.endsWith("/plan-comparison")) return route.fulfill({ json: { report_date: "2026-11-26", status: "no_plan" } })
      return route.fulfill({ json: [] })
    })
    await page.goto("/today-plan-comparison")
    await expect(page.getByText("Nuk ka plan të ruajtur për këtë datë.")).toBeVisible()
    const sidebar = page.locator("aside nav")
    const comparison = sidebar.getByRole("link", { name: "KRAHASIMI I 1H SHTYPIT", exact: true })
    const reports = sidebar.getByRole("button", { name: "Reports & Control", exact: true })
    if (await reports.getAttribute("aria-expanded") === "false") await reports.click()
    await expect(comparison).toHaveCount(1)
    if (isGa) {
      await expect(sidebar.locator(':scope > a[href="/today-plan-comparison"] + div > button')).toHaveText("Takimet")
    } else {
      await expect(sidebar.locator("#sidebar-group-reports").getByRole("link", { name: "KRAHASIMI I 1H SHTYPIT", exact: true })).toBeVisible()
    }
  })
}

test("Today opens the plan comparison page for the selected date", async ({ page }) => {
  const user = { id: "comparison-test", email: "staff@example.test", full_name: "Comparison Test", role: "STAFF", is_active: true }
  const day = "2026-10-23"
  let savedAt = "2026-10-22T16:30:00+02:00"
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const url = new URL(route.request().url())
    if (url.pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (url.pathname === "/api/users/lookup") return route.fulfill({ json: [
      { full_name: "Arta", department_id: "dev", weekly_planner_sort_order: 30 },
      { full_name: "Haris Shaqiri", department_id: "pcm", weekly_planner_sort_order: 1 },
      { full_name: "Besnik Krasniqi", department_id: "gd", weekly_planner_sort_order: 0 },
      { full_name: "Arben Gashi", department_id: "dev", weekly_planner_sort_order: 5 },
    ] })
    if (url.pathname === "/api/departments") return route.fulfill({ json: [
      { id: "pcm", code: "PCM", name: "Product Content" },
      { id: "gd", code: "GD", name: "Graphic Design" },
      { id: "dev", code: "DEV", name: "Development" },
    ] })
    if (url.pathname.endsWith("-print-report/snapshot")) {
      return route.fulfill({ json: { report_date: day, target_date: day, is_frozen: true, html: "<p>Saved report</p>" } })
    }
    if (url.pathname === "/api/today-print-report/plan-comparison") {
      expect(url.searchParams.get("report_date")).toBe(day)
      return route.fulfill({ json: { report_date: day, status: "ready", is_frozen: true, saved_at: savedAt,
        changes: [{ task_id: "task1", kind: "changed",
          before: { title: "Katalogu", slot: "10:00", period: "AM", assignees: ["Arta Gashi"], sections: ["1H 10:00"] },
          after: { title: "Katalogu", slot: "14:20", period: "PM", assignees: ["Arben Gashi"], sections: ["1H 14:20"], status: "IN_PROGRESS" },
        }, {
          task_id: "task2", kind: "completed",
          before: { title: "Porosia", slot: "10:00", period: "AM", assignees: ["Arta"], sections: ["1H 10:00", "WFE"] },
          after: { title: "Porosia", slot: "", period: "AM", assignees: ["Arta"], sections: ["1H NO SLOT"] },
        }, {
          task_id: "completed-only", kind: "completed",
          before: { title: "Detyra e përfunduar", slot: "", period: "AM", assignees: ["Arta"], sections: ["WFE"] },
          after: { title: "Detyra e përfunduar", slot: "", period: "AM", assignees: ["Arta"], sections: ["1H NO SLOT"] },
        }, {
          task_id: "completed-absent", kind: "completed",
          before: { title: "Detyra e mbyllur", slot: "10:00", period: "AM", assignees: ["Arta"], sections: ["WFC INT"] },
          after: null,
        }, {
          task_id: "added-done", kind: "added", before: null,
          after: { title: "Shtuar dhe mbyllur", slot: "", period: "AM", assignees: ["Arta"], sections: ["1H NO SLOT"], status: "DONE" },
        }, {
          task_id: "task3", kind: "rescheduled", date: "2026-10-26",
          before: { title: "Takimi", slot: "10:00", period: "AM", assignees: ["Arta"], sections: ["1H 10:00"], due_date: "2026-10-24", start_date: "2026-10-21" },
          after: null,
          current_dates: { due_date: "2026-10-27", start_date: "2026-10-26" }, current_status: "PAUSED",
        }, {
          task_id: "task4", kind: "added", before: null,
          after: { title: "Fotot", slot: "11:50", period: "PM", assignees: ["Haris Shaqiri", "Besnik Krasniqi"], sections: ["1H 11:50"], status: "WAITING_CLIENT" },
        }, {
          task_id: "task5", kind: "changed",
          before: { title: "Plan javor", slot: "", period: "PM", assignees: ["Arta"], sections: ["BLL"], start_date: null },
          after: { title: "Plan javor", slot: "", period: "AM", assignees: ["Arta"], sections: ["1H NO SLOT"], start_date: day },
        }, {
          task_id: "task6", kind: "rescheduled", date: "2026-10-26",
          before: { title: "Kërkesa", slot: "10:00", period: "AM", assignees: ["Arta"], sections: ["1H 10:00"], due_date: day },
          after: null, current_dates: { due_date: "2026-10-26" },
        }, {
          task_id: "period-only", kind: "changed",
          before: { title: "Vetëm periudha", slot: "10:00", period: "AM/PM", assignees: ["Arta"], sections: ["1H 10:00"] },
          after: { title: "Vetëm periudha", slot: "10:00", period: "PM", assignees: ["Arta"], sections: ["1H 10:00"] },
        }, {
          task_id: "report-date-only", kind: "rescheduled", date: "2026-10-26",
          before: { title: "Zhvendosje në arkiv", slot: "10:00", period: "AM", assignees: ["Arta"], sections: ["1H 10:00"] },
          after: null,
        }, {
          task_id: "absent", kind: "absent",
          before: { title: "Robot për xhama", slot: "10:00", period: "AM", assignees: ["Haris Shaqiri"], sections: ["1H 10:00"] },
          after: null,
        }],
      } })
    }
    return route.fulfill({ json: [] })
  })
  await page.goto(`/today-print-report?date=${day}`)
  await page.getByRole("link", { name: "Krahaso me planin e ruajtur" }).click()
  await expect(page).toHaveURL(new RegExp(`/today-plan-comparison\\?date=${day}$`))
  await expect(page.getByRole("heading", { name: "KRAHASIMI I 1H SHTYPIT" })).toBeVisible()
  await expect(page).toHaveTitle(/KRAHASIMI I 1H SHTYPIT/)
  const table = page.getByRole("table", { name: "Krahasimi i detyrave" })
  await expect(table.getByRole("columnheader")).toContainText(["Nr.", "KUSH", "DETYRA", "ÇFARË NDRYSHOI", "PLANI NË 16:30", "SOT"])
  await expect(page.getByText("7 detyra me ndryshime", { exact: true })).toBeVisible()
  await expect(table.getByRole("rowheader", { name: "Porosia", exact: true })).toHaveCount(0)
  await expect(table.getByRole("rowheader", { name: "Shtuar dhe mbyllur", exact: true })).toHaveCount(0)
  await expect(table.getByRole("rowheader", { name: "Detyra e përfunduar" })).toHaveCount(0)
  await expect(table.getByRole("rowheader", { name: "Detyra e mbyllur" })).toHaveCount(0)
  await expect(table.getByRole("rowheader", { name: "Zhvendosje në arkiv" })).toHaveCount(0)
  await expect(table.getByText("Report date", { exact: true })).toHaveCount(0)
  await expect(table.getByRole("rowheader")).toHaveText(["Katalogu", "Takimi", "Plan javor", "Kërkesa", "Vetëm periudha", "Fotot", "Robot për xhama"])
  const row = table.getByRole("row").filter({ hasText: "Katalogu" })
  await expect(row.locator(":scope > :nth-child(3)")).toHaveText("Katalogu")
  await expect(row.getByRole("rowheader")).toHaveCSS("background-color", "rgb(255, 255, 0)")
  const cells = row.getByRole("cell")
  expect((await cells.nth(0).boundingBox())!.width).toBeLessThanOrEqual(33)
  expect((await cells.nth(1).boundingBox())!.width).toBeLessThanOrEqual(49)
  await expect(cells.nth(0)).toHaveCSS("background-color", "rgb(255, 255, 0)")
  await expect(cells.nth(1)).toHaveCSS("background-color", "rgb(255, 255, 0)")
  await expect(cells.nth(2)).toHaveCSS("background-color", "rgba(0, 0, 0, 0)")
  await expect(cells.first()).toHaveText("1")
  await expect(cells.nth(1).locator("dt")).toHaveText(["Në plan", "Sot"])
  await expect(cells.nth(1).getByTitle("Arta Gashi")).toHaveText("AG")
  await expect(cells.nth(1).getByTitle("Arben Gashi")).toHaveText("AG")
  const changedLines = cells.nth(2).locator(":scope > div")
  const plannedLines = cells.nth(3).locator(":scope > div")
  const todayLines = cells.nth(4).locator(":scope > div")
  await expect(plannedLines).toHaveText(["AM", "10:00", ""])
  await expect(todayLines).toHaveText(["PM", "14:20", ""])
  await expect(changedLines).toHaveText(["AM/PM", "1H slot", "Assignee"])
  const firstLine = await plannedLines.nth(0).boundingBox()
  const secondLine = await plannedLines.nth(1).boundingBox()
  expect(secondLine!.y).toBeGreaterThan(firstLine!.y)
  expect((await todayLines.nth(1).boundingBox())!.y).toBe(secondLine!.y)
  expect((await changedLines.nth(1).boundingBox())!.y).toBe(secondLine!.y)
  for (const lines of [changedLines, plannedLines, todayLines]) {
    await expect(lines.first()).toHaveCSS("border-top-width", "0px")
    await expect(lines.nth(1)).toHaveCSS("border-top-width", "1px")
  }
  const periodOnly = table.getByRole("row").filter({ hasText: "Vetëm periudha" }).getByRole("cell")
  await expect(periodOnly).toHaveText(["5", "A", "AM/PM", "AM/PM", "PM"])
  await expect(periodOnly.nth(2).locator(":scope > div")).toHaveCSS("border-top-width", "0px")
  const rescheduled = table.getByRole("row").filter({ hasText: "Takimi" })
  await expect(rescheduled.getByRole("rowheader")).toHaveCSS("background-color", "rgb(203, 213, 225)")
  await expect(rescheduled.getByRole("cell").nth(2).locator(":scope > div")).toHaveText(["Due date", "Start date"])
  await expect(rescheduled.getByRole("cell").nth(3).locator(":scope > div")).toHaveText(["24.10.2026", "21.10.2026"])
  await expect(rescheduled.getByRole("cell").nth(4).locator(":scope > div")).toHaveText(["27.10.2026", "26.10.2026"])
  const added = table.getByRole("row").filter({ hasText: "Fotot" })
  await expect(added.getByRole("cell")).toHaveText(["6", "BK, HSH", "Shtuar sot", "—", "11:50 · PM · 1H"])
  await expect(added.getByRole("rowheader")).toHaveCSS("background-color", "rgb(226, 193, 91)")
  const reclassified = table.getByRole("row").filter({ hasText: "Plan javor" }).getByRole("cell")
  await expect(reclassified.nth(2).locator(":scope > div")).toHaveText(["Start date", "AM/PM", "Task Type"])
  await expect(reclassified.nth(3).locator(":scope > div")).toHaveText(["Pa datë", "PM", "BLL"])
  await expect(reclassified.nth(4).locator(":scope > div")).toHaveText(["23.10.2026", "AM", "1H"])
  const postponed = table.getByRole("row").filter({ hasText: "Kërkesa" }).getByRole("cell")
  await expect(postponed.nth(2)).toHaveText("Due date")
  await expect(postponed.nth(3)).toHaveText("23.10.2026")
  await expect(postponed.nth(4)).toHaveText("26.10.2026")
  const firstColumn = table.getByRole("columnheader", { name: "Nr.", exact: true })
  await page.setViewportSize({ width: 1280, height: 260 })
  await page.evaluate(() => window.scrollTo(0, document.documentElement.scrollHeight))
  await expect.poll(async () => Math.round((await firstColumn.boundingBox())!.y)).toBe(0)
  await page.evaluate(() => window.scrollTo(0, 0))
  await page.setViewportSize({ width: 390, height: 390 })
  const scrollRegion = page.getByRole("region", { name: "Ndryshimet e planit" })
  expect(await scrollRegion.evaluate(element => element.scrollWidth > element.clientWidth)).toBe(true)
  await scrollRegion.evaluate(element => { element.scrollTop = 80 })
  expect(await scrollRegion.evaluate(element => element.scrollTop)).toBeGreaterThan(0)
  await expect.poll(async () => Math.round((await firstColumn.boundingBox())!.y - (await scrollRegion.boundingBox())!.y)).toBe(1)
  const todayColumn = table.getByRole("columnheader", { name: "SOT", exact: true })
  await todayColumn.scrollIntoViewIfNeeded()
  await expect(todayColumn).toBeInViewport({ ratio: 0.95 })
  await page.setViewportSize({ width: 1280, height: 720 })
  const changeFilter = table.getByRole("button", { name: "Filtro sipas ndryshimit" })
  await expect(changeFilter).toBeVisible({ timeout: 3000 })
  await expect(table.getByRole("combobox", { name: "Filtro sipas ndryshimit" })).toHaveCount(0)
  const selectChange = async (label: string) => {
    await changeFilter.click()
    await page.getByRole("menuitemradio", { name: label, exact: true }).click()
  }
  await selectChange("Due date")
  await expect(table.getByRole("rowheader")).toHaveText(["Takimi", "Kërkesa"])
  await expect(rescheduled.getByRole("cell").nth(2).locator(":scope > div")).toHaveText(["Due date", "Start date"])
  await selectChange("Shtuar sot")
  await expect(table.getByRole("rowheader")).toHaveText(["Fotot"])
  await selectChange("Nuk shfaqet sot")
  await expect(table.getByRole("rowheader")).toHaveCount(0)
  await expect(table.getByText("S’ka detyra që përputhen me filtrin.")).toBeVisible()
  await selectChange("Mungesë")
  await expect(table.getByRole("rowheader")).toHaveText(["Robot për xhama"])
  await expect(table.getByRole("row").filter({ hasText: "Robot për xhama" }).getByRole("cell"))
    .toHaveText(["1", "HSH", "Mungesë", "10:00 · AM · 1H", "Mungesë"])
  await selectChange("Të gjitha")
  await expect(table.getByRole("rowheader")).toHaveCount(7)
  await expect(row).toHaveCSS("border-bottom-width", "2px")
  await expect(row).toHaveCSS("border-bottom-color", "rgb(0, 0, 0)")
  const isComparisonRequest = (request: { url(): string }) => new URL(request.url()).pathname.endsWith("/plan-comparison")
  savedAt = "2026-10-22T17:00:00+02:00"
  const restoredRequest = page.waitForRequest(isComparisonRequest, { timeout: 4000 })
  await page.evaluate(() => window.dispatchEvent(new PageTransitionEvent("pageshow", { persisted: true })))
  expect((await restoredRequest).method()).toBe("GET")
  await expect(table.getByRole("columnheader", { name: "PLANI NË 17:00" })).toBeVisible()
  await page.getByRole("link", { name: "Kthehu te 1H SHTYPI Today" }).click()
  await expect(page).toHaveURL(new RegExp(`/today-print-report\\?date=${day}$`))
  const reopenedRequest = page.waitForRequest(isComparisonRequest)
  await page.getByRole("link", { name: "Krahaso me planin e ruajtur" }).click()
  expect((await reopenedRequest).method()).toBe("GET")
  await page.goto(`/tomorrow-print-report?date=${day}`)
  await expect(page.frameLocator('iframe[title*="generated email"]').getByText("Saved report")).toBeVisible()
  await expect(page.getByRole("link", { name: "Krahaso me planin e ruajtur" })).toHaveCount(0)
})

test("ASIST GA report links load the requested date on all eight PrimeFlow pages", async ({ page }) => {
  const account = { id: "ga-date-test", email: "ga@example.test", full_name: "GA Date Test", role: "ADMIN", is_active: true }
  const day = "2026-10-23"
  const paths = [
    "/morning-report", "/after-break-report", "/meetings-report", "/m1-reporting-points",
    "/m2-reporting-points", "/m3-reporting-points", "/today-print-report", "/tomorrow-print-report",
  ]
  const writes: string[] = []
  await page.addInitScript(user => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, account)
  await page.route("**/api/**", route => {
    const request = route.request()
    const pathname = new URL(request.url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: account })
    if (pathname.endsWith("/generate")) writes.push(pathname)
    if (paths.some(path => pathname === `/api${path}` || pathname === `/api${path}/snapshot`)) {
      return route.fulfill({ status: 404, json: { detail: "No archived report" } })
    }
    return route.fulfill({ json: [] })
  })
  for (const path of paths) {
    const endpoint = `/api${path}${path.endsWith("print-report") ? "/snapshot" : ""}`
    const request = page.waitForRequest(req => new URL(req.url()).pathname === endpoint)
    await page.goto(`${path}?date=${day}`)
    const url = new URL((await request).url())
    expect(url.searchParams.get("report_date"), path).toBe(day)
  }
  expect(writes).toEqual([])
})

for (const [path, api, isGa] of [
  ["ga-ka-notes", "ga-notes", true],
  ["ga-ka-notes", "ga-notes", false],
  ["next-week-plan", "plan-notes", true],
  ["next-week-plan", "plan-notes", false],
] as const) {
  test(`${path} shows note fields ${isGa ? "by default for GA" : "on demand for other users"}`, async ({ page }) => {
    const user = { id: "notes-user", full_name: "Notes user", email: isGa && path === "ga-ka-notes" ? "ga@primexeu.com" : "notes@example.test",
      username: isGa && path === "next-week-plan" ? "gane.arifaj" : "notes-user", role: isGa ? "STAFF" : "ADMIN", is_active: true }
    const template = "\n\n\nDL:\nAM/PM:\nLL:\nSIMBOLI:"
    const noteText = "Shënim i ri për planin\nDërgo raportin te ekipi."
    const formattedNote = path === "ga-ka-notes" ? "SHËNIM I RI PËR PLANIN\nDërgo raportin te ekipi." : noteText
    const saved: string[] = []
    if (path === "ga-ka-notes" && !isGa) {
      await page.addInitScript(() => {
        class MockSpeechRecognition {
          onresult?: (event: unknown) => void
          start() {
            const results: unknown[] = []
            window.addEventListener("test-dictation", (event) => {
              results.push(Object.assign([{ transcript: (event as CustomEvent<string>).detail }], { isFinal: true }))
              this.onresult?.({ resultIndex: results.length - 1, results })
            })
          }
          stop() {}
        }
        Object.defineProperty(window, "SpeechRecognition", { value: MockSpeechRecognition })
      })
    }
    await page.addInitScript(account => {
      localStorage.setItem("primex_access_token", "test-only-browser-token")
      localStorage.setItem("primex_user", JSON.stringify(account))
    }, user)
    await page.route("**/api/**", route => {
      const request = route.request()
      const pathname = new URL(request.url()).pathname
      if (pathname === "/api/auth/me") return route.fulfill({ json: user })
      if (pathname === "/api/marker-comments") return route.fulfill({ json: { items: [] } })
      if (pathname === `/api/${api}` && request.method() === "POST") {
        const { content } = request.postDataJSON()
        saved.push(content)
        const timestamp = new Date().toISOString()
        return route.fulfill({ status: 201, json: { id: "new-note", content, status: "OPEN", note_type: "GA",
          created_at: timestamp, updated_at: timestamp, start_date: timestamp, attachments: [] } })
      }
      return route.fulfill({ json: [] })
    })

    await page.goto(`/${path}`)
    const composer = page.locator('[data-slot="card"]').filter({ has: page.getByText("New Note", { exact: true }) })
    const text = composer.getByRole("textbox").first()
    const save = composer.getByRole("button", { name: "Save note" })
    const fields = composer.getByRole("button", { name: "Show note fields" })
    const undoFields = composer.getByRole("button", { name: "Undo note fields" })
    await expect(text).toHaveValue(isGa ? template : "")
    await expect(text).toHaveAttribute("rows", "7")
    if (!isGa) {
      await fields.focus()
      await page.keyboard.press("Enter")
      await expect(text).toHaveValue(template)
      await expect(text).toBeFocused()
      await undoFields.click()
      await expect(text).toHaveValue("")
      await fields.click()
      await expect(text).toHaveValue(template)
    } else {
      await expect(fields).toHaveCount(0)
    }
    await save.click()
    await expect(page.getByText("Content is required", { exact: true })).toBeVisible()
    expect(saved).toEqual([])
    await text.focus()
    expect(await text.evaluate((element: HTMLTextAreaElement) => element.selectionStart)).toBe(0)
    await page.keyboard.insertText(noteText)
    await expect(text).toHaveValue(formattedNote + template)
    await save.click()
    await expect(text).toHaveValue(isGa ? template : "")
    expect(saved).toEqual([formattedNote + template])

    if (!isGa) {
      await text.fill(`${noteText}\nDL: 08:00`)
      await fields.click()
      await expect(text).toHaveValue(`${formattedNote}\nDL: 08:00\n\n\nAM/PM:\nLL:\nSIMBOLI:`)
      await undoFields.click()
      await expect(text).toHaveValue(`${formattedNote}\nDL: 08:00`)
      await fields.click()
      await text.fill(`${noteText}\nDL: 08:00\n\n\nAM/PM: AM\nLL:\nSIMBOLI:`)
      await undoFields.click()
      await expect(text).toHaveValue(`${formattedNote}\nDL: 08:00\n\n\nAM/PM: AM`)
      await text.fill(noteText)
      await save.click()
      await expect(text).toHaveValue("")
      expect(saved).toEqual([formattedNote + template, formattedNote])
      await expect(fields).toBeEnabled()
    }
    if (path === "ga-ka-notes" && !isGa) {
      const dictation = composer.getByRole("group", { name: "Diktimi" })
      const voice = dictation.getByRole("button", { name: "Dikto tekst" })
      await expect(dictation.getByRole("button", { name: "Mira me komanda" })).toBeVisible()
      await text.focus()
      await voice.click()
      await page.evaluate(() => {
        window.dispatchEvent(new CustomEvent("test-dictation", { detail: "raporti" }))
        window.dispatchEvent(new CustomEvent("test-dictation", { detail: "i shitjeve" }))
      })
      await expect(text).toHaveValue("RAPORTI I SHITJEVE")
      await text.press("Enter")
      await page.evaluate(() => window.dispatchEvent(new CustomEvent("test-dictation", { detail: "Dërgo raportin." })))
      await expect(text).toHaveValue("RAPORTI I SHITJEVE\nDërgo raportin.")
      await dictation.getByRole("button", { name: "Ndalo diktimin" }).click()
    }
  })
}

test("PX Notes expands the saved summary and opens the original email separately", async ({ page }) => {
  const user = { id: "note-test-admin", full_name: "Notes admin", email: "admin@example.test", role: "ADMIN", is_active: true }
  const originalEmailUrl = "https://outlook.office.com/mail/deeplink/read/test"
  const manualEmailUrl = "https://mail.yandex.com/#message/123"
  const email = { id: "px-mail", title: "EM IT: 10:00", subject: "FW: Porosia", sender: "Drita <drita@example.test>", summary: "Klienti kërkon konfirmim.\n1) Verifiko porosinë.", original_email_url: originalEmailUrl,
    mailbox: "it@forestdream.de", internet_message_id: "<porosia+1@example.test>" }
  const timestamp = new Date().toISOString()
  const note = { status: "OPEN", note_type: "GA", created_at: timestamp, start_date: timestamp, updated_at: timestamp, attachments: [] }
  let requests = 0
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname === "/api/marker-comments") return route.fulfill({ json: { items: [] } })
    if (pathname === "/api/ga-notes") return route.fulfill({ json: [
      { ...note, id: email.id, content: "Saved original email", knowledge_type: "IT_MAIL", email_preview: email },
      { ...note, id: "manual-mail", content: `EM GA: 09:50 STD-STAUD\nKontrollo dokumentet.\nEmail origjinal: ${manualEmailUrl}` },
      { ...note, id: "ordinary", content: "Ordinary PX note" },
    ] })
    if (pathname === "/api/ga-notes/px-mail/email") {
      requests++
      return route.fulfill({ json: { ...email, body: "Complete source email" } })
    }
    return route.fulfill({ json: [] })
  })

  await page.goto("/ga-ka-notes")
  const ordinaryNote = page.getByRole("row").filter({ hasText: "Ordinary PX note" })
  await expect(ordinaryNote).toBeVisible()
  await expect(ordinaryNote.getByRole("img", { name: "Email", exact: true })).toHaveCount(0)
  for (const title of [email.title, "EM GA: 08:00 STD-STAUD"]) {
    const row = page.getByRole("row").filter({ hasText: title })
    const icon = row.getByRole("img", { name: "Email", exact: true })
    await expect(icon).toBeVisible()
    await expect(icon).toHaveCSS("width", "36px")
    await expect(icon).toHaveCSS("color", "rgb(20, 83, 45)")
    const iconBox = (await icon.boundingBox())!
    const titleBox = (await row.getByText(title, { exact: true }).boundingBox())!
    const cellBox = (await row.getByRole("cell").nth(1).boundingBox())!
    expect(Math.abs(iconBox.y - cellBox.y - 8)).toBeLessThanOrEqual(1)
    expect(Math.abs(iconBox.x - cellBox.x - 8)).toBeLessThanOrEqual(1)
    expect(iconBox.y + iconBox.height).toBeLessThanOrEqual(titleBox.y)
  }
  await page.getByRole("combobox", { name: "Content" }).click()
  await page.getByRole("option", { name: "Emails", exact: true }).click()
  await expect(page.getByText("Ordinary PX note", { exact: true })).toBeHidden()
  const content = page.locator("#ga-note-content-px-mail")
  await expect(content).toContainText(email.title)
  const forwardLabel = content.locator("summary strong + span")
  await expect(forwardLabel).toHaveText("Forward")
  await expect(forwardLabel).toHaveCSS("display", "block")
  await expect(content.getByText(email.subject, { exact: false })).toBeHidden()
  await expect(content.getByText(email.sender, { exact: false })).toBeHidden()
  await expect(page.getByText("Saved original email", { exact: true })).toBeHidden()
  expect(requests).toBe(0)
  await content.getByLabel("Hap detajet e shënimit").click()
  await expect(content.getByLabel("Detajet e shënimit", { exact: true })).toHaveText(email.summary)
  await expect(content.getByText("Complete source email")).toBeHidden()
  const originalLink = content.getByRole("link", { name: "Hap emailin origjinal" })
  await expect(originalLink).toHaveAttribute("href", originalEmailUrl)
  await expect(originalLink).toHaveAttribute("target", "_blank")
  await expect(content.getByRole("link", { name: "Hap në Outlook Classic" })).toHaveAttribute(
    "href", "primeflow-outlook://message/it%40forestdream.de/%3Cporosia%2B1%40example.test%3E",
  )
  await page.context().route(originalEmailUrl, route => route.fulfill({ body: "Mailbox fixture" }))
  const opened = page.waitForEvent("popup")
  await originalLink.click()
  const mailbox = await opened
  await expect(mailbox).toHaveURL(originalEmailUrl)
  await mailbox.close()
  expect(requests).toBe(0)
  await content.getByLabel("Mbyll detajet e shënimit").click()
  await expect(content.getByText("Klienti kërkon konfirmim.", { exact: false })).toBeHidden()
  const manual = page.locator("#ga-note-content-manual-mail")
  await expect(manual.getByText("EM GA: 08:00 STD-STAUD")).toBeVisible()
  await expect(manual.getByText("Kontrollo dokumentet.")).toBeHidden()
  await manual.getByLabel("Hap detajet e shënimit").click()
  await expect(manual.getByText("Kontrollo dokumentet.")).toBeVisible()
  await expect(manual.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", manualEmailUrl)
  await expect(manual).not.toContainText(manualEmailUrl)
})

test("M1 keeps a legacy email linked when no summary was saved", async ({ page }) => {
  const user = { id: "note-test-admin", full_name: "Report admin", email: "admin@example.test", role: "ADMIN", is_active: true }
  const point = "(GA) NOTES TE REJA ( NOT DISSCUSED)?"
  const recipients = { to: [], cc: [], bcc: [] }
  const email = { id: "old-import", title: "EM IT: 10:00", subject: "Porosia", sender: "Drita <drita@example.test>", original_email_url: "https://outlook.office.com/mail/deeplink/read/old" }
  let emailRequests = 0
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const path = new URL(route.request().url()).pathname
    if (path === "/api/auth/me") return route.fulfill({ json: user })
    if (path.endsWith("/morning-report/settings")) return route.fulfill({ json: {
      is_active: true, timezone: "Europe/Tirane", weekdays: [1, 2, 3, 4, 5], recipients,
    } })
    if (path.endsWith("/morning-report")) return route.fulfill({ json: {
      id: "old-report", status: "DRAFT", report_date: "2026-11-24", subject: "Morning report", recipients,
      sections: [{ section_key: point, title: point, body: [
        "NOTES:", "+----+------+----------------------------+------+-------+",
        "| NR | DISK | NOTE                       | FROM | TIME  |",
        "+----+------+----------------------------+------+-------+",
        "| 1  | NO   | Saved original email text  | -    | 10:00 |",
        "+----+------+----------------------------+------+-------+",
        "| 2  | NO   | EM GA: 09:50 STD-STAUD Kontrollo dokumentet. | GA | 10:04 |",
        "+----+------+----------------------------+------+-------+",
      ].join("\n") }],
      note_emails: { "1": email },
      note_email_headings: { "2": { original: "EM GA: 09:50 STD-STAUD", title: "EM GA: 08:00 STD-STAUD" } },
    } })
    if (path.endsWith("/ga-notes/old-import/email")) {
      emailRequests++
      return route.fulfill({ json: { ...email, body: "Full original email text" } })
    }
    return route.fulfill({ json: [] })
  })

  await page.goto("/morning-report")
  const row = page.getByRole("row").filter({ hasText: email.title })
  await expect(row.getByText(email.subject, { exact: false })).toBeHidden()
  await expect(row.getByText(email.sender, { exact: false })).toBeHidden()
  await expect(page.getByText("Saved original email text")).toBeHidden()
  expect(emailRequests).toBe(0)
  await row.locator("summary").click()
  await expect(row.getByText("Ky shënim nuk ka përmbledhje të ruajtur.")).toBeVisible()
  await expect(row.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", email.original_email_url)
  await expect(row.getByText("Full original email text")).toBeHidden()
  expect(emailRequests).toBe(0)
  await row.locator("summary").press("Enter")
  await expect(row.getByText("Ky shënim nuk ka përmbledhje të ruajtur.")).toBeHidden()
  const manual = page.getByRole("row").filter({ hasText: "EM GA: 08:00 STD-STAUD" })
  await expect(manual.getByText("Kontrollo dokumentet.")).toBeHidden()
  await manual.getByLabel("Hap detajet e shënimit").click()
  await expect(manual.getByText("Kontrollo dokumentet.")).toBeVisible()
})

test("M1 inbox shows the subject and expands only the selected email", async ({ page }) => {
  const user = { id: "mail-test-admin", full_name: "Report admin", email: "admin@example.test", role: "ADMIN", is_active: true }
  const recipients = { to: [], cc: [], bcc: [] }
  const emailSection = "(GA) DET NGA EMAILS TE REJA"
  const sources = [
    { source: "info-px", title: "EM INFO PX" },
    { source: "it", title: "EM IT" },
    { source: "px-eu", title: "EM PX EU" },
  ]
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const url = new URL(route.request().url())
    if (url.pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (url.pathname.endsWith("/morning-report/settings")) return route.fulfill({ json: {
      is_active: true, timezone: "Europe/Tirane", weekdays: [1, 2, 3, 4, 5], recipients,
    } })
    if (url.pathname.endsWith("/morning-report")) return route.fulfill({ json: {
      id: "mail-draft", status: "DRAFT", report_date: "2026-11-24", subject: "Morning report", recipients,
      sections: [{ section_key: emailSection, title: "EMAILS TE REJA?", body: "" }],
    } })
    if (url.pathname.endsWith("/microsoft-mail/sync")) {
      const source = url.searchParams.get("source")
      expect(sources.some(mailbox => mailbox.source === source)).toBe(true)
      expect(url.searchParams.get("m1_draft_id")).toBe("mail-draft")
      return route.fulfill({ json: {
        configured: true, connected: true, messages: [{
          id: "message", subject: `Subject ${source}`, sender: "Sender <sender@example.test>",
          received_at: "09:08",
          original_email_url: source === "it" ? "https://outlook.office.com/mail/deeplink/read/test" : undefined,
          body: `Full email ${source}\n${"Second line\n".repeat(100)}`,
        }],
      } })
    }
    return route.fulfill({ json: [] })
  })

  await page.goto("/morning-report")
  await expect(page.getByText("1. EMAILS TE REJA?", { exact: true })).toBeVisible()
  await expect(page.getByRole("heading", { name: /Yandex/ })).toHaveCount(0)
  for (const { source, title } of sources) {
    const row = page.getByRole("row").filter({ hasText: `Subject ${source}` })
    await expect(row.getByText(`${title}: 09:08`, { exact: true })).toBeVisible()
    await expect(row.getByText("Sender <sender@example.test>", { exact: true })).toBeVisible()
    const fullEmail = page.getByText(`Full email ${source}`)
    await expect(fullEmail).toBeHidden()
    await row.getByRole("button", { name: `Hap emailin: Subject ${source}` }).press("Enter")
    await expect(fullEmail).toBeVisible()
    if (source === "it") {
      await expect(page.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", "https://outlook.office.com/mail/deeplink/read/test")
    }
    await expect.poll(() => fullEmail.evaluate(element => element.scrollHeight > element.clientHeight && getComputedStyle(element).overflowY === "auto")).toBe(true)
    const collapse = row.getByRole("button", { name: `Mbyll emailin: Subject ${source}` })
    await expect(collapse).toHaveAttribute("aria-expanded", "true")
    await collapse.click()
    await expect(fullEmail).toBeHidden()
  }
})

test("M2 opens saved HOMEFACE messages without a mailbox connection", async ({ page }) => {
  const user = { id: "m2-archive-user", full_name: "Report reader", email: "staff@example.test", role: "STAFF", is_active: true }
  const emailSection = "(GA) EMAILS TE REJA?"
  const requests: string[] = []
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const url = new URL(route.request().url())
    if (url.pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (url.pathname.endsWith("/after-break-report")) return route.fulfill({ json: {
      id: "m2-archive", status: "SENT", report_date: "2026-11-24", subject: "M2",
      recipients: { to: [], cc: [], bcc: [] },
      sections: [{ section_key: emailSection, title: emailSection, body: "Email-et e pranuara." }],
      generated_snapshot: { new_email_mailboxes: {
        hf: { configured: true, connected: true, messages: [{
          id: "old", subject: "Saved subject", sender: "Old sender", received_at: "09:00",
          body: "Saved message body", original_email_url: "https://mail.yandex.com/#message/123",
        }] },
      } },
    } })
    if (url.pathname.includes("/microsoft-mail/")) requests.push(url.pathname + url.search)
    return route.fulfill({ json: [] })
  })

  await page.goto("/after-break-report")
  await expect(page.getByRole("heading", { name: "EM HF · Arkiv" })).toBeVisible()
  await page.getByRole("button", { name: "Hap emailin: Saved subject" }).click()
  await expect(page.getByText("Saved message body")).toBeVisible()
  await expect(page.getByRole("button", { name: "Rifresko" })).toHaveCount(0)
  await expect(page.getByRole("link", { name: "Hap emailin origjinal" })).toHaveCount(0)
  expect(requests.every(url => url.endsWith("/status"))).toBe(true)
})

test("M2 filters due dates, colors 08:00 by status and saves task explanations by task ID", async ({ page }) => {
  const user = { id: "m2-editor", full_name: "Report editor", email: "editor@example.test", role: "STAFF", is_active: true }
  const table = (caption: string, columns: string[], ...rows: string[][]) =>
    [caption + ":", "+---+", "| " + columns.join(" | ") + " |", "+---+",
      ...rows.flatMap(values => ["| " + values.join(" | ") + " |", "+---+"])].join("\n")
  const task = { row_number: "1", task_id: "test-task", title: "Test task", assignees: "EF", reason: "-", comment: "Discord note" }
  const continued = { row_number: "4", task_id: "continued-task", title: "Continued task", assignees: "EF",
    reason: "-", comment: "EF: Ka vazhduar.", continued_only: true }
  const key = "DET TE PAKRYERA, 08:00/DEADLINE"
  const title = "STATUSI I DET 08:00/DEADLINE/DUE DATE SOT"
  const ga = "GA MBYLLJA E DET"
  const submitted: unknown[] = []
  const draft = () => ({
    id: "draft", status: "DRAFT", report_date: "2026-11-24", subject: "M2",
    recipients: { to: [], cc: [], bcc: [] }, unfinished_task_explanations: [task, continued],
    sections: [
      { section_key: key, title, body: table(title,
        ["NR", "KUSH", "STATUS", "LLOJI", "TITULLI", "DUE DATE", "PROGRESI", "ARSYEJA", "KOMENT"],
        ["1", "EF", "IN_PROGRESS", "08:00", "Test task", "SOT", "IN PROGRESS", task.reason, task.comment],
        ["2", "RA", "TODO", "DEADLINE / 08:00", "Deadline this week", "27.11.2026", "TODO", "-", "-"],
        ["3", "DV", "DONE", "DEADLINE", "Deadline next week", "04.12.2026", "DONE", "-", "-"],
        ["4", "EF", "IN_PROGRESS", "08:00", "Continued task", "SOT", "IN PROGRESS", continued.reason, continued.comment]) },
      { section_key: ga, title: ga, body: [
        table("TODO", ["NR", "KUSH", "LLOJI", "TITULLI", "BZ ME"], ["1", "GA", "SYS", "Long task title", "OH"]),
        table("IN PROGRESS", ["NR", "KUSH", "LLOJI", "TITULLI", "BZ ME"], ["1", "GA", "PRJK", "Another task", "DV / LV / EP"]),
        table("DONE", ["NR", "KUSH", "LLOJI", "TITULLI", "BZ ME"], ["1", "GA", "SYS", "Short", "HS"]),
        table("LATE", ["NR", "KUSH", "LLOJI", "T/Y/O", "TITULLI", "BZ ME"], ["1", "-", "-", "-", "(Asnje detyre)", "-"]),
      ].join("\n\n") },
    ],
  })
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const endpoint = new URL(route.request().url()).pathname
    if (endpoint === "/api/auth/me") return route.fulfill({ json: user })
    if (endpoint.endsWith("/after-break-report/draft")) {
      const changes = route.request().postDataJSON().unfinished_explanations
      submitted.push(changes)
      Object.assign(task, changes["test-task"])
      return route.fulfill({ json: draft() })
    }
    if (endpoint.endsWith("/after-break-report")) return route.fulfill({ json: draft() })
    return route.fulfill({ json: [] })
  })
  await page.goto("/after-break-report")
  const dueFilter = page.getByRole("combobox", { name: "Filtro sipas datës së afatit" })
  const today = page.getByRole("row").filter({ hasText: "Test task" })
  const thisWeek = page.getByRole("row").filter({ hasText: "Deadline this week" })
  const nextWeek = page.getByRole("row").filter({ hasText: "Deadline next week" })
  const continuedRow = page.getByRole("row").filter({ hasText: "Continued task" })
  const toggle = page.getByRole("button", { name: /detyrat që kanë vazhduar/ })
  await expect(continuedRow).toHaveCount(0)
  await expect(toggle).toHaveAttribute("aria-expanded", "false")
  await toggle.click()
  await expect(continuedRow).toBeVisible()
  await expect(toggle).toHaveAttribute("aria-expanded", "true")
  await toggle.click()
  await expect(continuedRow).toHaveCount(0)
  await expect(today).toHaveClass(/bg-yellow-100/)
  await expect(today.getByRole("cell", { name: "SOT", exact: true })).toHaveClass(/bg-red-600/)
  await expect(thisWeek.getByRole("cell", { name: "27.11.2026", exact: true })).not.toHaveClass(/bg-red-600/)
  await expect(thisWeek).toHaveClass(/bg-red-600/)
  await expect(nextWeek).toHaveClass(/bg-green-100/)
  await dueFilter.selectOption("today")
  await expect(today).toBeVisible()
  await expect(thisWeek).toHaveCount(0)
  await expect(nextWeek).toHaveCount(0)
  await dueFilter.selectOption("other")
  await expect(today).toHaveCount(0)
  await expect(thisWeek).toBeVisible()
  await expect(nextWeek).toBeVisible()
  await dueFilter.selectOption("all")
  const hideTask = today.getByRole("button", { name: "Fshih detyrën: Test task" })
  await expect(hideTask).toHaveText("−")
  await expect(today.getByRole("cell").last().getByRole("button")).toHaveText("−")
  await hideTask.press("Enter")
  const showTask = page.getByRole("button", { name: "Shfaq detyrën 1", exact: true })
  const foldedTask = page.getByRole("row").filter({ has: showTask })
  await expect(showTask).toHaveText("+")
  await expect(showTask).toHaveAttribute("aria-expanded", "false")
  await expect(foldedTask.getByRole("cell").last().getByRole("button")).toHaveText("+")
  await expect(foldedTask.getByRole("cell")).toHaveText(["", "+"])
  await expect(today).toHaveCount(0)
  await expect(today.getByRole("textbox")).toHaveCount(0)
  await expect(thisWeek.getByRole("cell", { name: "27.11.2026", exact: true })).toBeVisible()
  await expect(dueFilter).toBeVisible()
  await dueFilter.selectOption("today")
  await expect(showTask).toBeVisible()
  await showTask.click()
  await expect(hideTask).toHaveAttribute("aria-expanded", "true")
  await expect(today.getByRole("textbox")).toHaveValue("Discord note")
  await expect(dueFilter).toHaveValue("today")
  await dueFilter.selectOption("all")
  const headers = page.getByRole("columnheader", { name: "BZ ME", exact: true })
  await expect(headers).toHaveCount(4)
  const columns = await headers.evaluateAll(cells => cells.map(cell => ({
    previous: cell.previousElementSibling?.textContent?.trim(),
    width: cell.getBoundingClientRect().width,
  })))
  expect(columns.map(column => column.previous)).toEqual(["LLOJI", "LLOJI", "LLOJI", "LLOJI"])
  expect(Math.max(...columns.map(column => column.width))).toBeLessThan(80)
  await expect(page.getByRole("row").filter({ hasText: "Long task title" }).getByRole("cell")).toHaveText(["1", "GA", "SYS", "OH", "Long task title"])
  await expect(page.getByRole("row").filter({ hasText: "Another task" }).getByRole("cell")).toHaveText(["1", "GA", "PRJK", "DV / LV / EP", "Another task"])
  const reason = page.getByRole("combobox", { name: "Arsyeja për Test task (EF)" })
  const comment = page.getByRole("textbox", { name: "Komenti për Test task (EF)" })
  await expect(comment).toHaveValue("Discord note")
  await reason.selectOption({ label: "Tjetër" })
  await expect.poll(() => submitted.length).toBe(1)
  await comment.fill("Manual comment")
  await comment.press("Tab")
  await expect.poll(() => submitted).toEqual([
    { "test-task": { reason: "Tjetër" } },
    { "test-task": { comment: "Manual comment" } },
  ])
  continued.continued_only = false
  await page.reload()
  await expect(reason).toHaveValue("Tjetër")
  await expect(comment).toHaveValue("Manual comment")
  await expect(toggle).toHaveCount(0)
  await continuedRow.getByRole("button", { name: "Fshih detyrën: Continued task" }).click()
  await expect(continuedRow.getByRole("textbox")).toHaveCount(0)
  await expect(comment).toHaveValue("Manual comment")
  await page.getByRole("button", { name: "Shfaq detyrën 4", exact: true }).click()
  await expect(continuedRow.getByRole("textbox")).toBeVisible()
})

test("M1 preserves edits and refreshed symbol tables when saving report details", async ({ page }) => {
  const user = { id: "m1-test-admin", full_name: "Report admin", email: "admin@example.test", role: "ADMIN", is_active: true }
  const recipients = { to: ["admin@example.test"], cc: [], bcc: [] }
  const physicalSection = { section_key: "FIZIKISHT ME GA?", title: "FIZIKISHT ME GA?", body: "FG:GA DEVICES" }
  const gaSection = {
    section_key: "GA/HV/DV TASKS",
    title: "GA/HV/DV TASKS",
    body: [
      "GA TASKS:", "+---+", "| NR | KUSH | LLOJI | STATUS | T/Y/O | TITULLI | BZ ME |", "+---+",
      "| 1 | GA | SYS | TODO | - | Invoice payment | OH |", "+---+",
    ].join("\n"),
  }
  const draft = {
    id: "draft", status: "SENT", report_date: "2026-11-23", subject: "Morning report", recipients,
    sections: [{ title: "First report point", body: "Report content" }, physicalSection, gaSection, {
      section_key: "DET 08:00/DL AM",
      title: "DET 08:00/DL AM/DUE SOT",
      body: [
        "DET 08:00/DL AM/DUE SOT:", "+---+",
        "| NR | KUSH | LLOJI | STATUS | TITULLI | DUE DATE | PROGRESI | KOMENT |", "+---+",
        "| 5 | GA | DEADLINE / 08:00 | DONE | Completed early task | SOT | DONE | - |", "+---+",
        "| 2 | GA | 08:00 | TODO | Later priority | 24.11.2026 | TODO | - |", "+---+",
        "| 1 | GA | DEADLINE / 08:00 | IN_PROGRESS | Morning priority | SOT | IN PROGRESS | - |", "+---+",
        "| 3 | GA | DEADLINE | TODO | Deadline next week | 24.11.2026 | TODO | - |", "+---+",
        "| 4 | GA | DEADLINE | TODO | Deadline today | SOT | TODO | - |", "+---+",
      ].join("\n"),
    }],
  }
  await page.addInitScript((account) => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", (route) => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname.endsWith("/morning-report/settings")) return route.fulfill({ json: {
      is_active: true, timezone: "Europe/Tirane", weekdays: [1, 2, 3, 4, 5], recipients,
    } })
    if (pathname.endsWith("/morning-report")) return route.fulfill({ json: draft })
    if (pathname.endsWith("/morning-report/draft") && route.request().method() === "PATCH") return route.fulfill({ json: {
      ...draft, subject: "Edited subject",
      sections: [draft.sections[0], { ...physicalSection, body: "(Asnje detyre)" }],
    } })
    return route.fulfill({ json: [] })
  })

  await page.goto("/morning-report")
  const toggle = page.locator("summary").filter({ hasText: "Menaxhimi i raportit dhe email-it" })
  const point = page.getByText("1. First report point", { exact: true })
  const symbols = page.getByRole("button", { name: "Simbolet e detyrave" })
  const status = page.getByText("Sent to", { exact: true })
  await expect(point).toBeVisible()
  const morningPriority = page.getByRole("row").filter({ hasText: "Morning priority" })
  const laterPriority = page.getByRole("row").filter({ hasText: "Later priority" })
  const dueFilter = page.getByRole("combobox", { name: "Filtro sipas datës së afatit" })
  await expect(morningPriority).toHaveClass(/bg-red-600/)
  await expect(page.getByRole("row").filter({ hasText: "Completed early task" })).toHaveClass(/bg-green-100/)
  await expect(page.getByRole("row").filter({ hasText: /Morning priority|Later priority|Deadline today|Deadline next week/ }))
    .toHaveText([/Morning priority/, /Later priority/, /Deadline today/, /Deadline next week/])
  await expect(laterPriority).toHaveClass(/bg-pink-200/)
  await expect(morningPriority.getByRole("cell", { name: "SOT", exact: true })).toHaveClass(/bg-red-600/)
  await expect(laterPriority.getByRole("cell", { name: "24.11.2026", exact: true })).not.toHaveClass(/bg-red-600/)
  await dueFilter.selectOption("today")
  const priorityTable = morningPriority.locator("xpath=ancestor::table")
  await expect(priorityTable.locator("tbody tr").last()).toContainText("Completed early task")
  await expect(laterPriority).toHaveCount(0)
  const hidePriority = morningPriority.getByRole("button", { name: "Fshih detyrën: Morning priority" })
  await expect(hidePriority).toHaveText("−")
  await expect(morningPriority.getByRole("cell").last().getByRole("button")).toHaveText("−")
  await hidePriority.press("Enter")
  const showPriority = page.getByRole("button", { name: "Shfaq detyrën 1", exact: true })
  await expect(showPriority).toHaveText("+")
  await expect(showPriority).toHaveAttribute("aria-expanded", "false")
  await expect(page.getByText("4. DET 08:00/DL AM/DUE SOT", { exact: true })).toBeVisible()
  await expect(point).toBeVisible()
  await expect(morningPriority).toHaveCount(0)
  await expect(page.getByRole("row").filter({ hasText: "Deadline today" }).getByRole("cell", { name: "TODO" })).toBeVisible()
  await expect(dueFilter).toBeVisible()
  await showPriority.click()
  await expect(hidePriority).toHaveAttribute("aria-expanded", "true")
  await expect(morningPriority.getByRole("cell", { name: "IN PROGRESS", exact: true })).toBeVisible()
  await expect(dueFilter).toHaveValue("today")
  await dueFilter.selectOption("other")
  await expect(morningPriority).toHaveCount(0)
  await expect(laterPriority).toBeVisible()
  await dueFilter.selectOption("all")
  const bzHeader = page.getByRole("columnheader", { name: "BZ ME", exact: true })
  await expect(bzHeader).toBeVisible()
  expect(await bzHeader.evaluate(cell => cell.previousElementSibling?.textContent?.trim())).toBe("LLOJI")
  expect(await bzHeader.evaluate(cell => cell.getBoundingClientRect().width)).toBeLessThan(80)
  await expect(page.getByRole("row").filter({ hasText: "Invoice payment" }).getByRole("cell"))
    .toHaveText(["1", "GA", "SYS", "OH", "-", "Invoice payment"])
  await expect(symbols).toBeHidden()
  await expect(status).toBeHidden()
  await expect(toggle.getByText("+", { exact: true })).toBeVisible()

  await toggle.press("Enter")
  await expect(toggle.getByText("−", { exact: true })).toBeVisible()
  await expect(symbols).toBeVisible()
  await expect(page.getByText("Automatic Send", { exact: true })).toBeVisible()
  await expect(status).toBeVisible()
  const subject = page.getByPlaceholder("Generate a draft first")
  await subject.fill("Edited subject")

  await toggle.click()
  await expect(point).toBeVisible()
  await expect(status).toBeHidden()
  await toggle.click()
  await expect(subject).toHaveValue("Edited subject")

  const physicalTask = page.getByText("FG: GA DEVICES", { exact: true })
  await expect(physicalTask).toBeVisible()
  const saved = page.waitForResponse(response => response.url().endsWith("/morning-report/draft") && response.request().method() === "PATCH")
  await page.getByRole("button", { name: "Save", exact: true }).click()
  expect((await saved).ok()).toBe(true)
  await expect(page.getByText("Draft saved", { exact: true })).toBeVisible()
  await expect(physicalTask).toBeVisible()
})

for (const [pagePath, report] of [["morning-report", "M1"], ["after-break-report", "M2"]] as const) {
  test(`${report} shows Discord comment time and opens its files`, async ({ page }) => {
    const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Test owner", email: "owner@example.test", role: "STAFF", is_active: true }
    const day = "2026-11-23"
    const url = "https://cdn.discordapp.com/attachments/2/4/screenshot.png?ex=test"
    let previewConfigured = true
    await page.addInitScript(({ user }) => {
      localStorage.setItem("primex_access_token", "test-only-browser-token")
      localStorage.setItem("primex_user", JSON.stringify(user))
    }, { user })
    await page.route(url, (route) => route.fulfill({
      contentType: "image/svg+xml", body: '<svg xmlns="http://www.w3.org/2000/svg" width="16" height="16"><rect width="16" height="16" fill="blue"/></svg>',
    }))
    await page.route("**/api/**", async (route) => {
      const request = new URL(route.request().url())
      if (request.pathname === "/api/auth/me") return route.fulfill({ json: user })
      if (request.pathname.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
      if (request.pathname.endsWith("/discord/ga-replies/attachments")) {
        const reaction = request.searchParams.get("source") === "reaction"
        expect(Object.fromEntries(request.searchParams)).toEqual(reaction
          ? { report, report_date: day, message_id: "5", source: "reaction" }
          : { report, report_date: day, message_id: "3" })
        expect(route.request().headers().authorization).toBe("Bearer test-only-browser-token")
        if (!previewConfigured) return route.fulfill({ status: 424, json: {
          detail: { code: "discord_preview_not_configured", message: "Ky server nuk ka të konfiguruar botin e Discord për pamjen paraprake." },
        } })
        return route.fulfill({ json: [{ url, filename: "screenshot.png", image: true }] })
      }
      if (request.pathname.endsWith("/draft/preview")) return route.fulfill({ json: {
        html: '<table><thead><tr><th>REAGIMI</th><th>SKEDARËT</th></tr></thead><tbody><tr><td>👍</td><td><a href="https://discord.com/channels/1/2/5">1 skedar në Discord</a></td></tr></tbody></table>',
        plain_text: "",
      } })
      if (request.pathname.endsWith(`/${pagePath}`) || request.pathname.endsWith(`/${pagePath}/draft`)) return route.fulfill({ json: {
        id: "draft", status: "SENT", report_date: day, subject: "GA replies",
        recipients: { to: [], cc: [], bcc: [] },
        sections: [{
          title: "(GA) A KA REPLY NGA GA TEK DETYRAT NGA STAFI PER GA?",
          body: [
            "Përgjigjet dhe komentet e GA:",
            "| NR | PËR KË | MESAZHI ORIGJINAL | PËRGJIGJJA E GA | SKEDARËT | DATA / ORA |",
            "| 1 | | | Shiko detyrat | 1 | 20.11.2026 22:49 |",
            "| | | | | https://discord.com/channels/1/2/3 | |",
            "| 2 | | | Koment tjetër | | 23.11.2026 08:12 |",
          ].join("\n"),
        }, {
          section_key: "A KA REACTION TE GRUPI?",
          title: "(GA) A KA REACTION NGA GA TEK DETYRAT NGA STAFI PER GA?",
          body: [
            "Reagimet e GA në Discord:",
            "| NR | AUTORI | MESAZHI | REAGIMI | SKEDARËT | DATA | ORA |",
            "| 1 | LH | Foto e projektit | 👍 | 1 https://discord.com/channels/1/2/5 | 23.11.2026 | 08:15 |",
          ].join("\n"),
        }],
      } })
      return route.fulfill({ json: [] })
    })
    await page.goto(`/${pagePath}`)
    const mediaRow = page.getByRole("row").filter({ hasText: "Shiko detyrat" })
    await expect(mediaRow.getByRole("cell").last()).toHaveText("20.11.2026 22:49")
    await expect(page.getByRole("row").filter({ hasText: "Koment tjetër" }).locator("details")).toHaveCount(0)
    const thumbnail = mediaRow.getByRole("button", { name: "screenshot.png" })
    await expect(thumbnail).toHaveCount(0)
    await mediaRow.getByText("1 skedar").click()
    await expect(thumbnail.locator("img")).toHaveAttribute("src", url)
    await thumbnail.click()
    const preview = page.getByRole("dialog", { name: "screenshot.png" })
    await expect(preview.getByRole("img", { name: "screenshot.png" })).toBeVisible()
    await preview.getByRole("button", { name: "Close" }).click()
    const reactionRow = page.getByRole("row").filter({ hasText: "Foto e projektit" })
    await expect(reactionRow.getByRole("cell", { name: "LH", exact: true })).toBeVisible()
    await reactionRow.getByText("1 skedar").click()
    const reactionThumbnail = reactionRow.getByRole("button", { name: "screenshot.png" })
    await expect(reactionThumbnail.locator("img")).toHaveAttribute("src", url)
    await reactionThumbnail.click()
    await expect(preview.getByRole("img", { name: "screenshot.png" })).toBeVisible()
    await preview.getByRole("button", { name: "Close" }).click()
    await expect(mediaRow.getByRole("link", { name: "Hap në Discord" })).toHaveAttribute("href", "https://discord.com/channels/1/2/3")
    await page.locator("summary").filter({ hasText: "Menaxhimi i raportit dhe email-it" }).click()
    await page.getByRole("button", { name: "Preview", exact: true }).click()
    const emailPreview = page.getByRole("dialog", { name: "Email preview" })
    await emailPreview.frameLocator("iframe").getByRole("link", { name: "Hap 1 skedar", exact: true }).click()
    const emailFiles = page.getByRole("dialog", { name: "Skedarët nga Discord" })
    await expect(emailFiles.getByRole("button", { name: "screenshot.png" })).toBeVisible()
    await emailFiles.getByRole("button", { name: "Close" }).click()
    await emailPreview.getByRole("button", { name: "Close" }).click()
    previewConfigured = false
    const summary = mediaRow.getByText("1 skedar")
    await summary.click()
    await expect(mediaRow.locator("details")).not.toHaveAttribute("open")
    await summary.click()
    await expect(mediaRow.getByRole("status")).toHaveText("Ky server nuk ka të konfiguruar botin e Discord për pamjen paraprake.")
  })
}

function pxNoteReportFixtures() {
  const python = process.env.ONE_H_FILTER_PYTHON || path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python")
  return JSON.parse(execFileSync(python, ["-c", `
import json
from datetime import date
from app.services import after_break_report as m2, morning_report as m1
from app.services.primeflow_report import ReportUndiscussedNote, render_html
from app.services.tomorrow_closing_sections import ClosingSection, ClosingTable, ClosingTableRow
from app.services.tomorrow_print_report import _closing_sections_html
from tests.test_one_h_report_strike_counts import fresh_document
day = date(2026, 11, 23)
values = [["1", "NO", "Note with files", "GA", "09:15"], ["2", "NO", "Note without files", "GA", "09:16"],
          ["3", "NO", "EM GA: 09:50 STD-STAUD Kontrollo dokumentet.", "GA", "09:50"],
          ["4", "NO", "EM IT: 08:00 POROSIA", "-", "10:00"]]
body = m1._notes_section(values)
sections = {"morning-report": [{"title": m1.SECTION_TITLES[3], "body": body}],
            "after-break-report": [{"title": m2.SECTION_TITLES[9], "body": body}]}
document, _, _ = fresh_document()
document.undiscussed_notes = [ReportUndiscussedNote(content=row[2]) for row in values]
closing = [ClosingSection("NOTES PA DISK", [ClosingTable("NOTES", ["NR", "DISK", "NOTE", "FROM", "TIME"],
          [ClosingTableRow(values=row) for row in values], "notes")])]
print(json.dumps({"sections": sections,
  "morning-report": m1.render_html("M1", day, sections["morning-report"]),
  "after-break-report": m2.render_html("M2", day, sections["after-break-report"]),
  "tomorrow-print-report": _closing_sections_html(closing),
  "1h-reports": render_html(document)}))
`], { cwd: backend, encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } }))
}

async function expectActionsBesideNoteToggle(row: Locator) {
  const toggle = row.locator("summary").getByLabel("Hap detajet e shënimit")
  const close = row.getByRole("button", { name: "Close", exact: true })
  const create = row.getByRole("button", { name: "Create Task", exact: true })
  await expect(toggle).toHaveCount(1)
  const [toggleBox, closeBox, createBox] = await Promise.all([toggle.boundingBox(), close.boundingBox(), create.boundingBox()])
  if (!toggleBox || !closeBox || !createBox) throw new Error("Expected all three note controls to be visible")
  expect(closeBox.height).toBe(28)
  expect(createBox.height).toBe(28)
  await expect(close).toHaveCSS("border-radius", "8px")
  await expect(create).toHaveCSS("border-radius", "8px")
  await expect(close).toHaveCSS("color", "oklch(0.508 0.118 165.612)")
  await expect(create).toHaveCSS("color", "oklch(0.457 0.24 277.023)")
  await expect(close).toHaveCSS("border-top-color", "oklch(0.905 0.093 164.15)")
  await expect(create).toHaveCSS("border-top-color", "oklch(0.87 0.065 274.039)")
  const toggleCenter = toggleBox.y + toggleBox.height / 2
  expect(Math.abs(closeBox.y + closeBox.height / 2 - toggleCenter)).toBeLessThanOrEqual(3)
  expect(Math.abs(createBox.y + createBox.height / 2 - toggleCenter)).toBeLessThanOrEqual(3)
  expect(closeBox.x + closeBox.width).toBeLessThanOrEqual(createBox.x)
  const gap = toggleBox.x - createBox.x - createBox.width
  expect(gap).toBeGreaterThanOrEqual(0)
  expect(gap).toBeLessThanOrEqual(12)
}

for (const reportName of ["morning-report", "after-break-report", "tomorrow-print-report", "1h-reports"] as const) {
  test(`${reportName} opens the files for the matching PX Note`, async ({ page }) => {
    const duplicateKeys: string[] = []
    page.on("console", message => {
      if (message.type() === "error" && message.text().includes("Encountered two children with the same key")) {
        duplicateKeys.push(message.text())
      }
    })
    const fixture = pxNoteReportFixtures()
    const reportDay = "2026-11-23"
    const originalUrl = "https://outlook.office.com/mail/deeplink/read/test"
    const importedEmail = { id: "imported-note", title: "EM IT: 08:00 POROSIA", subject: "RE: Porosia", sender: "Klienti",
      summary: "Klienti kërkon konfirmim.\n1) Verifiko porosinë.", original_email_url: originalUrl }
    const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Test owner", email: "owner@example.com", role: reportName === "morning-report" ? "ADMIN" : "STAFF", is_active: true }
    const noteAttachments = {
      "1": [{ id: "file-one", original_filename: "First.docx" }, { id: "file-two", original_filename: "Second.xlsx" }],
    }
    const departmentId = "11111111-1111-4111-8111-111111111111"
    const assignee = { ...user, full_name: "Report assignee", department_id: departmentId }
    let closedNoteId: string | undefined
    let taskNoteId: string | undefined
    await page.addInitScript(({ user }) => {
      localStorage.setItem("primex_access_token", "test-only-browser-token")
      localStorage.setItem("primex_user", JSON.stringify(user))
    }, { user })
    await page.route("**/api/**", async (route) => {
      const pathname = new URL(route.request().url()).pathname
      if (pathname === "/api/auth/me") return route.fulfill({ json: user })
      if (pathname === "/api/departments") return route.fulfill({ json: [{ id: departmentId, name: "Development" }] })
      if (pathname === "/api/users" || pathname === "/api/users/lookup") return route.fulfill({ json: [assignee] })
      if (pathname === "/api/ga-notes/file-note" && route.request().method() === "PATCH") {
        expect(route.request().postDataJSON()).toEqual({ status: "CLOSED" })
        closedNoteId = "file-note"
        return route.fulfill({ json: { id: closedNoteId, status: "CLOSED" } })
      }
      if (pathname === "/api/ga-notes/imported-note") {
        return route.fulfill({ json: { id: "imported-note", status: "OPEN", content: importedEmail.title,
          department_id: departmentId, email_preview: importedEmail } })
      }
      if (pathname === "/api/tasks" && route.request().method() === "POST") {
        taskNoteId = route.request().postDataJSON().ga_note_origin_id
        return route.fulfill({ json: { id: "created-task", ga_note_origin_id: taskNoteId } })
      }
      if (pathname.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
      if (pathname.match(/\/attachments\/file-(one|two)\/preview$/)) {
        expect(route.request().headers().authorization).toBe("Bearer test-only-browser-token")
        return route.fulfill({ contentType: "text/html", body: `<p>${pathname.includes("file-two") ? "Spreadsheet" : "Document"} content</p>` })
      }
      if (pathname.endsWith("/attachments/file-two")) {
        return route.fulfill({ contentType: "application/octet-stream", body: "Test download" })
      }
      if (pathname.endsWith(`/${reportName}/settings`)) return route.fulfill({ json: {
        is_active: true, timezone: "Europe/Tirane", weekdays: [1, 2, 3, 4, 5], recipients: { to: [], cc: [], bcc: [] },
      } })
      const html = fixture[reportName]
      const payload = { html, plain_text: "", note_attachments: noteAttachments,
        note_action_ids: { "1": "file-note", "4": "imported-note" },
        resolved_note_rows: [...(closedNoteId ? ["1"] : []), ...(taskNoteId ? ["4"] : [])],
        note_emails: { "4": importedEmail },
        note_email_headings: { "3": { original: "EM GA: 09:50 STD-STAUD", title: "EM GA: 08:00 STD-STAUD", original_email_url: originalUrl } },
      }
      if ((pathname.endsWith(`/${reportName}`) || pathname.endsWith(`/${reportName}/draft`)) && fixture.sections[reportName]) {
        return route.fulfill({ json: {
          ...payload, id: "draft", status: "DRAFT", report_date: reportDay, subject: "Notes report",
          recipients: { to: [], cc: [], bcc: [] }, sections: fixture.sections[reportName],
        } })
      }
      if (pathname.endsWith("/draft/preview")) return route.fulfill({ json: payload })
      if (pathname.includes("/tomorrow-print-report/") && (pathname.endsWith("/snapshot") || pathname.endsWith("/generate"))) {
        return route.fulfill({ json: { ...payload, snapshot_id: "sample", subject: "SHTYPI", report_date: reportDay, target_date: "2026-11-24" } })
      }
      if (pathname.endsWith("/primeflow-1h-reports/preview")) {
        return route.fulfill({ json: {
          ...payload, document: { subject: "1H", generated_at: reportDay, recipients: { to: [] } },
          notes_html: html.replace("</body>", "<p>Notes-only view</p></body>"), note_count: 2, task_count: 1,
        } })
      }
      return route.fulfill({ json: [] })
    })
    await page.goto(reportName === "1h-reports" ? "/admin/1h-reports" : `/${reportName}`)
    const fullReport = page.frameLocator('iframe[title="Email preview"]')
    if (reportName === "1h-reports") {
      await page.getByRole("button", { name: "Generate report", exact: true }).click()
      await expect(fullReport.getByRole("button", { name: "View (2)", exact: true })).toHaveCount(1)
      await page.getByRole("button", { name: "Vetëm Notes", exact: true }).click()
      await expect(fullReport.getByText("Notes-only view")).toBeVisible()
    }
    const notes = reportName === "tomorrow-print-report" ? page.frameLocator('iframe[title$="generated email"]')
      : reportName === "1h-reports" ? fullReport : page
    const view = notes.getByRole("button", { name: "View (2)", exact: true })
    await expect(view).toHaveCount(1)
    const emailNote = notes.locator("tr").filter({ hasText: "EM GA: 08:00 STD-STAUD" }).last()
    await expect(emailNote.getByText("Kontrollo dokumentet.")).toBeHidden()
    await emailNote.locator("summary").click()
    await expect(emailNote.getByText("Kontrollo dokumentet.")).toBeVisible()
    await expect(emailNote.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", originalUrl)
    const importedNote = notes.locator("tr").filter({ hasText: importedEmail.title }).last()
    await expect(emailNote.getByRole("img", { name: "Email", exact: true })).toBeVisible()
    await expect(importedNote.getByRole("img", { name: "Email", exact: true })).toBeVisible()
    await expect(importedNote.locator("summary strong + span")).toHaveText("Reply")
    if (reportName !== "tomorrow-print-report") await expectActionsBesideNoteToggle(importedNote)
    const importedDetails = importedNote.getByLabel("Detajet e shënimit", { exact: true })
    await expect(importedDetails).toBeHidden()
    await importedNote.locator("summary").getByLabel("Hap detajet e shënimit").click()
    await expect(importedDetails).toBeVisible()
    await expect(importedDetails).toHaveText(importedEmail.summary)
    expect(duplicateKeys).toEqual([])
    await expect(importedNote.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", originalUrl)
    const fileRow = notes.locator("tr").filter({ hasText: "Note with files" }).last()
    const emptyRow = notes.locator("tr").filter({ hasText: "Note without files" }).last()
    await expect(fileRow.getByRole("button", { name: "View (2)" })).toBeVisible()
    await expect(fileRow.getByRole("link", { name: "PX Notes", exact: true })).toHaveCount(0)
    await expect(emptyRow.getByRole("button")).toHaveCount(0)
    await view.click()
    const dialog = page.getByRole("dialog")
    await expect(dialog.frameLocator('iframe[title="First.docx"]').getByText("Document content")).toBeVisible()
    await dialog.getByRole("combobox", { name: "Bashkëngjitjet" }).selectOption("file-two")
    await expect(dialog.frameLocator('iframe[title="Second.xlsx"]').getByText("Spreadsheet content")).toBeVisible()
    const download = page.waitForEvent("download")
    await dialog.getByRole("button", { name: "Download" }).click()
    expect((await download).suggestedFilename()).toBe("Second.xlsx")
    if (reportName === "morning-report" || reportName === "after-break-report") {
      await dialog.getByRole("button", { name: "Close" }).click()
      const management = page.locator("summary").filter({ hasText: "Menaxhimi i raportit dhe email-it" })
      await expect(page.getByRole("button", { name: "Preview", exact: true })).toBeHidden()
      await management.click()
      await page.getByRole("button", { name: "Preview", exact: true }).click()
      const previewFrame = page.frameLocator('iframe[title$=" preview"]')
      const previewNote = previewFrame.locator("tr").filter({ hasText: "EM GA: 08:00 STD-STAUD" }).last()
      await previewNote.locator("summary").click()
      await expect(previewNote.getByText("Kontrollo dokumentet.")).toBeVisible()
      await expect(previewNote.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", originalUrl)
      const importedPreviewNote = previewFrame.locator("tr").filter({ hasText: importedEmail.title }).last()
      await importedPreviewNote.locator("summary").click()
      await expect(importedPreviewNote.getByLabel("Detajet e shënimit", { exact: true })).toHaveText(importedEmail.summary)
      const previewButton = previewFrame.getByRole("button", { name: "View (2)", exact: true })
      await expect(previewButton).toBeVisible()
      await previewButton.click()
      await expect(page.getByRole("dialog", { name: "First.docx" }).frameLocator('iframe[title="First.docx"]')
        .getByText("Document content")).toBeVisible()
    }
    await page.reload()
    if (reportName === "1h-reports") {
      await page.getByRole("button", { name: "Generate report", exact: true }).click()
      await page.getByRole("button", { name: "Vetëm Notes", exact: true }).click()
    }
    await expect(emptyRow).toBeVisible()
    if (reportName === "tomorrow-print-report") {
      await expect(fileRow.getByRole("button", { name: "Close", exact: true })).toHaveCount(0)
      await expect(fileRow.getByRole("button", { name: "Create Task", exact: true })).toHaveCount(0)
    } else {
      await fileRow.getByRole("button", { name: "Close", exact: true }).click()
      await expect(fileRow).toBeHidden()
      expect(closedNoteId).toBe("file-note")
    }
    if (reportName === "after-break-report") {
      await importedNote.getByRole("button", { name: "Create Task", exact: true }).click()
      const create = page.getByRole("dialog", { name: "Create Task from Note" })
      await expect(create.getByText("Add assignee")).toBeVisible()
      await create.getByText("Add assignee").click()
      await page.getByRole("option", { name: /Report assignee/i }).click()
      await create.getByRole("button", { name: "Create task", exact: true }).click()
      await expect(importedNote).toBeHidden()
      expect(taskNoteId).toBe("imported-note")
      await expect(page).toHaveURL(/\/after-break-report/)
    }
    if (reportName === "morning-report" || reportName === "after-break-report") {
      await page.reload()
      await expect(emptyRow).toBeVisible()
      await expect(fileRow).toBeHidden()
      if (reportName === "after-break-report") await expect(importedNote).toBeHidden()
    }
  })
}

test("M1 PIKAT closes its PX Note by source ID", async ({ page }) => {
  const user = { id: "m1-points-user", email: "staff@example.test", role: "STAFF", is_active: true }
  const reportDate = "2026-11-23"
  const note = { id: "m1-original-note", content: "PX Note at M1", source: "PX Notes", created_at: `${reportDate}T08:00:00Z`,
    email_preview: { id: "m1-original-note", title: "PX Note at M1", subject: "Test message", summary: "Email body" } }
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname === "/api/m1-reporting-points") {
      return route.fulfill({ json: { id: "m1-points", report_date: reportDate, status: "DRAFT",
        manual_answers: {}, data: { notes: [note] } } })
    }
    if (pathname === `/api/ga-notes/${note.id}`) {
      if (route.request().method() === "PATCH") {
        expect(route.request().postDataJSON()).toEqual({ status: "CLOSED" })
        expect(new URL(route.request().url()).searchParams.get("only_if_unconverted")).toBe("true")
      }
      return route.fulfill({ json: { ...note, status: "CLOSED" } })
    }
    return route.fulfill({ json: [] })
  })
  await page.goto(`/m1-reporting-points?date=${reportDate}`)
  const row = page.getByRole("row").filter({ hasText: note.content })
  await expectActionsBesideNoteToggle(row)
  await expect(row.getByRole("link", { name: "PX Notes", exact: true })).toHaveCount(0)
  await row.getByRole("button", { name: "Close", exact: true }).click()
  await expect(row).toHaveCount(0)
  await page.goto(`/ga-ka-notes?noteId=${note.id}`)
  await expect(page.getByRole("article").getByText(note.content)).toBeVisible()
  await expect(page.getByRole("dialog", { name: "Edit Note" })).toHaveCount(0)
})

function printFixture(legacy: boolean, emailTask: boolean) {
  const python = process.env.ONE_H_FILTER_PYTHON || path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python")
  return JSON.parse(execFileSync(python, ["-c", `
import json, re, uuid
from datetime import date
from app.services.tomorrow_print_report import _html_table
ids=[str(uuid.uuid4()) for _ in range(8)]
items=[dict(task_id=value,title='EF: Task '+str(index),start_date='2026-10-23',due_date='2026-10-26',status='DONE' if index==6 else 'TODO') for index,value in enumerate(ids)]
${emailTask ? "items[0].update(title='LH: EM IT: 08:00 FW: BITTE DROP WF', assignees=['Luan Hoxha'])" : ""}
table=_html_table([('1H 10:00',items[:7],False),('P: GA',items[7:],True)],report_date=date(2026,10,23))
${legacy ? "table=re.sub(r' data-task-status=\"[^\"]*\"', '', table)" : ""}
${legacy && emailTask ? "table=re.sub(r'<span data-task-email-icon=.*?</span>', '', table)" : ""}
summary=dict(report_date='2026-10-23',captured_at='2026-10-23T11:00:00Z',active_slot='11:00',
             active_interval=dict(start='10:00',end='11:00'),intervals={},
             tasks={value:{'11:00':2 if index==0 else 0} for index,value in enumerate(ids)})
${legacy ? "" : "summary['done_task_ids']=[ids[6]]"}
print(json.dumps(dict(html='<html><body>'+table+'</body></html>',done_id=ids[6],strike_id=ids[0],one_h_strikes=summary)))
`], { cwd: backend, encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } }))
}

async function openPrintReport(page: Page, {
  legacy = false, today = true, live = false, embedded = false, ga = false, emailTask = false,
} = {}) {
  const fixture = printFixture(legacy, emailTask)
  if (live) {
    fixture.html = fixture.html.replace("<body>", '<body><div style="height:1800px"></div>')
      .replace("</body>", '<div style="height:900px"></div></body>')
  }
  const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Test owner", email: ga ? "ga@primexeu.com" : "owner@example.com", role: embedded ? "ADMIN" : "STAFF", is_active: true }
  await page.addInitScript(({ user }) => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, { user })
  await page.route("**/api/**", async route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
    if (pathname.endsWith("/freeze-status")) return route.fulfill({ json: { report_date: "2026-10-23", is_frozen: !live, freeze_ready: !live } })
    if (pathname.endsWith("/generate") || pathname.endsWith("/snapshot")) return route.fulfill({ json: {
      ...fixture, subject: "SHTYPI test", report_date: "2026-10-23", target_date: "2026-10-23", snapshot_id: "test", generated_at: "2026-10-23T11:00:00Z", is_frozen: !live,
    } })
    return route.fulfill({ json: [] })
  })
  await page.goto(embedded ? "/admin-tasks" : today ? "/today-print-report" : "/tomorrow-print-report")
  if (embedded && !today) {
    await page.getByRole("group", { name: "Select 1H SHTYPI report day" }).getByRole("button", { name: "Tomorrow", exact: true }).click()
  }
  const frame = page.frameLocator('iframe[title$="generated email"]')
  await expect(frame.locator('td[data-task-id]:visible')).toHaveCount(8)
  return { frame, fixture }
}

for (const legacy of [true, false]) {
  test(`SHTYPI ${legacy ? "Today saved" : "Tomorrow generated"} shows the envelope on an email task card`, async ({ page }) => {
    const { frame, fixture } = await openPrintReport(page, { legacy, today: legacy, emailTask: true })
    expect(fixture.html.includes("data-task-email-icon")).toBe(!legacy)
    const card = frame.locator("td[data-task-id]").filter({ hasText: "BITTE DROP WF" })
    await expect(card.getByRole("img", { name: "Email", exact: true })).toHaveCount(1)
    await expect(card.getByRole("img", { name: "Email", exact: true })).toBeVisible()
    await expect(card.getByRole("img", { name: "Email", exact: true })).toHaveCSS("width", "44px")
    await expect(card.getByRole("img", { name: "Email", exact: true })).toHaveCSS("background-color", "rgb(20, 83, 45)")
    await expect(frame.locator("td[data-task-id]").filter({ hasText: "Task 1" }).getByRole("img", { name: "Email" })).toHaveCount(0)
  })
}

function report(slot = "11:00", empty = false, embedded = false, shared = false, done = false, discord = false) {
  const python = process.env.ONE_H_FILTER_PYTHON || path.join(backend, process.platform === "win32" ? ".venv/Scripts/python.exe" : ".venv/bin/python")
  return execFileSync(python, ["-c", `
from tests.test_one_h_report_strike_counts import fresh_document
from app.services.primeflow_report import BLOCKED_SECTION_TITLE_PREFIX, ReportSection, render_html
import asyncio, uuid
from unittest.mock import AsyncMock, patch
from app.services.tomorrow_print_report import _html_table
from app.services.today_print_strikes import render_embedded_print_strikes
d,shared_id,_=fresh_document('${slot}',include_earlier_task=${slot === "11:50" ? "True" : "False"})
d.board_reminders=[]
${discord ? "d.staff_discord_interval='10:00–11:00'; d.staff_discord_messages=[('10:30','LH','Koment','Dy skedarë')]; d.staff_discord_file_sources={1:(2,'https://discord.com/channels/42/50/51')}" : ""}
${slot === "14:10" ? "d.sections.append(ReportSection(title=BLOCKED_SECTION_TITLE_PREFIX,employees=d.sections[0].employees))" : ""}
${empty ? "for s in d.sections:\n for e in s.employees:\n  for t in e.tasks:t.strike_count=t.slot_strike_count=0" : ""}
${done ? "d.sections[0].employees[0].tasks[0].status='DONE'" : ""}
supplement='<p>Supplement</p>'
${embedded ? `
ids=[str(uuid.uuid4()) for _ in range(8)]
${shared ? "ids[6]=str(shared_id)" : ""}
items=[dict(task_id=value,title='SHTYPI task '+str(index),start_date='2026-10-23',due_date='2026-10-26',status='DONE' if ${done ? 'True' : 'False'} and index==6 else 'TODO') for index,value in enumerate(ids)]
table=_html_table([('1H 10:00',items[:7],False),('P: GA',items[7:],True)],report_date=d.report_date)
start,end=d.strike_interval.split(chr(8211))
summary={'active_interval':{'start':start,'end':end},'tasks':{value:{'${slot}':${empty ? "0" : "1"} if index==6 else 0} for index,value in enumerate(ids)},'done_task_ids':[ids[6]] if ${done ? 'True' : 'False'} else []}
with patch('app.services.today_print_strikes.task_strike_summary',new=AsyncMock(return_value=summary)):
 supplement=asyncio.run(render_embedded_print_strikes(AsyncMock(),table,d.report_date,'${slot}'))
` : ""}
print(render_html(d,pre_sections_html=supplement))
`], { cwd: backend, encoding: "utf8", env: { ...process.env, PYTHONIOENCODING: "utf-8" } })
}

async function openReport(page: Page, role: "ADMIN" | "STAFF", slot = "11:00", empty = false, embedded = false, shared = false, done = false, notes = 0, discord = false) {
  const html = report(slot, empty, embedded, shared, done, discord)
  const interval = ({ "10:00": "08:00–10:00", "11:00": "10:00–11:00", "11:50": "11:00–11:50",
    "14:10": "11:50–14:20", "14:20": "11:50–14:20", "16:00": "14:20–16:00" } as Record<string, string>)[slot]
  const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Test owner", email: "owner@example.com", role, is_active: true }
  await page.addInitScript(({ user }) => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, { user })
  await page.route("**/api/**", async route => {
    const pathname = new URL(route.request().url()).pathname
    if (pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (pathname.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
    if (discord && pathname.endsWith("/staff-discord/attachments")) {
      const id = new URL(route.request().url()).searchParams.get("attachment_id")
      if (id === "53") return route.fulfill({ json: { kind: "table", truncated: false,
        sheets: [{ name: "Sheet 1", rows: [["Produkti", "Sasia"], ["Porosia 15", "2"]] }],
      } })
      return route.fulfill({ json: [
        { filename: "Foto.png", image: true, url: "https://cdn.discordapp.com/attachments/50/52/photo.png" },
        { filename: "Raport.xlsx", image: false, url: "https://cdn.discordapp.com/attachments/50/53/report.xlsx" },
      ] })
    }
    if (pathname.endsWith("/primeflow-1h-reports/preview")) return route.fulfill({ json: {
      document: { subject: `Report ${slot}`, generated_at: "2026-10-23T11:00:00Z", recipients: { to: ["preview@example.com"] },
        strike_interval: interval, done_total: done ? 1 : 0,
        slot_strike_total: slot === "11:50" ? 2 : undefined },
      html, task_count: slot === "10:00" ? 3 : slot === "14:10" ? 4 : 2,
      slot_strike_interval: interval,
      notes_html: `<html><body><h2>NOTA PA DISKUTUARA</h2><table data-undiscussed-notes-table="true"><tr><th>NOTE</th></tr>${Array.from({ length: notes }, (_, i) => `<tr><td>PX note ${i + 1}</td></tr>`).join("")}</table></body></html>`,
      note_count: notes,
    } })
    return route.fulfill({ json: pathname.includes("count") ? { count: 0 } : [] })
  })
  await page.goto("/admin/1h-reports")
  if (role === "ADMIN") await page.getByRole("tab", { name: "Reports", exact: true }).click()
  if (slot !== "10:00") {
    await page.getByRole("main").getByRole("combobox").click()
    await page.getByRole("option", { name: slot, exact: true }).click()
  }
  await page.getByRole("button", { name: role === "ADMIN" ? "Preview fresh report" : "Generate report", exact: true }).click()
  const frame = page.frameLocator('iframe[title="Email preview"]')
  await expect(frame.locator('[data-report-task="true"]').first()).toBeVisible()
  return frame
}

test("1H opens Discord thumbnails, full images and file links from the report row", async ({ page }) => {
  await page.route("https://cdn.discordapp.com/**/photo.png", route => route.fulfill({
    contentType: "image/png",
    body: Buffer.from("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aEYsAAAAASUVORK5CYII=", "base64"),
  }))
  const frame = await openReport(page, "STAFF", "11:00", false, false, false, false, 0, true)
  const request = page.waitForRequest(req => req.url().includes("/staff-discord/attachments?"))
  await frame.getByRole("link", { name: "Hap 2 skedarë" }).click()
  const query = new URL((await request).url()).searchParams
  expect(Object.fromEntries(query)).toEqual({ report_date: "2026-10-23", report_slot: "11:00", message_id: "51" })
  const files = page.getByRole("dialog", { name: "Skedarët nga Discord" })
  await files.getByRole("button", { name: "Raport.xlsx" }).click()
  const spreadsheet = page.getByRole("dialog", { name: "Raport.xlsx" })
  await expect(spreadsheet.getByRole("cell", { name: "Porosia 15" })).toBeVisible()
  await expect(spreadsheet.getByRole("link", { name: "Shkarko skedarin" })).toHaveAttribute("href", "https://cdn.discordapp.com/attachments/50/53/report.xlsx")
  await spreadsheet.getByRole("button", { name: "Close" }).click()
  await files.getByRole("button", { name: "Foto.png" }).click()
  await expect(page.getByRole("dialog", { name: "Foto.png" }).getByRole("img", { name: "Foto.png" })).toBeVisible()
})

test("Discord Task Deliveries opens an archived attachment inside PrimeFlow", async ({ page }) => {
  const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Test owner", email: "owner@example.test", role: "STAFF", is_active: true }
  const day = "2026-11-23"
  const fileUrl = "https://cdn.discordapp.com/attachments/2/4/notes.txt"
  await page.addInitScript(account => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(account))
  }, user)
  await page.route("**/api/**", async (route) => {
    const request = new URL(route.request().url())
    if (request.pathname === "/api/auth/me") return route.fulfill({ json: user })
    if (request.pathname === "/api/discord-task-deliveries/attachments") {
      expect(request.searchParams.get("report_date")).toBe(day)
      expect(request.searchParams.get("message_id")).toBe("3")
      return request.searchParams.get("attachment_id") === "4"
        ? route.fulfill({ json: { kind: "text", text: "Dokumenti i dorëzimit", truncated: false } })
        : route.fulfill({ json: [{ url: fileUrl, filename: "notes.txt", image: false }] })
    }
    if (request.pathname === "/api/discord-task-deliveries") return route.fulfill({ json: {
      report_date: day, today: day, checked_at: `${day}T12:00:00Z`, timezone: "Europe/Tirane",
      discord_source: "archive", comments_available: false, deadlines: { M2: "12:15", M3: "16:30" },
      rows: [{ id: "task:person", title: "Dorëzimi i stafit", person: "Test owner", initials: "TO", department: "DEV", deliveries: {
        M2: { status: "on_time", url: "https://discord.com/channels/1/2/3", verified_at: `${day}T10:00:00Z`,
          details: { content: "U dërgua dokumenti", report_date: day, attachments: [{ name: "notes.txt" }] } },
      } }],
    } })
    return route.fulfill({ json: { items: [], unread_count: 0 } })
  })
  await page.goto("/reports/discord-task-deliveries")
  await page.getByRole("button", { name: /Shiko dorëzimin për/ }).click()
  const delivery = page.getByRole("dialog", { name: "Dorëzimi në Discord" })
  await delivery.getByRole("button", { name: "notes.txt" }).click()
  await expect(page.getByRole("dialog", { name: "notes.txt" }).getByText("Dokumenti i dorëzimit")).toBeVisible()
})

for (const role of ["ADMIN", "STAFF"] as const) {
  test(`${role}: notes filter persists and downloads notes without affecting Done or full preview`, async ({ page }, testInfo) => {
    const frame = await openReport(page, role, "11:00", false, false, false, true, 2)
    const toolbar = page.getByTestId("one-h-strikes-toolbar")
    const notes = toolbar.getByRole("button", { name: "Vetëm Notes", exact: true })
    await notes.click()
    await expect(notes).toHaveAttribute("aria-pressed", "true")
    await expect(frame.getByText("PX note 1", { exact: true })).toBeVisible()
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(0)
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 2 Notes")
    await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveCount(0)
    const details = page.locator("summary").filter({ hasText: "Detajet e raportit" })
    await expect(page.getByRole("button", { name: "Word", exact: true })).toBeHidden()
    await expect(page.getByText("Subject", { exact: true })).toBeHidden()
    await expect(details.getByText("+", { exact: true })).toBeVisible()
    await details.click()
    await expect(details.getByText("−", { exact: true })).toBeVisible()
    await expect(page.getByText("Subject", { exact: true })).toBeVisible()
    await page.screenshot({ path: testInfo.outputPath("notes-filter.png"), fullPage: true })
    for (const [label, format] of [["Word", "docx"], ["PNG", "png"], ["Text", "txt"]]) {
      const request = page.waitForRequest(req => req.url().endsWith("/preview") && req.postDataJSON()?.format === format)
      const download = page.waitForEvent("download")
      await page.getByRole("button", { name: label, exact: true }).click()
      expect((await request).postDataJSON().notes_only).toBe(true)
      expect((await download).suggestedFilename()).toContain(`_Notes.${format}`)
    }
    await details.click()
    await expect(page.getByRole("button", { name: "Word", exact: true })).toBeHidden()
    await expect(toolbar).toBeVisible()
    await page.getByRole("button", { name: role === "ADMIN" ? "Preview fresh report" : "Generate report", exact: true }).click()
    await expect(notes).toHaveAttribute("aria-pressed", "true")
    await expect(frame.getByText("PX note 2", { exact: true })).toBeVisible()
    await toolbar.getByRole("button", { name: "Vetëm Done", exact: true }).click()
    await expect(notes).toHaveAttribute("aria-pressed", "false")
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(1)
    await notes.click()
    await notes.click()
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 2 nga 2 detyra")
  })
}

test("notes filter shows its own empty state and restores the full report", async ({ page }) => {
  const frame = await openReport(page, "STAFF")
  const notes = page.getByRole("button", { name: "Vetëm Notes", exact: true })
  await notes.click()
  await expect(page.getByText("Nuk ka Notes të padiskutuara në këtë raport.")).toBeVisible()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(0)
  await notes.click()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
})

for (const role of ["ADMIN", "STAFF"] as const) {
  test(`${role}: larger counts and a filter above the iframe that stays selected on regeneration`, async ({ page }, testInfo) => {
    const frame = await openReport(page, role)
    const toolbar = page.getByTestId("one-h-strikes-toolbar")
    const button = toolbar.getByRole("button", { name: "Vetëm me strikes > 0" })
    const buttonBox = await button.boundingBox(), frameBox = await page.locator('iframe[title="Email preview"]').boundingBox()
    expect(buttonBox!.y + buttonBox!.height).toBeLessThanOrEqual(frameBox!.y)
    await expect(frame.getByRole("button", { name: "Vetëm me strikes > 0" })).toHaveCount(0)
    await expect(frame.locator('[data-task-strike-count]').first()).toHaveCSS("font-size", "14px")
    await expect(frame.locator('[data-report-strike-total]')).toHaveCSS("font-size", "16px")
    await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 2 · 10:00–11:00")
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
    await button.click()
    await expect(button).toHaveAttribute("aria-pressed", "true")
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(1)
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveAttribute("data-slot-strike-count", "2")
    await expect(frame.locator('[data-report-task-section]:visible')).toHaveCount(1)
    await expect(frame.locator('[data-report-supplement]')).toBeHidden()
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 1 nga 2 detyra")
    await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 2 · 10:00–11:00")
    await page.getByRole("button", { name: role === "ADMIN" ? "Preview fresh report" : "Generate report", exact: true }).click()
    await expect(button).toHaveAttribute("aria-pressed", "true")
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(1)
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 1 nga 2 detyra")
    await button.click()
    await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
    await expect(frame.locator('[data-report-supplement]')).toBeVisible()
    await page.screenshot({ path: testInfo.outputPath("toolbar.png") })
  })
}

test("no matches hides empty groups and shows the message above the report", async ({ page }) => {
  const frame = await openReport(page, "ADMIN", "10:00", true)
  const button = page.getByTestId("one-h-strikes-toolbar").getByRole("button", { name: "Vet\u00ebm me strikes > 0" })
  await button.click()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(0)
  await expect(frame.locator('[data-report-task-employee]:visible')).toHaveCount(0)
  await expect(frame.locator('[data-report-task-section]:visible')).toHaveCount(0)
  await expect(page.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 0 · 08:00–10:00")
  await expect(page.getByTestId("one-h-toolbar-done-total")).toHaveText("Total done: 0 · 08:00–10:00")
  await expect(page.getByText("Nuk ka detyra me strikes > 0 në këtë interval.")).toBeVisible()
  await button.click()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(3)
  await expect(page.getByText("Nuk ka detyra me strikes > 0 në këtë interval.")).toHaveCount(0)
})

test("11:50 report excludes activity from earlier slots", async ({ page }) => {
  const frame = await openReport(page, "STAFF", "11:50")
  const toolbar = page.getByTestId("one-h-strikes-toolbar")
  const earlier = frame.locator('[data-report-daily-strikes] [data-strike-count="1"][data-slot-strike-count="0"]')
  await expect(earlier).toHaveCount(0)
  await toolbar.getByRole("button", { name: "Vetëm me strikes > 0" }).click()
  await expect(earlier).toHaveCount(0)
  const visible = frame.locator('[data-report-task="true"]:visible')
  await expect(visible).toHaveCount(1)
  await expect(visible).toHaveAttribute("data-slot-strike-count", "2")
  await expect(visible.locator('span[style*="color:#2563eb;text-decoration:line-through"]').first()).toBeVisible()
  await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 2 · 11:00–11:50")
})

test("the top filter also controls BLL table rows", async ({ page }) => {
  const frame = await openReport(page, "STAFF", "14:10")
  const button = page.getByTestId("one-h-strikes-toolbar").getByRole("button", { name: "Vet\u00ebm me strikes > 0" })
  await button.click()
  await expect(page.getByText("Strikes blu · 11:50–14:20", { exact: true })).toBeVisible()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
  const bll = frame.locator('[data-bll-task-table] tr[data-report-task="true"]:visible')
  await expect(bll).toHaveCount(1)
  await expect(bll).toHaveAttribute("data-slot-strike-count", "2")
  await expect(page.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 2 · 11:50–14:20")
  await button.click()
  await expect(bll).toHaveCount(2)
})

for (const role of ["ADMIN", "STAFF"] as const) {
  test(`${role}: embedded SHTYPI strikes filter both card halves and restore slot labels`, async ({ page }, testInfo) => {
    await page.setViewportSize({ width: 1840, height: 1050 })
    const frame = await openReport(page, role, "11:00", false, true)
    const toolbar = page.getByTestId("one-h-strikes-toolbar")
    const button = toolbar.getByRole("button", { name: "Vet\u00ebm me strikes > 0" })
    const print = frame.locator('[data-report-print-section]')
    const rows = print.locator('tr[data-task-card-row="content"]')
    await expect(print.locator('[data-task-strike-count]')).toHaveCount(8)
    await expect(print.locator('[data-task-strike-count]').first()).toHaveCSS("font-size", "14px")
    await expect(print.locator('[data-print-strike-total]')).toHaveText("1H SHTYPI · Total strikes: 1 · 10:00–11:00")
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 10 nga 10 detyra")
    await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 3 · 10:00–11:00")
    await button.click()
    await expect(print).toBeVisible()
    await expect(frame.locator('[data-report-supplement]')).toBeVisible()
    await expect(print.locator('td[data-report-task="true"]:visible')).toHaveCount(1)
    await expect(print.locator('td[data-report-task="true"]:visible')).toHaveAttribute("data-strike-count", "1")
    await expect(rows.nth(0)).toBeHidden()
    await expect(rows.nth(1)).toBeVisible()
    await expect(rows.nth(2)).toBeHidden()
    await expect(rows.nth(1).locator('th').first()).toHaveAttribute('rowspan', '2')
    await expect(rows.nth(1).locator('th')).toHaveCount(2)
    await expect(print.locator('tr[data-task-card-row="dates"]:visible')).toHaveCount(1)
    await expect(print.locator('tr[data-task-card-row="dates"]:visible > td:visible')).toHaveCount(1)
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 2 nga 10 detyra")
    await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 3 · 10:00–11:00")
    await print.locator('[data-print-strike-total]').scrollIntoViewIfNeeded()
    await page.screenshot({ path: testInfo.outputPath("embedded-filtered.png"), fullPage: true })
    await button.click()
    await expect(print.locator('td[data-report-task="true"]:visible')).toHaveCount(8)
    await expect(rows.nth(0).locator('th').first()).toHaveAttribute('rowspan', '4')
    await expect(rows.nth(1).locator('th')).toHaveCount(0)
    await expect(print.locator('tr[data-task-card-row="dates"]:visible')).toHaveCount(3)
    await expect(toolbar.getByRole("status")).toHaveText("Shfaqen 10 nga 10 detyra")
    await print.locator('[data-print-strike-total]').scrollIntoViewIfNeeded()
    await page.screenshot({ path: testInfo.outputPath("embedded-restored.png"), fullPage: true })
  })
}

test("an embedded SHTYPI table with no slot strikes is hidden and restores on toggle", async ({ page }) => {
  const frame = await openReport(page, "ADMIN", "11:00", true, true)
  const toolbar = page.getByTestId("one-h-strikes-toolbar")
  const button = toolbar.getByRole("button", { name: "Vet\u00ebm me strikes > 0" })
  await expect(frame.locator('[data-report-print-section] [data-strike-count="0"][data-slot-strike-count="0"]').first()).toBeVisible()
  await button.click()
  await expect(frame.locator('[data-report-print-section]')).toBeHidden()
  await expect(toolbar.getByTestId("one-h-toolbar-strike-total")).toHaveText("Total strikes: 0 · 10:00–11:00")
  await expect(page.getByText("Nuk ka detyra me strikes > 0 në këtë interval.")).toBeVisible()
  await button.click()
  await expect(frame.locator('[data-report-print-section]')).toBeVisible()
  await expect(frame.locator('td[data-report-task="true"]:visible')).toHaveCount(8)
})

test("the toolbar counts a task shared between SHTYPI and the hourly report only once", async ({ page }) => {
  await openReport(page, "ADMIN", "11:00", false, true, true)
  const total = page.getByTestId("one-h-toolbar-strike-total")
  await expect(total).toHaveText("Total strikes: 2 · 10:00–11:00")
  await page.getByTestId("one-h-strikes-toolbar").getByRole("button", { name: "Vet\u00ebm me strikes > 0" }).click()
  await expect(total).toHaveText("Total strikes: 2 · 10:00–11:00")
})

for (const role of ["ADMIN", "STAFF"] as const) {
  test(`${role}: Done filters complete tasks and embedded cards, switches from Strikes and persists on regeneration`, async ({ page }) => {
    const frame = await openReport(page, role, "14:10", false, true, false, true)
    const toolbar = page.getByTestId("one-h-strikes-toolbar")
    const done = toolbar.getByRole("button", { name: "Vetëm Done", exact: true })
    const strikes = toolbar.getByRole("button", { name: "Vetëm me strikes > 0" })
    await strikes.click()
    await expect(toolbar.getByTestId("one-h-toolbar-done-total")).toHaveText("Total done: 1 · 11:50–14:20")
    await done.click()
    await expect(toolbar.getByTestId("one-h-toolbar-done-total")).toHaveText("Total done: 1 · 11:50–14:20")
    await expect(done).toHaveAttribute("aria-pressed", "true")
    await expect(strikes).toHaveAttribute("aria-pressed", "false")
    const visible = frame.locator('[data-report-task="true"]:visible')
    await expect(visible).toHaveCount(3)
    for (const task of await visible.all()) await expect(task).toHaveAttribute("data-task-status", "DONE")
    await expect(frame.locator('[data-bll-task-table] tr[data-report-task="true"]:visible')).toHaveCount(1)
    const print = frame.locator('[data-report-print-section]')
    await expect(print.locator('td[data-report-task="true"]:visible')).toHaveCount(1)
    await expect(print.locator('tr[data-task-card-row="dates"]:visible > td:visible')).toHaveCount(1)
    await expect(print.locator('tr[data-task-card-row="content"]:visible th').first()).toHaveAttribute("rowspan", "2")
    await page.getByRole("button", { name: role === "ADMIN" ? "Preview fresh report" : "Generate report", exact: true }).click()
    await expect(done).toHaveAttribute("aria-pressed", "true")
    await expect(visible).toHaveCount(3)
    await strikes.click()
    await expect(done).toHaveAttribute("aria-pressed", "false")
    await done.click()
    await done.click()
    await expect(visible).toHaveCount(12)
    await expect(print.locator('tr[data-task-card-row="content"]').first().locator("th").first()).toHaveAttribute("rowspan", "4")
  })
}

test("Done with no completed tasks hides empty groups and can be reset", async ({ page }) => {
  const frame = await openReport(page, "STAFF")
  const done = page.getByRole("button", { name: "Vetëm Done", exact: true })
  await done.click()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(0)
  await expect(frame.locator('[data-report-task-section]:visible')).toHaveCount(0)
  await expect(page.getByText("Nuk ka detyra Done në këtë raport.")).toBeVisible()
  await done.click()
  await expect(frame.locator('[data-report-task="true"]:visible')).toHaveCount(2)
})

for (const legacy of [false, true]) {
  test(`SHTYPI Today: Done filters paired cells and switches with Strikes (${legacy ? "legacy frozen" : "current"})`, async ({ page }, testInfo) => {
    const { frame, fixture } = await openPrintReport(page, { legacy })
    const totals = frame.locator("[data-report-filters-group]")
    const strikeTotal = "Total strikes: 2 · 10:00–11:00"
    const doneTotal = legacy ? "Total done: —" : "Total done: 1 · 10:00–11:00"
    await expect(totals.getByTestId("shtypi-strike-total")).toHaveText(strikeTotal)
    await expect(totals.getByTestId("shtypi-done-total")).toHaveText(doneTotal)
    const done = page.getByRole("button", { name: "Vetëm Done", exact: true })
    const strikes = page.getByRole("button", { name: "Vetëm detyrat me strikes > 0", exact: true })
    await strikes.click()
    await expect(page.getByText("Strikes blu · 10:00–11:00", { exact: true })).toBeVisible()
    await expect(frame.locator('td[data-task-id]:visible')).toHaveAttribute("data-task-id", fixture.strike_id)
    await done.click()
    await expect(strikes).toHaveAttribute("aria-pressed", "false")
    await expect(done).toHaveAttribute("aria-pressed", "true")
    await expect(frame.locator('td[data-task-id]:visible')).toHaveCount(1)
    await expect(frame.locator('td[data-task-id]:visible')).toHaveAttribute("data-task-id", fixture.done_id)
    await expect(totals.getByTestId("shtypi-strike-total")).toHaveText(strikeTotal)
    await expect(totals.getByTestId("shtypi-done-total")).toHaveText(doneTotal)
    await expect(frame.locator('tr[data-task-card-row="dates"]:visible > td:visible')).toHaveCount(1)
    await expect(frame.locator('tr[data-task-card-row="content"]:visible th').first()).toHaveAttribute("rowspan", "2")
    await page.screenshot({ path: testInfo.outputPath("shtypi-done.png"), fullPage: true })
    await done.click()
    await expect(frame.locator('td[data-task-id]:visible')).toHaveCount(8)
    await expect(frame.locator('tr[data-task-card-row="content"]').first().locator("th").first()).toHaveAttribute("rowspan", "4")
  })
}

test("SHTYPI Tomorrow keeps the filters limited to pages which already have Strikes", async ({ page }) => {
  const { frame } = await openPrintReport(page, { today: false })
  await expect(frame.getByTestId("shtypi-done-total")).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Vetëm Done", exact: true })).toHaveCount(0)
  await expect(page.getByRole("button", { name: "Vetëm detyrat me strikes > 0", exact: true })).toHaveCount(0)
})

for (const [today, embedded] of [[true, false], [false, false], [true, true], [false, true]]) {
  test(`SHTYPI ${today ? "Today" : "Tomorrow"}${embedded ? " in Admin Tasks" : ""} shows the symbols beside a scrolled task`, async ({ page }) => {
    await page.setViewportSize({ width: 1100, height: 640 })
    const { frame } = await openPrintReport(page, { today, live: true, embedded })
    const marker = frame.getByRole("button", { name: "Task marker", exact: true }).first()
    await marker.scrollIntoViewIfNeeded()
    const before = await marker.boundingBox()
    const scrollTop = await page.evaluate(() => document.querySelector('iframe[title$="generated email"]')!.getBoundingClientRect().top)
    expect(scrollTop).toBeLessThan(-1000)
    await marker.click()

    const picker = page.getByRole("dialog", { name: "Simbolet (maksimumi 2)" })
    await expect(picker).toBeVisible({ timeout: 2000 })
    const currentTop = await page.evaluate(() => document.querySelector('iframe[title$="generated email"]')!.getBoundingClientRect().top)
    expect(Math.abs(currentTop - scrollTop)).toBeLessThan(2)
    const box = (await picker.boundingBox())!
    expect(box.y).toBeGreaterThanOrEqual(0)
    expect(box.y + box.height).toBeLessThanOrEqual(640)
    expect(box.x).toBeGreaterThanOrEqual(0)
    expect(box.x + box.width).toBeLessThanOrEqual(1100)
    expect(Math.min(Math.abs(box.y - before!.y - before!.height), Math.abs(box.y + box.height - before!.y))).toBeLessThan(20)
    await page.keyboard.press("Escape")
    await expect(picker).toHaveCount(0)
    await expect(marker).toBeFocused()
  })
}

test("SHTYPI saves a GA symbol directly and keeps the saved comment", async ({ page }) => {
  const { frame, fixture } = await openPrintReport(page, { live: true, ga: true })
  const cell = frame.locator(`td[data-task-id="${fixture.strike_id}"]`)
  const comment = "Komenti ekzistues"
  await cell.evaluate((element, text) => { element.dataset.taskMarkerComment = text }, comment)
  await page.route(`**/api/tasks/${fixture.strike_id}/one-h-marker`, route => route.fulfill({ json: {
    one_h_marker: "KA", one_h_marker_by_ga: true, one_h_marker_comment: comment,
  } }))
  const request = page.waitForRequest(req => req.method() === "PATCH" && req.url().endsWith(`/${fixture.strike_id}/one-h-marker`), { timeout: 5000 })
  await cell.getByRole("button", { name: "Task marker", exact: true }).click()
  const picker = page.getByRole("dialog", { name: "Simbolet (maksimumi 2)" })
  await picker.getByRole("checkbox", { name: "KA", exact: true }).check()
  await picker.getByRole("button", { name: "Ruaj", exact: true }).click()
  expect((await request).postDataJSON()).toEqual({ one_h_marker: "KA", one_h_marker_comment: comment })
  await expect(page.getByPlaceholder("Write an optional comment...")).toHaveCount(0)
  await expect(cell.locator('[data-task-marker-symbol="KA"]')).toBeVisible()
  await cell.getByRole("button", { name: "View task comment" }).click()
  await expect(page.getByPlaceholder("Write an optional comment...")).toHaveValue(comment)
})
