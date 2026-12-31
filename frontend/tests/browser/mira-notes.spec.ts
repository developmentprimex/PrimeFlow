import { expect, test, type Locator, type Page } from "@playwright/test"

const user = { id: "22222222-2222-4222-8222-222222222222", full_name: "Arta Krasniqi", email: "arta@example.com", role: "STAFF", is_active: true, department_id: null }
const meetingId = "11111111-1111-4111-8111-111111111111"
const noteId = "33333333-3333-4333-8333-333333333333"
const archiveId = "44444444-4444-4444-8444-444444444444"
const note = { id: noteId, kind: "PX_NOTE", title: "Shënimet e regjistrimit", content: "Vendimi i ruajtur në Desktop.",
  status: "OPEN", note_id: noteId, created_at: "2026-10-28T09:30:00Z" }
const archive = { ...note, id: archiveId, note_id: archiveId, title: "Shënimi i vjetër", content: "Vendimi historik.", status: "CLOSED", shared_to_px: false }
const meeting = { id: meetingId, source: "desktop", title: "Takimi me ekipin", started_at: note.created_at,
  status: "SAVED", group: "OTHER", partial: false, open_count: 0 }

async function shell(page: Page, { failShare = false, role = user.role } = {}) {
  let shared = false
  const writes: string[] = []
  const signedInUser = { ...user, role }
  await page.addInitScript(({ user }) => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, { user: signedInUser })
  await page.route("http://127.0.0.1:8012/api/**", async route => {
    const request = route.request(), url = new URL(request.url()), path = url.pathname
    if (path === "/api/auth/me") return route.fulfill({ json: signedInUser })
    if (path === "/api/mira/status") return route.fulfill({ json: { enabled: false, live: null } })
    if (path === "/api/mira/meeting-catalog") {
      const group = url.searchParams.get("group")
      const items = group && group !== meeting.group ? [] : [meeting]
      return route.fulfill({ json: { items, total: items.length, follow_up: [], has_unlinked_notes: true } })
    }
    if (path === `/api/mira/meeting-catalog/desktop/${meetingId}`) return route.fulfill({ json: {
      ...meeting, host_ids: [], notes: [{ ...note, shared_to_px: shared }], transcript_allowed: false,
    } })
    if (path === `/api/mira/notes/${noteId}/meeting`) return route.fulfill({ json: { id: meetingId, source: "desktop" } })
    if (path === "/api/mira/unlinked-notes") {
      const offset = Number(url.searchParams.get("offset"))
      return route.fulfill({ json: { notes: offset ? [archive] : [{ ...archive, title: "Shënim më i ri" }], has_more: !offset } })
    }
    if (path.endsWith("/show-in-px-notes")) {
      writes.push(request.method() + " " + path)
      if (failShare) return route.fulfill({ status: 500, json: { detail: "Ruajtja dështoi." } })
      shared = true
      return route.fulfill({ json: { note_id: noteId, shared_to_px: true } })
    }
    return route.fulfill({ json: path.includes("count") ? { count: 0 } : [] })
  })
  return writes
}

test("the meeting list opens Desktop notes and sharing persists", async ({ page }) => {
  const writes = await shell(page)
  await page.goto("/mira?tab=shenimet")
  await page.getByRole("button", { name: "1H", exact: true }).click()
  await expect(page.getByText("Nuk ka takime për të shfaqur.")).toBeVisible()
  await page.getByRole("button", { name: "Të tjera", exact: true }).click()
  await page.getByRole("link", { name: /Takimi me ekipin.*Mira Desktop/ }).click()
  await expect(page.getByText(note.content)).toBeVisible()
  await expect(page.getByRole("link", { name: "Transkripti", exact: true })).toHaveCount(0)
  await page.getByRole("button", { name: "Shfaq në PX Notes" }).click()
  await expect(page.getByRole("link", { name: "Shfaqet në PX Notes" })).toBeVisible()
  expect(writes).toEqual([`POST /api/mira/notes/PX_NOTE/${noteId}/show-in-px-notes`])
  await page.reload()
  await expect(page.getByRole("link", { name: "Shfaqet në PX Notes" })).toBeVisible()
})

async function pasteFile(target: Locator, name: string, type: string) {
  return target.evaluate((element, file) => {
    const clipboardData = new DataTransfer()
    clipboardData.items.add(new File(["attachment"], file.name, { type: file.type }))
    return !element.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }))
  }, { name, type })
}

test("PX Notes attaches clipboard files when creating and editing", async ({ page }) => {
  await shell(page)
  await page.route("**/api/marker-comments?*", (route) => route.fulfill({ json: { items: [] } }))
  const date = new Date().toISOString()
  let savedNote = { id: noteId, status: "OPEN", note_type: "GA", created_at: date, updated_at: date, content: "Test clipboard", attachments: [] }
  const uploaded: Array<string | null> = []
  await page.route(/\/api\/ga-notes(?:\/[^/?]+(?:\/attachments)?)?(?:\?.*)?$/, async (route) => {
    const request = route.request()
    const path = new URL(request.url()).pathname
    if (path === `/api/ga-notes/${noteId}/attachments`) {
      uploaded.push(request.postData())
      return route.fulfill({ status: 201, json: [] })
    }
    if (request.method() === "POST" || request.method() === "PATCH") {
      savedNote = { ...savedNote, content: request.postDataJSON().content }
      return route.fulfill({ json: savedNote })
    }
    return route.fulfill({ json: path.endsWith(noteId) ? savedNote : [] })
  })
  await page.goto("/ga-ka-notes")
  const newNote = page.getByRole("textbox", { name: "Shënimi i ri" })
  await newNote.fill("Test clipboard")
  expect(await newNote.evaluate((element) => {
    const clipboardData = new DataTransfer()
    clipboardData.setData("text/plain", "ordinary text")
    return element.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }))
  })).toBe(true)
  expect(await pasteFile(newNote, "screenshot.png", "image/png")).toBe(true)
  await expect(page.getByText("screenshot.png", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Save note", exact: true }).filter({ visible: true }).click()
  await expect.poll(() => uploaded[0]).toContain('filename="screenshot.png"')

  await page.goto(`/ga-ka-notes?noteId=${noteId}`)
  const editor = page.getByRole("dialog", { name: "Edit Note" })
  expect(await pasteFile(editor.locator("textarea").first(), "document.pdf", "application/pdf")).toBe(true)
  await expect(editor.getByText("document.pdf", { exact: true })).toBeVisible()
  await editor.getByRole("button", { name: "Save changes", exact: true }).filter({ visible: true }).click()
  await expect.poll(() => uploaded[1]).toContain('filename="document.pdf"')
})

test("Task Details uploads pasted files to the task", async ({ page }) => {
  await shell(page)
  const date = new Date().toISOString()
  const attachment = { id: archiveId, filename: "document.pdf", size_bytes: 10 }
  let uploaded = false
  await page.route(`**/api/tasks/${noteId}`, (route) => route.fulfill({ json: {
    id: noteId, title: "Task clipboard", status: "TODO", task_type: "regular", created_at: date, updated_at: date,
  } }))
  await page.route(`**/api/tasks/${noteId}/attachments`, (route) => {
    if (route.request().method() === "POST") {
      expect(route.request().postData()).toContain('filename="document.pdf"')
      uploaded = true
      return route.fulfill({ status: 201, json: [attachment] })
    }
    return route.fulfill({ json: uploaded ? [attachment] : [] })
  })
  await page.goto(`/tasks/${noteId}`)
  const editor = page.locator("[data-task-attachment-editor]")
  await expect(editor.getByLabel("Attachments")).toBeVisible()
  await expect.poll(() => pasteFile(editor.locator("#task-title"), "document.pdf", "application/pdf")).toBe(true)
  await editor.getByRole("button", { name: "Upload files" }).click()
  await expect(editor.getByRole("button", { name: "document.pdf" })).toBeVisible()
  await page.reload()
  await expect(editor.getByRole("button", { name: "document.pdf" })).toBeVisible()
})

test("PX Notes compact confirmations jump to a row and require an explicit tick", async ({ page }) => {
  await shell(page)
  const date = new Date().toISOString()
  const item = { id: noteId, task_id: null, version: "v1", title: "SMM DSHB", created_at: date,
    source: false, points: ["1. AK: Kontrollo"], details: [], steps: [] }
  const reader = { user_id: user.id, name: user.full_name, confirmed_at: null }
  const colleague = { user_id: archiveId, name: "Other reader", confirmed_at: null }
  let writes = 0
  await page.route("**/api/marker-comments?*", route => route.fulfill({ json: { items: [] } }))
  await page.route(/\/api\/ga-notes(?:\?.*)?$/, route => route.fulfill({ json: [{
    id: noteId, content: "SMM DSHB\n[[added]]Shtuar nga Claude · 1. AK: Kontrollo[[/added]]",
    status: "OPEN", note_type: "GA", created_at: date, updated_at: date, attachments: [], confirmations: [reader, colleague],
  }, {
    id: archiveId, content: "Other assignment", from_claude: true,
    status: "OPEN", note_type: "GA", created_at: date, updated_at: date, attachments: [], confirmations: [colleague],
  }] }))
  await page.route("**/api/ga-notes/claude/unread", route => route.fulfill({ json: writes ? [] : [item] }))
  await page.route(`**/api/ga-notes/${noteId}/claude-read?version=v1`, route => {
    expect(route.request().method()).toBe("PUT")
    writes++
    return route.fulfill({ json: { claude_read_at: date, claude_read_by: user.id, confirmations: [{ ...reader, confirmed_at: date }, colleague] } })
  })
  await page.goto("/ga-ka-notes")
  const picker = page.getByRole("combobox", { name: "Për konfirmim nga Claude" })
  await expect(picker).toHaveText("Për konfirmim (1)")
  const mine = page.getByRole("button", { name: /Të miat/ })
  const other = page.getByRole("row").filter({ hasText: "Other assignment" })
  await expect(other).toBeVisible()
  await expect(mine).toHaveText("Të miat (1)")
  await mine.click()
  await expect(other).toHaveCount(0)
  await expect(page.getByText("Nga Claude · Për konfirmim", { exact: false })).toHaveCount(0)
  await picker.click()
  await page.getByRole("option", { name: item.title }).click()
  const row = page.getByRole("row").filter({ hasText: item.title })
  await expect(row.getByText("Kthehu te lista")).toBeVisible()
  await expect(row.locator(".claude-pending")).toContainText("1. AK: Kontrollo")
  await expect(row).toContainText("1 e re")
  await row.getByRole("button", { name: /Lexo pikat/ }).click()
  await expect(page.getByRole("dialog")).toContainText("1. AK: Kontrollo")
  await page.keyboard.press("Escape")
  expect(writes).toBe(0)
  await row.getByRole("checkbox", { name: /E lexova/ }).click()
  await expect(mine).toHaveText("Të miat (0)")
  await expect(row).toHaveCount(0)
  await mine.click()
  await expect(other).toBeVisible()
  await expect(row).toContainText("Konfirmuar")
  await expect(row.locator(".claude-pending")).toHaveCount(0)
  await expect(picker).toHaveCount(0)
  expect(writes).toBe(1)
})

test("PX Notes combines source and confirmation filters in the table, print and Excel", async ({ page }) => {
  await shell(page)
  await page.route("**/api/marker-comments?*", route => route.fulfill({ json: { items: [] } }))
  const date = new Date().toISOString()
  const fixture = { status: "OPEN", note_type: "GA", created_at: date, updated_at: date, attachments: [] }
  const reader = { user_id: user.id, name: user.full_name, confirmed_at: null }
  await page.route(/\/api\/ga-notes(?:\?.*)?$/, route => route.fulfill({
    json: [
      { ...fixture, id: "claude-note", content: "KRIJUAR NGA CLAUDE\nPërmbajtja", from_claude: true,
        claude_read_at: date, confirmations: [{ ...reader, confirmed_at: date }] },
      { ...fixture, id: "pending-note", content: "SHËNIM NË PRITJE", from_claude: true, confirmations: [reader] },
      { ...fixture, id: "manual-note", content: "KRIJUAR ME DORË", from_claude: false },
    ],
  }))
  await page.route("**/api/exports/ga-notes.xlsx?*", route => route.fulfill({ body: "mock spreadsheet" }))
  await page.goto("/ga-ka-notes")
  const claudeRow = page.getByRole("row").filter({ hasText: "KRIJUAR NGA CLAUDE" })
  await expect(claudeRow.getByText("Nga Claude", { exact: true })).toBeVisible()
  await expect(claudeRow.locator('[data-slot="badge"]').getByText("Nga Claude", { exact: true })).toBeVisible()
  const manualRow = page.getByRole("row").filter({ hasText: "KRIJUAR ME DORË" })
  await expect(manualRow).toBeVisible()
  await expect(manualRow.getByText("Nga Claude", { exact: true })).toHaveCount(0)

  const pendingRow = page.getByRole("row").filter({ hasText: "SHËNIM NË PRITJE" })
  const filters = page.getByRole("button", { name: /Burimi \/ Konfirmimi/ })
  await filters.click()
  await page.getByRole("menuitemradio", { name: "Nga Claude" }).click()
  await expect(claudeRow).toBeVisible()
  await expect(pendingRow).toBeVisible()
  await expect(manualRow).toHaveCount(0)
  await page.getByRole("menuitemradio", { name: "Të konfirmuara" }).click()
  await expect(filters).toHaveText("Burimi / Konfirmimi (2)")
  await expect(pendingRow).toHaveCount(0)
  await page.keyboard.press("Escape")
  await expect(filters).toBeFocused()

  await page.evaluate(() => {
    window.open = () => {
      const printOutput = document.createElement("template")
      printOutput.id = "test-print-output"
      document.body.append(printOutput)
      return {
        document: {
          write: (markup: string) => { printOutput.innerHTML = markup },
          close: () => {},
        },
        print: () => {},
        close: () => {},
      } as unknown as Window
    }
  })
  await page.getByRole("button", { name: "Print", exact: true }).click()
  const printed = await page.locator("#test-print-output").evaluate((node: HTMLTemplateElement) => node.content.textContent)
  expect(printed).toContain("Nga Claude")
  expect(printed).toContain("KRIJUAR NGA CLAUDE")
  expect(printed).not.toContain("SHËNIM NË PRITJE")
  expect(printed).not.toContain("KRIJUAR ME DORË")
  const excelRequest = page.waitForRequest(request => new URL(request.url()).pathname === "/api/exports/ga-notes.xlsx")
  await page.getByRole("button", { name: "Export Excel" }).click()
  const params = new URL((await excelRequest).url()).searchParams
  expect(params.get("from_claude")).toBe("true")
  expect(params.get("claude_read")).toBe("read")
})

for (const [path, endpoint] of [["ga-ka-notes", "ga-notes"], ["next-week-plan", "plan-notes"]]) {
  test(`${path} lists Emails under All Tasks/Notes and puts search with print and export`, async ({ page }) => {
    await shell(page)
    await page.route("**/api/marker-comments?*", route => route.fulfill({ json: { items: [] } }))
    await page.setViewportSize({ width: 1440, height: 1000 })
    const date = new Date().toISOString()
    const fixture = { status: "OPEN", note_type: "GA", created_at: date, updated_at: date, attachments: [] }
    await page.route(new RegExp(`/api/${endpoint}(?:\\?.*)?$`), route => route.fulfill({
      json: [
        { ...fixture, id: noteId, content: "EM IT: 08:00 EMAIL FILTER EXAMPLE" },
        { ...fixture, id: archiveId, content: "MANUAL NOTE EXAMPLE" },
      ],
    }))
    await page.goto(`/${path}`)
    const email = page.getByRole("row").filter({ hasText: "EMAIL FILTER EXAMPLE" })
    const manual = page.getByRole("row").filter({ hasText: "MANUAL NOTE EXAMPLE" })
    await expect(email).toBeVisible()
    await expect(manual).toBeVisible()
    const filter = page.getByRole("combobox").filter({ hasText: "All Tasks/Notes" })
    const search = page.getByRole("textbox", { name: "Search notes" })
    const print = page.getByRole("button", { name: "Print", exact: true })
    const excel = page.getByRole("button", { name: "Export Excel", exact: true })
    const [filterBox, searchBox, printBox, excelBox] = await Promise.all(
      [filter, search, print, excel].map(control => control.boundingBox()),
    )
    expect(searchBox!.y).toBeGreaterThan(filterBox!.y)
    expect(Math.abs(searchBox!.y - printBox!.y)).toBeLessThan(4)
    expect(printBox!.x).toBeGreaterThan(searchBox!.x + searchBox!.width)
    expect(excelBox!.x).toBeGreaterThan(printBox!.x)
    await filter.click()
    await page.getByRole("option", { name: "Emails", exact: true }).click()
    await expect(email).toBeVisible()
    await expect(manual).toHaveCount(0)
    await page.getByRole("combobox").filter({ hasText: "Emails" }).click()
    await page.getByRole("option", { name: "All Tasks/Notes", exact: true }).click()
    await expect(manual).toBeVisible()
  })
}

test("Claude read preview follows the note, task and added point across local views", async ({ page }) => {
  await shell(page, { role: "ADMIN" })
  await page.route("**/api/departments", route => route.fulfill({ json: [
    { id: "00000000-0000-4000-8000-000000000001", code: "DEV", name: "Development" },
  ] }))
  await page.route("**/api/marker-comments?*", route => route.fulfill({ json: { items: [] } }))
  await page.route("**/api/reports/daily?*", route => route.fulfill({ json: {
    day: new URL(route.request().url()).searchParams.get("day"),
    tasks_today: [], tasks_overdue: [], system_today: [], system_overdue: [],
  } }))
  const today = await page.evaluate(() => new Date().toLocaleDateString("sv-SE"))
  await page.route("**/api/common-view?*", route => route.fulfill({ json: {
    week_start: new URL(route.request().url()).searchParams.get("week_start"),
    requested: ["tasks"], included: ["tasks"], missing: [],
    items: { late: [], absent: [], leave: [], externalHoliday: [], priority: [], bz: [], feedback: [], blocked: [], oneH: [],
      personal: [{ taskId: noteId, title: "Detyrë ekzistuese në PX\n1. Përgatit dokumentet.\n2. Dërgo dokumentet.",
        person: "Arta", date: today, status: "TODO" }],
      r1: [], problems: [], external: [], internal: [] },
  } }))

  await page.goto("/ga-ka-notes?preview=claude")
  await expect(page.getByRole("columnheader", { name: "LEXUAR", exact: true })).toBeVisible()
  const note = page.getByRole("row").filter({ hasText: "Pamje prove · Shënim i ri" })
  await expect(note.locator("td")).toHaveCount(14)
  const author = note.locator("td").nth(7)
  await expect(author.getByText("Claude", { exact: true })).toBeVisible()
  await expect.poll(() => author.locator("img").evaluate((img: HTMLImageElement) => img.naturalWidth)).toBeGreaterThan(0)
  const readCell = note.locator("td").nth(4)
  const discussion = note.locator("td").nth(3).getByRole("button")
  await expect(discussion).toHaveText("YES")
  await expect(discussion).toHaveAttribute("aria-pressed", "false")
  await discussion.click()
  await expect(discussion).toHaveAttribute("aria-pressed", "true")
  await expect(readCell.getByRole("button", { name: "Lexoje" })).toBeVisible()
  await readCell.getByRole("button", { name: "Lexoje" }).click()
  await expect(readCell.getByText("E lexuar")).toBeVisible()
  await expect(discussion).toHaveAttribute("aria-pressed", "true")
  await page.getByRole("button", { name: /Burimi \/ Konfirmimi/ }).click()
  await page.getByRole("menuitemradio", { name: "Në pritje", exact: true }).click()
  await expect(note).toHaveCount(0)

  await page.goto("/departments/development?view=mine&daily=full&preview=claude")
  const dailyPreview = page.getByRole("region", { name: "Prova e etiketave Claude" })
  await expect(dailyPreview.getByRole("columnheader", { name: "LEXUAR", exact: true })).toBeVisible()
  const dailyTask = dailyPreview.getByRole("row").filter({ hasText: "Përgatit ofertën për klientin" })
  await expect(dailyTask.getByRole("cell").last().getByRole("button", { name: "Lexoje" })).toBeVisible()
  const dailyTable = page.locator(".daily-report-table").filter({
    has: page.getByRole("columnheader", { name: "LEXUAR", exact: true }),
  })
  await expect(dailyTable.getByRole("row").filter({ hasText: "Kontrollo materialet e projektit" })
    .getByRole("cell").last().getByRole("button", { name: "Lexoje" })).toBeVisible()

  await page.goto("/common?preview=claude")
  await expect(page.getByRole("region", { name: "Prova e etiketave Claude" })).toHaveCount(0)
  const taskLane = page.locator(".swimlane-row-personalPX .swimlane-content")
  const task = taskLane.locator('[data-claude-preview-task="task"]')
  await expect(task.getByText("Përgatit ofertën për klientin", { exact: true })).toBeVisible()
  await task.getByRole("button", { name: "Lexoje" }).click()
  await expect(task.getByText("E lexuar")).toBeVisible()
  const parentTask = taskLane.locator(".swimlane-cell").filter({ hasText: "Detyrë ekzistuese në PX" })
  const point = parentTask.locator('[data-claude-preview-task="point"]')
  await expect(point.getByRole("img", { name: "Shtuar nga Claude" })).toBeVisible()
  await expect(parentTask.locator(".swimlane-title-text")).toHaveText(/Përgatit dokumentet\.[\s\S]*Kontrollo ofertën\.[\s\S]*Dërgo dokumentet\./)
  await point.getByRole("button", { name: "Lexoje" }).click()

  await page.goto("/departments/development?view=mine&daily=full&preview=claude")
  await expect(dailyPreview.getByText("Të gjitha rastet e provës janë lexuar.")).toBeVisible()
  await expect(page.getByRole("row").filter({ hasText: "Kontrollo materialet e projektit" }).getByRole("img", { name: "Shtuar nga Claude" })).toBeVisible()
})

test("PX Notes moves the internal meeting action into Edit", async ({ page }) => {
  await shell(page, { role: "ADMIN" })
  await page.route("**/api/marker-comments?*", route => route.fulfill({ json: { items: [] } }))
  const date = new Date().toISOString()
  const convertedNote = {
    id: noteId, status: "OPEN", note_type: "GA", content: "Shënim me detyrë",
    is_converted_to_task: true, created_at: date, updated_at: date, attachments: [],
  }
  await page.route(/\/api\/ga-notes(?:\?.*)?$/, route => route.fulfill({ json: [convertedNote] }))
  await page.route(`**/api/ga-notes/${noteId}`, route => route.fulfill({ json: convertedNote }))

  await page.goto("/ga-ka-notes")
  await expect(page.getByRole("columnheader", { name: "INT", exact: true })).toHaveCount(0)
  const row = page.getByRole("row").filter({ hasText: convertedNote.content })
  await row.getByRole("cell").last().getByRole("button", { name: "Edit", exact: true }).click()
  await page.getByRole("button", { name: "Krijo takim intern" }).click()
  await expect(page.getByRole("dialog", { name: "Create Internal Meeting" })).toBeVisible()
})

test("meeting dates appear once in the list and in meeting details", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await shell(page)
  const discord = { ...meeting, id: "discord-meeting", source: "discord", group: "1H",
    title: "1H 820/10/11/1150/1420/16 · 24.11.2026 08:08", started_at: "2026-11-24T07:08:00Z" }
  const agent = { ...discord, id: "agent-meeting", recorder: "ai_agent", group: "AI_AGENT",
    title: "Mira Zhvillim", created_task_count: 1, created_note_count: 2 }
  await page.route("**/api/mira/meeting-catalog?*", route => route.fulfill({
    json: { items: [discord, agent, meeting], total: 3, follow_up: [] },
  }))
  for (const item of [discord, agent]) {
    await page.route(`**/api/mira/meeting-catalog/discord/${item.id}`, route => route.fulfill({
      json: { ...item, host_ids: [], notes: [], transcript: [] },
    }))
  }
  await page.goto("/mira?tab=takimet")
  const discordRow = page.getByRole("link", { name: /^1H 820/ })
  const desktopRow = page.getByRole("link", { name: /^Takimi me ekipin/ })
  await expect(discordRow.locator("time")).toHaveText("24.11.2026 08:08")
  await expect(discordRow.getByText("1H 820/10/11/1150/1420/16", { exact: true })).toBeVisible()
  await expect(discordRow.getByText("24.11.2026 08:08", { exact: false })).toHaveCount(1)
  await expect(desktopRow.locator("time")).toHaveText("28.10.2026 10:30")
  expect((await discordRow.locator("time").boundingBox())?.x).toBe((await desktopRow.locator("time").boundingBox())?.x)
  await expect(page.getByRole("button", { name: "ZHVILLIM", exact: true })).toBeVisible()
  const agentRow = page.getByRole("link", { name: /^ZHVILLIM/ })
  await expect(discordRow.getByText("1H", { exact: true })).toHaveCount(0)
  await expect(discordRow.getByText("Discord", { exact: true })).toHaveCount(0)
  await expect(agentRow.getByText("ZHVILLIM", { exact: true })).toHaveCount(1)
  await expect(agentRow.getByText("Discord", { exact: true })).toHaveCount(0)
  await expect(discordRow.locator("img")).toHaveAttribute("src", /mira-avatar\.png/)
  await expect(agentRow.locator("img")).toHaveAttribute("src", /mira-ai-agent-avatar\.png/)
  await expect(agentRow.getByText("1 detyrë e krijuar")).toBeVisible()
  await expect(agentRow.getByText("2 shënime të krijuara")).toBeVisible()
  await discordRow.click()
  const heading = page.getByRole("heading", { name: "1H 820/10/11/1150/1420/16 · 24.11.2026 08:08", exact: true })
  await expect(heading.locator("time")).toHaveText("24.11.2026 08:08")
  await expect(heading.locator("..").getByText("24.11.2026 08:08", { exact: false })).toHaveCount(1)
  await page.getByRole("link", { name: "Kthehu te takimet" }).click()
  await agentRow.click()
  await expect(page.getByRole("heading", { name: "ZHVILLIM · 24.11.2026 08:08", exact: true })).toBeVisible()
})

test("a Development transcript can save a proposed update to the selected task", async ({ page }) => {
  await shell(page)
  const segment = { id: "speech-segment", start_ms: 5000, end_ms: 8500, speaker: "Arta",
    text: "Katalogu është në pritje të fotove." }
  const proposal = { id: "proposal", segment_id: segment.id, start_ms: segment.start_ms, speaker: segment.speaker,
    reference: "Katalogu", evidence: segment.text, comment: "Në pritje të fotove.",
    candidates: [
      { id: "catalog-a", title: "Katalogu", assignee: "Arta", project: "Produkte A" },
      { id: "catalog-b", title: "Katalogu", assignee: "Arta", project: "Produkte B" },
    ] }
  const path = `**/api/mira/meeting-catalog/discord/${meetingId}`
  await page.route(path, route => route.fulfill({ json: {
    ...meeting, source: "discord", recorder: "ai_agent", transcript: [segment], notes: [], host_ids: [],
  } }))
  await page.route(`${path}/task-comments`, route => {
    const analyzed = route.request().method() === "POST"
    return route.fulfill({ json: { analyzed, proposals: analyzed ? [proposal] : [] } })
  })
  await page.route(`${path}/task-comments/proposal`, route => {
    expect(route.request().postDataJSON()).toEqual({ task_id: "catalog-b" })
    return route.fulfill({ json: { saved_task_id: "catalog-b" } })
  })

  await page.goto(`/mira?tab=takimet&meeting=${meetingId}&source=discord`)
  await page.getByRole("button", { name: "Analizo transkriptin" }).click()
  await expect(page.getByRole("link", { name: "Arta · 00:05" })).toHaveAttribute("href", /#segment-speech-segment$/)
  await expect(page.getByRole("button", { name: "Ruaj komentin" })).toBeDisabled()
  await page.getByRole("combobox", { name: "Zgjidh detyrën" }).selectOption("catalog-b")
  await page.getByRole("button", { name: "Ruaj komentin" }).click()
  await expect(page.getByRole("link", { name: "Komenti u ruajt te detyra" })).toHaveAttribute("href", "/tasks/catalog-b")
  await page.getByRole("link", { name: "Arta · 00:05" }).click()
  await expect(page.locator("#segment-speech-segment")).toHaveAttribute("data-source", "true")
})

test("switching Development meeting tabs keeps one task comments panel", async ({ page }) => {
  await shell(page)
  const segment = { id: "speech-segment", start_ms: 5000, end_ms: 8500, speaker: "Arta",
    text: "Pikat e takimit." }
  const path = `**/api/mira/meeting-catalog/discord/${meetingId}`
  await page.route(path, route => route.fulfill({ json: {
    ...meeting, source: "discord", recorder: "ai_agent", transcript: [segment], notes: [], host_ids: [],
  } }))
  await page.route(`${path}/task-comments`, route => route.fulfill({ json: { analyzed: true, proposals: [{
    id: "comment-1", comment: "Kontrollo pikën e takimit.", reference: "", evidence: segment.text,
    speaker: segment.speaker, start_ms: segment.start_ms, segment_id: segment.id, candidates: [],
  }] } }))

  await page.goto(`/mira?tab=takimet&meeting=${meetingId}&source=discord&view=quick`)
  const navigation = page.getByRole("navigation", { name: "Pamjet e takimit" })
  const proposal = page.getByText("Kontrollo pikën e takimit.")
  const expand = page.getByRole("button", { name: "Shfaq komentet" })
  await expect(expand).toHaveAttribute("aria-expanded", "false")
  await expect(proposal).toBeHidden()
  await expand.click()
  await expect(proposal).toBeVisible()
  for (const name of ["Shënimet dhe transkripti", "Përmbledhja", "Pikat e takimit", "Shënimet dhe transkripti", "Përmbledhja"]) {
    const tab = navigation.getByRole("link", { name, exact: true })
    await tab.click()
    await expect(tab).toHaveAttribute("aria-current", "page")
    await expect(page.getByRole("heading", { name: "Komente për detyrat" })).toHaveCount(1)
    await expect(proposal).toBeVisible()
  }
  await page.getByRole("button", { name: "Mbyll komentet" }).click()
  await expect(proposal).toBeHidden()
  await expect(page.getByRole("tab", { name: "Raportet e Ganës" })).toBeVisible()
})

test("a generated BZ report reopens without another generation request", async ({ page }) => {
  await shell(page, { role: "ADMIN" })
  const path = `**/api/mira/meeting-catalog/discord/${meetingId}`
  await page.route(path, route => route.fulfill({ json: {
    ...meeting, source: "discord", recorder: "primary", bz_available: true, notes: [], host_ids: [],
    transcript: [{ id: "speech", start_ms: 5000, end_ms: 8500, speaker: "Arta", text: "Kontrollo afatin." }],
  } }))
  const taskId = "55555555-5555-4555-8555-555555555555"
  const result = {
    model: "gpt-6.2-sol", partial: false, info: [{ label: "Takimi", result: "1H" }],
    task_details: { [taskId]: { status: "IN_PROGRESS" } },
    points: [{
      text: "Kontrollo afatin.", segment_id: "speech", start_ms: 5000, task_id: taskId,
      task_title: "Detyra e takimit", status: "partial", reason: "Data e re mungon.",
      proposal: "Shto datën e re.", candidates: [],
    }],
  }
  let generated = 0
  let accepted: { task_id: string; segment_id: string; proposal: string } | undefined
  await page.route(`${path}/bz-report/checks`, route => route.fulfill({ json: {
    ko1: generated ? result : null, ko2: null, automatic: null, accepted_proposals: accepted ? [accepted] : [],
  } }))
  await page.route(`${path}/bz-report/accept`, route => {
    const { index, task_id, segment_id, proposal } = route.request().postDataJSON()
    expect(index).toBe(0)
    accepted = { task_id, segment_id, proposal }
    return route.fulfill({ json: accepted })
  })
  await page.route(`${path}/bz-report`, route => {
    generated++
    return route.fulfill({ json: result })
  })
  await page.goto(`/mira?tab=takimet&meeting=${meetingId}&source=discord&view=bz`)
  const generate = page.getByRole("button", { name: "Gjenero raportin BZ" })
  await generate.click()
  await expect(page.getByRole("heading", { name: "Rezultati final" })).toBeVisible()
  await page.reload()
  await expect(page.getByRole("heading", { name: "Rezultati final" })).toBeVisible()
  const tables = page.getByRole("region", { name: "Raporti BZ" }).getByRole("table")
  await expect(tables).toHaveCount(2)
  for (const [index, heading, content] of [
    [0, "Pika e diskutuar", "Kontrollo afatin."],
    [1, "Plotësimi i propozuar", "Shto datën e re."],
  ] as const) {
    const table = tables.nth(index)
    await expect(table.getByRole("columnheader")).toHaveText(["Titulli", heading, "Statusi", "Barazimi"])
    await expect(table.getByRole("link", { name: "Detyra e takimit" })).toHaveAttribute("href", `/tasks/${taskId}`)
    await expect(table.getByRole("cell").nth(1)).toContainText(content)
    await expect(table.getByRole("cell").nth(1).getByRole("link")).toHaveAttribute("href", /#segment-speech$/)
    await expect(table.getByText("In progress", { exact: true })).toHaveClass(/bg-yellow-200/)
    await expect(table.getByText("Barazohet pjesërisht", { exact: true })).toHaveClass(/bg-yellow-200/)
    await expect(table.getByText("Data e re mungon.")).toBeVisible()
  }
  await expect(generate).toHaveCount(0)
  expect(generated).toBe(1)
  await tables.nth(1).getByRole("button", { name: "Prano", exact: true }).click()
  expect(accepted).toEqual({ task_id: taskId, segment_id: "speech", proposal: "Shto datën e re." })
  await expect(page.getByText("U shtua në titull")).toHaveClass(/bg-blue-100/)
  await page.reload()
  await expect(page.getByText("U shtua në titull")).toBeVisible()
  await expect(page.getByRole("button", { name: "Prano", exact: true })).toHaveCount(0)
})

test("a meeting opens its own report in the Mira GA archive", async ({ page }) => {
  await shell(page)
  const day = "2026-10-28"
  const reportId = "55555555-5555-4555-8555-555555555555"
  const other = { id: "66666666-6666-4666-8666-666666666666", kind: "M3", date: day, slot: "16:30",
    status: "SENT", subject: "Asistenti GA · M3", finished_at: null }
  const matching = { ...other, id: reportId, kind: "M1", slot: "09:00", subject: "Asistenti GA · M1" }
  await page.route(`**/api/mira/meeting-catalog/discord/${meetingId}`, route => route.fulfill({ json: {
    ...meeting, source: "discord", recorder: "primary", transcript: [], notes: [], host_ids: [],
    ga_report: { id: reportId, date: day },
  } }))
  await page.route("**/api/ga-assistant/reports?*", route =>
    route.fulfill({ json: { reports: [other, matching], has_more: false } }))
  await page.route(`**/api/ga-assistant/reports/${reportId}`, route =>
    route.fulfill({ json: { ...matching, recipient_emails: ["ga@primexeu.com"], summary: "4/10 detyra të raportuara." } }))

  await page.goto(`/mira?tab=takimet&meeting=${meetingId}&source=discord`)
  await page.getByRole("link", { name: "Shiko raportin e Ganës" }).click()
  await expect(page.getByRole("tab", { name: "Raportet e Ganës" })).toHaveAttribute("aria-selected", "true")
  await expect(page.getByLabel("Data", { exact: true })).toHaveValue(day)
  await expect(page.getByRole("heading", { name: matching.subject })).toBeVisible()
  await expect(page.getByText("4/10 detyra të raportuara.")).toBeVisible()
  await expect(page.getByRole("button", { name: /M3/ })).toBeVisible()

  await page.goto("/ga-reports")
  await expect(page).toHaveURL(/\/mira\?tab=raportet-ga$/)
  await expect(page.getByRole("tab", { name: "Raportet e Ganës" })).toHaveAttribute("aria-selected", "true")
})

test("the Mira comments tab shows provenance and links a pending comment", async ({ page }) => {
  await shell(page)
  let taskId: string | null = null
  const proposal = { id: "proposal", comment: "Pret fotot.", speaker: "Arta", start_ms: 5000,
    reference: "Katalogu", evidence: "Katalogu pret fotot.", segment_id: "speech-segment",
    candidates: [{ id: "catalog", title: "Katalogu", assignee: "Arta", project: "Produkte" }] }
  const source = `/mira?tab=takimet&meeting=${meetingId}&source=discord&view=transcript#segment-speech-segment`
  await page.route("**/api/mira/task-comments?*", route => {
    const status = new URL(route.request().url()).searchParams.get("status")
    const row = { ...proposal, task_id: taskId, task_title: taskId && "Katalogu", meeting_id: meetingId,
      meeting_title: "Takimi Zhvillim", meeting_date: "2026-12-01", source_url: source }
    return route.fulfill({ json: { items: status === "pending" && taskId ? [] : [row], has_more: false } })
  })
  const path = `**/api/mira/meeting-catalog/discord/${meetingId}/task-comments`
  await page.route(path, route => route.fulfill({ json: { proposals: [proposal] } }))
  await page.route(`${path}/proposal`, route => {
    taskId = route.request().postDataJSON().task_id
    return route.fulfill({ json: { saved_task_id: taskId } })
  })

  await page.goto("/comments")
  await page.getByRole("link", { name: "Nga Mira" }).click()
  const table = page.getByRole("table", { name: "Komentet e detyrave nga Mira" })
  await expect(table.getByRole("link", { name: "Takimi Zhvillim · 00:05" })).toHaveAttribute("href", source)
  await expect(table.getByRole("cell", { name: "Arta", exact: true })).toBeVisible()
  await expect(table.locator("time")).toHaveAttribute("datetime", "2026-12-01")
  await page.getByRole("combobox", { name: "Gjendja e komentit" }).selectOption("pending")
  await table.getByRole("button", { name: "Pret lidhje me detyrën" }).click()
  await table.getByRole("combobox", { name: "Zgjidh detyrën" }).selectOption("catalog")
  await table.getByRole("button", { name: "Ruaj komentin" }).click()
  await expect(page.getByText("Nuk ka komente nga Mira për këtë gjendje.")).toBeVisible()
  await page.getByRole("combobox", { name: "Gjendja e komentit" }).selectOption("saved")
  await expect(table.getByRole("link", { name: "Katalogu" })).toHaveAttribute("href", "/tasks/catalog")
})

test("a staff member can approve a 1H reason once from the report inbox", async ({ page }) => {
  await shell(page)
  const taskId = "99999999-1111-4222-8333-999999999999"
  let saved = false
  const item = { id: "proposal", meeting_id: meetingId, meeting_title: "Mira 1H",
    meeting_date: "2026-12-01", source_url: "/mira?view=transcript#segment-source", speaker: "Arta",
    reference: "XXXLutz", reason: "TECHNICAL_PROBLEM", comment: "Webi nuk po punon.", continuation: "",
    suggested_task_id: taskId, suggested_task_title: "XXXLutz", reports: ["M2", "M3"] }
  await page.route("**/api/mira/report-proposals?*", route => {
    const filters = new URL(route.request().url()).searchParams
    const previous = { ...item, id: "previous", meeting_date: "2026-11-28",
      reference: "Projekt i mëparshëm", suggested_task_title: "Projekt i mëparshëm", task_id: null }
    const rows = [{ ...item, task_id: saved ? taskId : null }, previous].filter(row =>
      (!filters.has("day") || filters.get("day") === row.meeting_date)
      && (filters.get("status") === "all" || (filters.get("status") === "saved" ? row.task_id : !row.task_id)))
    return route.fulfill({ json: { items: rows, has_more: false, recordings: [] } })
  })
  await page.route(`**/api/mira/meeting-catalog/discord/${meetingId}/task-comments/proposal`, route => {
    expect(route.request().postDataJSON()).toEqual({ task_id: taskId, reason: "TECHNICAL_PROBLEM",
      comment: "Webi nuk po punon.", continuation: "" })
    saved = true
    return route.fulfill({ json: { saved_task_id: taskId } })
  })
  await page.goto("/mira?tab=propozimet")
  const table = page.getByRole("table", { name: "Propozimet e Mira-s" })
  await expect(table.getByRole("row")).toHaveCount(3)
  await expect(page.getByLabel("Data", { exact: true })).toHaveValue("")
  await page.getByLabel("Data", { exact: true }).fill("2026-12-01")
  await page.getByRole("combobox", { name: "Gjendja" }).selectOption("pending")
  await expect(table.getByRole("row")).toHaveCount(2)
  await expect(page.getByText("Mira propozon", { exact: true })).toBeVisible()
  await expect(table.getByRole("columnheader", { name: "Arsyeja", exact: true })).toBeVisible()
  await expect(page.getByText("Problem teknik", { exact: true })).toBeVisible()
  await expect(table.getByRole("columnheader", { name: "Komenti", exact: true })).toBeVisible()
  await expect(page.getByText("XXXLutz", { exact: true })).toBeVisible()
  await expect(page.getByRole("combobox", { name: "Detyra", exact: true })).toHaveCount(0)
  await expect(page.getByRole("link", { name: "Hap te M2 PIKAT" })).toHaveAttribute("href", "/m2-reporting-points?date=2026-12-01")
  await page.getByRole("button", { name: "Aprovo" }).click()
  await expect(page.getByText("Nuk ka propozime për filtrat e zgjedhur.")).toBeVisible()
  await page.getByRole("combobox", { name: "Gjendja" }).selectOption("saved")
  await expect(page.getByText("Përditësim i aprovuar", { exact: true })).toBeVisible()
  await expect(page.getByRole("button", { name: "Aprovo" })).toHaveCount(0)
})

test("Mira proposals includes Development and lets staff link a pending comment", async ({ page }) => {
  await shell(page)
  const day = "2026-12-01"
  const path = `**/api/mira/meeting-catalog/discord/${meetingId}/task-comments`
  const proposal = { id: "dev-comment", comment: "Presim fotot.", reference: "Katalogu", speaker: "Arta",
    evidence: "Katalogu pret fotot.", candidates: [{ id: "catalog", title: "Katalogu" }] }
  const dev = { ...proposal, meeting_id: meetingId, meeting_kind: "development", meeting_title: "Takimi i zhvillimit",
    meeting_date: day, source_url: "/mira?view=transcript#segment-dev", reports: [], task_id: null, task_title: null }
  const oneHour = { ...dev, id: "1h-comment", comment: "Kontrolli u bë.", meeting_kind: "1h", meeting_title: "Takimi i orës",
    suggested_task_id: "other-task" }
  let saved = false
  await page.route("**/api/mira/report-proposals?*", route => {
    const kind = new URL(route.request().url()).searchParams.get("kind")
    const rows = [oneHour, saved ? { ...dev, task_id: "catalog", task_title: "Katalogu" } : dev]
    return route.fulfill({ json: { items: rows.filter(row => kind === "all" || row.meeting_kind === kind),
      has_more: false, recordings: [] } })
  })
  await page.route(path, route => route.fulfill({ json: { proposals: [proposal] } }))
  await page.route(`${path}/dev-comment`, route => {
    expect(route.request().postDataJSON()).toEqual({ task_id: "catalog" })
    saved = true
    return route.fulfill({ json: { saved_task_id: "catalog" } })
  })

  await page.goto("/mira?tab=propozimet")
  const table = page.getByRole("table", { name: "Propozimet e Mira-s" })
  await expect(table.getByRole("row")).toHaveCount(3)
  await page.getByLabel("Lloji i takimit").selectOption("development")
  await expect(table.getByRole("row")).toHaveCount(2)
  await expect(table.getByText("Takimi i orës")).toHaveCount(0)
  await table.getByRole("button", { name: "Lidh me detyrën" }).click()
  await table.getByRole("button", { name: "Ruaj komentin" }).click()
  await expect(table.getByRole("link", { name: "Katalogu" })).toHaveAttribute("href", "/tasks/catalog")
})

test("staff see and approve 1H proposals in M2 and M3", async ({ page }) => {
  await shell(page)
  const day = "2026-12-01"
  const examples = [
    { id: "web", title: "XXXLutz – Importi i produkteve", reason: "TECHNICAL_PROBLEM", comment: "Importi nuk vazhdoi sepse faqja e XXXLutz ende nuk punon.", continuation: "", reports: ["M2", "M3"] },
    { id: "photos", title: "PURIS – Fotot e katalogut", reason: "WAITING_CLIENT", comment: "Presim fotot e katalogut nga klienti.", continuation: "", reports: ["M3"] },
    { id: "pm", title: "HOME24 – Kontrolli i çmimeve", reason: "OTHER_URGENCY", comment: "Kontrolli mbeti për pas pauzës për shkak të një urgjence tjetër.", continuation: "PO", reports: ["M2"] },
  ]
  const saved = new Set<string>()
  const proposals = examples.map(example => ({ ...example, meeting_id: meetingId, meeting_title: "Mira 1H",
    meeting_date: day, speaker: "Arta", reference: example.title, suggested_task_title: example.title,
    suggested_task_id: `task-${example.id}`, task_title: example.title,
    source_url: `/mira?tab=takimet&meeting=${meetingId}&source=discord&view=transcript#segment-demo-${example.id}` }))
  await page.route("**/api/mira/report-proposals?*", route => {
    const status = new URL(route.request().url()).searchParams.get("status")
    const items = proposals.filter(item => status === "saved" ? saved.has(item.id) : !saved.has(item.id))
      .map(item => ({ ...item, task_id: saved.has(item.id) ? item.suggested_task_id : null }))
    return route.fulfill({ json: { items, has_more: false, recordings: [] } })
  })
  await page.route(`**/api/mira/meeting-catalog/discord/${meetingId}/task-comments/*`, route => {
    const id = new URL(route.request().url()).pathname.split("/").at(-1)!
    const item = proposals.find(proposal => proposal.id === id)!
    expect(route.request().postDataJSON()).toMatchObject({ task_id: item.suggested_task_id, reason: item.reason })
    saved.add(id)
    return route.fulfill({ json: { saved_task_id: item.suggested_task_id } })
  })
  const rowsFor = (kind: string) => proposals.filter(item => item.reports.includes(kind)).map(item => ({
    task_id: item.suggested_task_id, title: item.title, assignees: "AK", department: "DEV", project: "Katalogë",
    am_pm: "AM", task_type: "1H", status: "TODO", priority: "08:00", due_label: "SOT", progress: 0,
    reason: saved.has(item.id) ? "Problem teknik" : "-", comment: saved.has(item.id) ? item.comment : "-",
    mira_source_url: saved.has(item.id) ? item.source_url : undefined,
  }))
  for (const kind of ["M2", "M3"]) {
    const path = kind.toLowerCase()
    await page.route(`**/api/${path}-reporting-points?*`, route => route.fulfill({ json: {
      id: `demo-${path}`, report_date: day, subject: `PIKAT PËR RAPORTIM ${kind}`, status: "DRAFT", sent_at: null,
      generated_at: `${day}T10:00:00Z`, manual_answers: {},
      data: kind === "M2" ? { unfinished_priority: rowsFor(kind) } : { untouched: rowsFor(kind) },
    } }))
  }
  const screenshotDir = process.env.MIRA_DEMO_OUTPUT
  const capture = async (name: string, target = page.locator("main")) => {
    if (screenshotDir) await target.screenshot({ path: `${screenshotDir}/${name}.png`, animations: "disabled" })
  }
  await page.setViewportSize({ width: 1440, height: 1000 })
  await page.goto(`/reports/mira-approvals?date=${day}`)
  await expect(page.getByRole("button", { name: "Aprovo", exact: true })).toHaveCount(3)
  await expect(page.getByText("Në pritje të klientit", { exact: true })).toBeVisible()
  await expect(page.getByText("Vazhdon në PM: Po", { exact: true })).toBeVisible()
  await capture("01-propozimet")

  await page.goto(`/m3-reporting-points?date=${day}`)
  const m3Pending = page.getByRole("row").filter({ hasText: examples[0].title })
  await expect(m3Pending.getByText("Arsyeja e propozuar", { exact: true })).toBeVisible()
  await expect(m3Pending.getByText("Komenti i propozuar", { exact: true })).toBeVisible()

  await page.goto(`/m2-reporting-points?date=${day}`)
  const m2 = page.getByRole("row").filter({ hasText: examples[0].title })
  await expect(m2.getByRole("button", { name: "Aprovo" })).toBeVisible()
  await expect(m2.getByText("Arsyeja e propozuar", { exact: true })).toBeVisible()
  await expect(m2.getByText("Komenti i propozuar", { exact: true })).toBeVisible()
  await capture("02-m2-para-aprovimit", m2)
  await m2.getByRole("button", { name: "Aprovo" }).click()
  await expect(m2.getByRole("link", { name: "Burimi · Mira" })).toBeVisible()
  await capture("03-m2-pas-aprovimit", m2)

  await page.goto(`/m3-reporting-points?date=${day}`)
  const m3 = page.getByRole("row").filter({ hasText: examples[0].title })
  await expect(m3.getByText("Problem teknik", { exact: true })).toBeVisible()
  await expect(m3.getByRole("button", { name: "Aprovo" })).toHaveCount(0)
  await capture("04-m3-i-njejti-aprovim", m3)
  expect([...saved]).toEqual(["web"])
})

test("a manager can rename a Discord recording from the catalog", async ({ page }) => {
  await shell(page, { role: "MANAGER" })
  let item = { ...meeting, source: "discord", group: "AI_AGENT", recorder: "ai_agent", title: "ZHVILLIM", has_custom_title: false }
  await page.route("**/api/mira/meeting-catalog?*", route => route.fulfill({
    json: { items: [item], total: 1, follow_up: [] },
  }))
  await page.route(`**/api/mira/meeting-catalog/discord/${meetingId}/title`, route => {
    expect(route.request().method()).toBe("PATCH")
    expect(route.request().postDataJSON()).toEqual({ title: "Oferta e Modeco" })
    item = { ...item, title: "Oferta e Modeco", has_custom_title: true }
    return route.fulfill({ json: { title: item.title } })
  })
  await page.route(`**/api/mira/meeting-catalog/discord/${meetingId}`, route => route.fulfill({
    json: { ...item, host_ids: [], notes: [], transcript: [] },
  }))

  await page.goto("/mira?tab=takimet")
  await page.getByRole("button", { name: "Redakto titullin: ZHVILLIM" }).click()
  const dialog = page.getByRole("dialog", { name: "Redakto titullin e takimit" })
  await dialog.getByRole("textbox", { name: "Titulli i takimit" }).fill("Oferta e Modeco")
  await dialog.getByRole("button", { name: "Ruaj" }).click()
  await expect(dialog).toBeHidden()
  await page.getByRole("link", { name: /^Oferta e Modeco/ }).click()
  await expect(page.getByRole("heading", { name: /^Oferta e Modeco/ })).toBeVisible()
})

test("a PX Notes link opens the exact note and failed sharing keeps the action available", async ({ page }) => {
  await shell(page, { failShare: true })
  await page.goto(`/mira?tab=takimet&note=${noteId}`)
  await expect(page).toHaveURL(new RegExp(`meeting=${meetingId}&source=desktop&view=full#note-${noteId}`))
  await expect(page.locator(`#note-${noteId}`)).toContainText(note.content)
  await page.getByRole("button", { name: "Shfaq në PX Notes" }).click()
  await expect(page.getByText("Ruajtja dështoi.")).toBeVisible()
  await expect(page.getByRole("button", { name: "Shfaq në PX Notes" })).toBeEnabled()
})

test("historical notes with no linked meeting remain available on mobile", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 })
  await shell(page)
  await page.goto("/mira")
  await page.getByRole("button", { name: "Close sidebar" }).click()
  await page.getByRole("link", { name: "Shënime pa takim të lidhur" }).click()
  await page.getByRole("button", { name: "Tjetër" }).click()
  await expect(page.getByRole("heading", { name: archive.title })).toBeVisible()
  await expect(page.getByText("E mbyllur")).toBeVisible()
  await expect.poll(() => page.locator("main").evaluate(element => element.scrollWidth <= element.clientWidth)).toBe(true)
})
