import { test, expect, type Page } from "@playwright/test"

const department = { id: "99999999-9999-4999-8999-999999999999", name: "Development", code: "DEV" }
const owners = ["First Owner", "Second Owner"].map((name, i) => ({
  id: `${i + 2}2222222-2222-4222-8222-222222222222`, full_name: name, username: name,
  email: `owner${i}@example.com`, role: "STAFF", is_active: true, department_id: department.id,
}))
const taskIds = ["55555555-5555-4555-8555-555555555555", "66666666-6666-4666-8666-666666666666"]

async function fixture(page: Page, group: "oneH" | "personal" | "blocked" = "oneH", sharedRecord = false, email = owners[0].email, actor?: { role: string; department_id: string }) {
  const user = { ...owners[0], role: "ADMIN", email, ...actor }
  const tasks = owners.map((owner, i) => ({
    id: taskIds[i], task_id: taskIds[i], assigned_to: owner.id, assignees: [owner],
    title: group === "personal" ? "GA: Shared task" : "Shared task", task_title: "Shared task", status: "TODO", priority: "NORMAL",
    department_id: department.id, created_by: user.id, start_date: "2026-11-16", due_date: "2026-12-31",
    created_at: "2026-11-16T08:00:00Z", updated_at: "2026-11-16T08:00:00Z",
    is_1h_report: true, one_h_report_slot: "10:00", finish_period: "AM", is_active: true,
    daily_products: 0, is_bllok: false, is_personal: false, is_r1: false,
    ga_note_origin_id: null, one_h_marker: null as string | null,
    one_h_marker_by_ga: false, one_h_marker_comment: "Keep this comment",
  }))
  const writes: { id: string; body: Record<string, unknown> }[] = []
  await page.addInitScript(user => {
    localStorage.setItem("primex_access_token", "test-only-marker-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, user)
  await page.route("**/api/**", async route => {
    const url = new URL(route.request().url()), path = url.pathname
    if (path === "/api/tasks/group/one-h-markers") {
      const { task_ids, one_h_marker } = route.request().postDataJSON()
      const updated = tasks.filter(task => task_ids.includes(task.id))
      for (const task of updated) {
        task.one_h_marker = one_h_marker
        writes.push({ id: task.id, body: { one_h_marker, one_h_marker_comment: task.one_h_marker_comment } })
      }
      return route.fulfill({ json: updated })
    }
    const task = tasks.find(task => path === `/api/tasks/${task.id}` || path === `/api/tasks/${task.id}/one-h-marker`)
    if (task) {
      if (route.request().method() === "PATCH") {
        const body = route.request().postDataJSON()
        writes.push({ id: task.id, body }); Object.assign(task, body)
      }
      return route.fulfill({ json: task })
    }
    if (path === "/api/auth/me") return route.fulfill({ json: user })
    if (path === "/api/users" || path === "/api/users/lookup") return route.fulfill({ json: owners })
    if (path === "/api/departments") return route.fulfill({ json: [department] })
    if (path === "/api/tasks") return route.fulfill({ json: tasks })
    if (/^\/api\/(morning-report|after-break-report|meetings-report)$/.test(path)) return route.fulfill({ status: 404, json: { detail: "No draft" } })
    if (/^\/api\/(morning-report|after-break-report|meetings-report)\/settings$/.test(path)) return route.fulfill({ json: {
      is_active: false, send_time: "07:00", timezone: "Europe/Tirane", weekdays: [], recipients: { to: [], cc: [], bcc: [] },
    } })
    if (path === "/api/admin/primeflow-1h-reports/preview") return route.fulfill({ json: {
      document: { subject: "Report", generated_at: "2026-11-16T10:00:00Z", recipients: { to: [] } },
      html: `<html><body><div data-report-task-section="true">${tasks.map(task => `<table data-report-task="true" data-task-id="${task.id}" data-strike-count="0"><tr><td>${task.title}</td></tr></table>`).join("")}</div></body></html>`,
      task_count: 2, note_count: 0, notes_html: "<html><body></body></html>",
    } })
    if (path.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
    if (path === "/api/planners/weekly-table") {
      const monday = url.searchParams.get("week_start") || "2026-11-16"
      const dates = Array.from({ length: 5 }, (_, i) => {
        const day = new Date(`${monday}T12:00:00Z`); day.setUTCDate(day.getUTCDate() + i)
        return day.toISOString().slice(0, 10)
      })
      return route.fulfill({ json: { week_start: dates[0], week_end: dates[4], saved_plan_id: null,
        departments: [{ department_id: department.id, department_name: department.name,
          days: dates.map(date => ({ date, users: owners.map((owner, i) => ({
            user_id: owner.id, user_name: owner.full_name,
            am_projects: [], pm_projects: [], am_system_tasks: [], pm_system_tasks: [],
            am_fast_tasks: [tasks[i]], pm_fast_tasks: [tasks[i]],
          })) })) }] } })
    }
    if (path === "/api/planners/monthly") return route.fulfill({ json: {
      month_start: "2026-11-01", month_end: "2026-11-30", tasks, recurring: [],
      summary: { month_completed: 0, previous_month_completed: 0 },
    } })
    if (path === "/api/common-view") {
      const week = url.searchParams.get("week_start") || "2026-11-16"
      const include = (url.searchParams.get("include") || "tasks,users,departments").split(",")
      const items = Object.fromEntries(["late", "absent", "leave", "externalHoliday", "waitingClient", "blocked", "oneH", "r1", "personal", "external", "internal", "bz", "problems", "feedback", "priority", "diamond"].map(name => [name, []]))
      items[group] = tasks.map((task, i) => ({ id: sharedRecord ? tasks[0].id : task.id, taskId: sharedRecord ? tasks[0].id : task.id, userId: owners[i].id,
        title: task.title, person: owners[i].full_name, assignees: [owners[i].full_name], date: week,
        status: "TODO", finishPeriod: "AM", oneHReportSlot: "10:00", startDate: week,
        oneHMarker: task.one_h_marker, oneHMarkerByGa: false, oneHMarkerComment: task.one_h_marker_comment,
      })) as never[]
      return route.fulfill({ json: { week_start: week, users: owners, departments: [department], items,
        requested: include, included: include, missing: [], guardrails: { truncated: {} } } })
    }
    return route.fulfill({ json: path.includes("count") ? { count: 0 } : [] })
  })
  return { tasks, writes }
}

for (const { slug, name, code } of [
  { slug: "development", name: "Development", code: "DEV" },
  { slug: "graphic-design", name: "Graphic Design", code: "GD" },
  { slug: "project-content-manager", name: "Project Content Manager", code: "PCM" },
  { slug: "finance", name: "Finance", code: "FIN" },
]) {
  if (slug !== "finance") {
    test(`${slug} keeps paired project symbols out of the status column`, async ({ page }) => {
      const { tasks } = await fixture(page)
      const task = Object.assign(tasks[0], {
        title: "Project with paired symbols", project_id: "77777777-7777-4777-8777-777777777777",
        phase: "MEETINGS", status: "IN_PROGRESS", one_h_marker: "SHARE,BZ1N1", one_h_marker_by_ga: true,
      })
      await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
      await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
        tasks_today: [{ task }], tasks_overdue: [], system_today: [], system_overdue: [],
      } }))
      await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
      await page.goto(`/departments/${slug}?view=mine&daily=full`)

      const row = page.getByRole("table").filter({ has: page.getByRole("columnheader", { name: "PROJECT TITLE", exact: true }) })
        .getByRole("row").filter({ hasText: task.title }).filter({ visible: true }).first()
      const trigger = row.getByRole("button", { name: "Task symbols (maximum 2)" })
      await expect(row.getByRole("button", { name: "View task comment" })).toBeVisible()
      await expect(trigger.locator("[data-task-marker-symbol]")).toHaveCount(2)
      for (const width of [1440, 390]) {
        await page.setViewportSize({ width, height: 900 })
        await expect.poll(() => trigger.evaluate((button) => {
          const cell = button.closest("td")!.getBoundingClientRect()
          const elements = [button, ...button.querySelectorAll("[data-task-marker-symbol]"),
            button.parentElement!.querySelector('button[aria-label="View task comment"]')!]
          return elements.every(element => {
            const rect = element.getBoundingClientRect()
            return rect.left >= cell.left && rect.right <= cell.right
          })
        })).toBe(true)
      }
    })

    test(`${slug} filters the task list and Excel by two selected people`, async ({ page }) => {
      const { tasks } = await fixture(page)
      tasks[0].title = "Task for first owner"
      tasks[1].title = "Task for second owner"
      const otherOwner = { ...owners[0], id: "88888888-8888-4888-8888-888888888888", full_name: "Other owner" }
      await page.route(/\/api\/users(?:\/lookup)?(?:\?|$)/, (route) =>
        route.fulfill({ json: [...owners, otherOwner] }))
      await page.route(/\/api\/tasks(?:\?|$)/, (route) => route.fulfill({ json: [...tasks, {
        ...tasks[0], id: "77777777-7777-4777-8777-777777777777", title: "Task for other owner",
        assigned_to: otherOwner.id, assignees: [otherOwner],
      }] }))
      await page.route("**/api/departments", (route) => route.fulfill({ json: [{ ...department, name, code }] }))
      await page.route(/\/api\/reports\/daily\?/, (route) => {
        const subject = new URL(route.request().url()).searchParams.get("user_id")
        return route.fulfill({ json: {
          day: "2026-11-30", system_today: [], system_overdue: [], tasks_overdue: [],
          tasks_today: tasks.filter((task) => task.assigned_to === subject).map((task) => ({ task })),
        } })
      })
      await page.route(/\/api\/exports\/daily-report\.xlsx\?/, (route) => route.fulfill({
        body: "export",
        contentType: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers: { "Content-Disposition": 'attachment; filename="daily-report.xlsx"' },
      }))
      await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
      await page.goto(`/departments/${slug}?view=department`)

      const otherTask = page.getByText("Task for other owner", { exact: true }).first()
      await expect(otherTask).toBeVisible()
      await page.getByRole("button", { name: "Filter by person: All users", exact: true }).click()
      const first = page.getByRole("menuitemcheckbox", { name: owners[0].full_name, exact: true })
      const second = page.getByRole("menuitemcheckbox", { name: owners[1].full_name, exact: true })
      await first.click()
      await expect(first).toHaveAttribute("aria-checked", "true")
      await second.click()
      await expect(second).toHaveAttribute("aria-checked", "true")
      await page.keyboard.press("Escape")
      await expect(page.getByText("Task for first owner", { exact: true }).first()).toBeVisible()
      await expect(page.getByText("Task for second owner", { exact: true }).first()).toBeVisible()
      await expect(otherTask).toHaveCount(0)
      await expect(page.getByText("Users: First Owner, Second Owner", { exact: true })).toBeAttached()

      const exportRequest = page.waitForRequest((request) => request.url().includes("/exports/daily-report.xlsx?"))
      await page.getByRole("button", { name: "Export Excel", exact: true }).first().click()
      expect(new URL((await exportRequest).url()).searchParams.getAll("user_ids")).toEqual(owners.map((owner) => owner.id))
      await page.getByRole("button", { name: "Filter by person: 2 selected", exact: true }).click()
      await page.getByRole("menuitemcheckbox", { name: "All users", exact: true }).click()
      await page.keyboard.press("Escape")
      await expect(otherTask).toBeVisible()
    })
  }

  test(`${slug} keeps Claude confirmations inside Daily Report`, async ({ page }) => {
    const { tasks } = await fixture(page)
    const task = tasks[0]
    const origin = "77777777-7777-4777-8777-777777777777"
    Object.assign(task, { ga_note_origin_id: origin })
    await page.route(`**/api/ga-notes/${origin}`, route => route.fulfill({ json: {
      content: "Shared task\nOH: Aktivitetet\n[[added]]Shtuar nga Claude · 1. LinkedIn[[/added]]\n[[done]]Manual detail[[/done]]\n[[added]]Shtuar nga Claude · 2. Expo[[/added]]\nCheck materials\nLast line",
    } }))
    let confirmed_at: string | null = null
    const item = { id: task.id, task_id: task.id, title: task.title, version: "abc", created_at: task.created_at,
      details: [], steps: ["Check materials"], attributed_steps: ["Check materials", "Review previous draft"], points: ["2. Expo"], source: false }
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
      tasks_today: [{ task }], tasks_overdue: [], system_today: [], system_overdue: [],
    } }))
    await page.route("**/api/ga-notes/claude/unread*", route => route.fulfill({
      json: confirmed_at && !route.request().url().includes("include_confirmed=true") ? [] : [{ ...item, confirmed_at }],
    }))
    await page.route(`**/api/ga-notes/${task.id}/claude-read?version=abc`, route => {
      confirmed_at = new Date().toISOString()
      return route.fulfill({ json: { claude_read_at: confirmed_at, claude_read_by: owners[0].id, confirmations: [] } })
    })
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)
    const row = page.locator("table:visible tr").filter({ hasText: task.title }).first()
    await expect(row.getByRole("checkbox", { name: /E lexova/ })).toBeVisible()
    await expect(row).toContainText("Last line")
    await expect(row.locator(".line-through").filter({ hasText: "Manual detail" })).toBeVisible()
    await expect(row.locator("[data-claude-point]")).toHaveCount(4)
    await expect(row.locator(".claude-pending")).toHaveCount(2)
    await expect(row.locator(".claude-pending").filter({ hasText: "2. Expo" })).toBeVisible()
    await expect(row.locator(".claude-pending").filter({ hasText: "Check materials" })).toBeVisible()
    await expect(row).toContainText("2 të reja")
    await expect(page.getByText(/Nga Claude · Për konfirmim/)).toHaveCount(0)
    await row.getByRole("checkbox", { name: /E lexova/ }).click()
    await expect(row.locator(".claude-pending")).toHaveCount(0)
    await expect(row.locator("[data-claude-point]")).toHaveCount(4)
    await expect(row.getByRole("img", { name: /Lexuar dhe kuptuar/ })).toBeVisible()
    await page.reload()
    await expect(row.getByRole("img", { name: /Lexuar dhe kuptuar/ })).toBeVisible()
    await expect(row.locator("[data-claude-point]")).toHaveCount(4)
  })

  test(`${slug} hides the edit action on system task rows`, async ({ page }) => {
    const { tasks } = await fixture(page)
    tasks[0].title = "EM IT: 08:00 FW: Shared task"
    const systemTask = Object.assign(tasks[1], {
      title: "Recurring task", task_type: "system", system_template_origin_id: tasks[1].id,
      assigned_to: owners[0].id, assignees: [owners[0]], is_1h_report: false,
      start_date: "2026-11-30", due_date: "2026-11-30",
    })
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
      system_today: [{ task: systemTask }], system_overdue: [], tasks_today: [], tasks_overdue: [],
    } }))
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)

    const table = page.locator("table.daily-report-table:visible").first()
    const editName = slug === "finance" ? "Edit" : "Edit task"
    const systemRow = table.getByRole("row").filter({ hasText: "Recurring task" })
    const regularRow = table.getByRole("row").filter({ hasText: "Shared task" })
    await expect(systemRow).toBeVisible()
    await expect(systemRow.getByRole("cell", { name: "SYS", exact: true }).first()).toBeVisible()
    await expect(systemRow.getByRole("button", { name: editName, exact: true })).toHaveCount(0)
    await expect(regularRow.getByRole("button", { name: editName, exact: true })).toBeVisible()
    await expect(regularRow.getByRole("img", { name: "Email", exact: true })).toHaveCSS("width", "44px")
    await expect(systemRow.getByRole("img", { name: "Email", exact: true })).toHaveCount(0)
  })

  test(`${slug} keeps paired symbols inside the Daily Report cell`, async ({ page }) => {
    const { tasks } = await fixture(page)
    const task = Object.assign(tasks[0], {
      title: "Paired symbol task", start_date: "2026-11-30", due_date: "2026-11-30",
      one_h_marker: "SHARE,BZ1N1", one_h_marker_by_ga: true,
    })
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
      tasks_today: [{ task }], tasks_overdue: [], system_today: [], system_overdue: [],
    } }))
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)
    const row = page.locator("table.daily-report-table:visible").first().getByRole("row").filter({ hasText: task.title }).first()
    const trigger = row.getByRole("button", { name: "Task symbols (maximum 2)" })
    const comment = row.getByRole("button", { name: "View task comment" })
    await expect(comment).toBeVisible()
    await expect(trigger.locator("[data-task-marker-symbol]")).toHaveCount(2)
    for (const width of [1440, 390]) {
      await page.setViewportSize({ width, height: 900 })
      const fits = await trigger.evaluate((button) => {
        const bounds = button.closest("td")!.getBoundingClientRect()
        return [button, ...button.querySelectorAll("[data-task-marker-symbol]"), button.parentElement!.querySelector('button[aria-label="View task comment"]')!]
          .every((element) => {
            const rect = element.getBoundingClientRect()
            return rect.left >= bounds.left && rect.right <= bounds.right
          })
      })
      expect(fits).toBe(true)
    }
    await comment.click()
    await expect(page.getByRole("dialog", { name: "Task comment" }).getByRole("textbox")).toHaveValue("Keep this comment")
  })

  test(`${slug} My View pastes files into the task editor`, async ({ page }) => {
    const { tasks } = await fixture(page)
    const task = Object.assign(tasks[0], {
      title: "Clipboard task", start_date: "2026-11-30", due_date: "2026-11-30",
    })
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
      tasks_today: [{ task }], tasks_overdue: [], system_today: [], system_overdue: [],
    } }))
    await page.route(`**/api/tasks/${task.id}/attachments`, (route) => {
      if (route.request().method() === "GET") return route.fulfill({ json: [] })
      expect(route.request().postData()).toContain('filename="copied.pdf"')
      return route.fulfill({ status: 201, json: [{ id: task.id, filename: "copied.pdf", size_bytes: 3 }] })
    })
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)
    const row = page.locator("table.daily-report-table:visible").first().getByRole("row").filter({ hasText: "Clipboard task" }).first()
    await row.getByRole("button", { name: slug === "finance" ? "Edit" : "Edit task", exact: true }).click()
    const editor = page.getByRole("dialog", { name: "Edit task", exact: true })
    await expect(editor.getByLabel("Attachments")).toBeVisible()
    await expect.poll(() => editor.evaluate((element) => {
      const clipboardData = new DataTransfer()
      clipboardData.items.add(new File(["PDF"], "copied.pdf", { type: "application/pdf" }))
      return !element.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }))
    })).toBe(true)
    await editor.getByRole("button", { name: "Upload files" }).click()
    await expect(editor.getByRole("button", { name: "copied.pdf" })).toBeVisible()
  })

  test(`${slug} saves a colleague's task from the Daily Report and department task list`, async ({ page }) => {
    const { tasks, writes } = await fixture(page, "oneH", false, owners[0].email, {
      role: "STAFF", department_id: "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee",
    })
    const colleagueTask = Object.assign(tasks[1], {
      title: "Colleague's task", start_date: "2026-11-30", due_date: "2026-11-30",
    })
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, route => {
      const subject = new URL(route.request().url()).searchParams.get("user_id")
      return route.fulfill({ json: {
        day: "2026-11-30", system_today: [], system_overdue: [], tasks_overdue: [],
        tasks_today: subject === owners[1].id ? [{ task: colleagueTask }] : [],
      } })
    })
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=department`)
    const selectorLabel = slug === "finance" ? "All people" : "All users"
    if (slug === "finance") {
      await page.getByRole("combobox").filter({ hasText: selectorLabel }).first().click()
      await page.getByRole("option", { name: owners[1].full_name, exact: true }).click()
    } else {
      await page.getByRole("button", { name: "Filter by person: All users", exact: true }).click()
      await page.getByRole("menuitemcheckbox", { name: owners[1].full_name, exact: true }).click()
      await page.keyboard.press("Escape")
    }

    const table = page.locator("table.daily-report-table:visible").first()
    const editName = slug === "finance" ? "Edit" : "Edit task"
    const taskRow = table.getByRole("row").filter({ hasText: "Colleague's task" })
    await taskRow.getByRole("button", { name: editName, exact: true }).click()
    const dialog = page.getByRole("dialog", { name: "Edit task", exact: true })
    await dialog.locator("#task-edit-title").fill("Updated colleague task")
    await dialog.getByRole("button", { name: "Save changes", exact: true }).click()

    await expect(dialog).toBeHidden()
    const savedTitle = slug === "finance" ? "[[added]]Updated colleague[[/added]] task" : "Updated colleague task"
    expect(writes).toEqual([expect.objectContaining({
      id: colleagueTask.id, body: expect.objectContaining({ title: savedTitle }),
    })])
    await expect(table.getByRole("row").filter({ hasText: "Updated colleague task" })).toBeVisible()

    const isFinance = slug === "finance"
    if (isFinance) {
      await page.getByRole("combobox").filter({ hasText: owners[1].full_name }).first().click()
      await page.getByRole("option", { name: selectorLabel, exact: true }).click()
    }
    const listEdit = isFinance
      ? table.getByRole("row").filter({ hasText: "Updated colleague task" }).getByRole("button", { name: "Edit", exact: true })
      : page.getByRole("button", { name: `Edit ${savedTitle}`, exact: true })
    await listEdit.click()
    const listDialog = page.getByRole("dialog", { name: /^Edit task$/i })
    await listDialog.locator(isFinance ? "#task-edit-title" : 'textarea[aria-label="Title"]').fill("Updated colleague task from list")
    await listDialog.getByRole("button", { name: isFinance ? "Save changes" : "Update", exact: true }).click()

    await expect(listDialog).toBeHidden()
    expect(writes).toHaveLength(2)
    expect(writes[1].id).toBe(colleagueTask.id)
    expect(String(writes[1].body.title).replace(/\[\[\/?added\]\]/g, "")).toBe("Updated colleague task from list")
    if (isFinance) {
      await expect(table.getByRole("row").filter({ hasText: "Updated colleague task from list" })).toBeVisible()
    } else {
      await expect(page.getByRole("button", { name: /^Edit Updated colleague task.*from list/ })).toBeVisible()
    }
  })
}

test("Finance shows the selected person's system occurrence and refreshes its Done status", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  const [financeTask, otherCopy] = tasks
  const title = "Weekly bank transfer"
  const occurrence = {
    title, system_template_origin_id: "weekly-bank-template", origin_run_at: "2026-11-30T08:00:00Z",
    start_date: "2026-11-30", due_date: "2026-11-30", alignment_user_ids: [owners[0].id],
    shared_assignee_ids: owners.map(({ id }) => id),
  }
  Object.assign(financeTask, occurrence)
  Object.assign(otherCopy, occurrence, { department_id: "product-content" })
  await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name: "Finance", code: "FIN" }] }))
  await page.route(/\/api\/reports\/daily\?/, route => {
    const subject = new URL(route.request().url()).searchParams.get("user_id")
    return route.fulfill({ json: {
      day: "2026-11-30", tasks_today: [], tasks_overdue: [], system_overdue: [],
      system_today: subject === owners[0].id ? [{ task: financeTask }] : [],
    } })
  })
  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.goto("/departments/finance?view=department")
  const rows = page.locator("table.daily-report-table:visible").getByRole("row").filter({ hasText: title })
  await expect(rows).toHaveCount(2)
  await page.getByRole("combobox").filter({ hasText: "All people" }).first().click()
  await page.getByRole("option", { name: owners[0].full_name, exact: true }).click()
  await expect(rows).toHaveCount(1)
  await expect(rows.getByRole("combobox", { name: `Statusi i detyrës: ${title}` })).toBeVisible()
  await rows.getByRole("button", { name: "Done", exact: true }).click()
  await expect(rows).toHaveCount(0)
  expect(writes).toEqual([{ id: financeTask.id, body: { status: "DONE" } }])
  await page.getByRole("button", { name: "Show done", exact: true }).click()
  await expect(rows).toHaveCount(1)
  await expect(rows.getByRole("combobox", { name: `Statusi i detyrës: ${title}` })).toHaveValue("DONE")
  await expect(rows.getByRole("button", { name: "Done", exact: true })).toHaveCount(0)
  const [excelRequest] = await Promise.all([
    page.waitForRequest("**/api/exports/all-tasks-report.xlsx"),
    page.getByRole("button", { name: "Export Excel", exact: true }).click(),
  ])
  expect(excelRequest.postDataJSON().rows).toEqual([expect.objectContaining({ title, status: "DONE" })])
})

for (const { slug, name, code, type } of [
  { slug: "development", name: "Development", code: "DEV", type: "1H" },
  { slug: "graphic-design", name: "Graphic Design", code: "GD", type: "R1" },
  { slug: "project-content-manager", name: "Project Content Manager", code: "PCM", type: "1H" },
]) {
  test(`${slug} saves a note task's report slot from Edit Task`, async ({ page }) => {
    const { tasks, writes } = await fixture(page)
    const task = tasks[0]
    Object.assign(task, {
      ga_note_origin_id: "77777777-7777-4777-8777-777777777777",
      is_1h_report: type === "1H",
      is_r1: type === "R1",
    })
    await page.route("**/api/departments", (route) => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route(/\/api\/reports\/daily\?/, (route) => route.fulfill({ json: {
      day: "2026-11-30", system_today: [], system_overdue: [], tasks_today: [], tasks_overdue: [],
    } }))
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)

    const edit = page.getByRole("button", { name: /Edit .*Shared task/ }).first()
    const dialog = page.getByRole("dialog", { name: "Edit Task" })
    const slot = dialog.getByRole("combobox", { name: `${type} report time` })
    const update = dialog.getByRole("button", { name: "Update", exact: true })

    await edit.click()
    await expect(slot).toHaveText("10:00")
    await slot.focus()
    await slot.press("Enter")
    await page.getByRole("option", { name: "11:50" }).click()
    await dialog.getByRole("button", { name: "Cancel", exact: true }).click()
    expect(writes).toEqual([])

    await edit.click()
    await expect(slot).toHaveText("10:00")
    await slot.click()
    await page.getByRole("option", { name: "11:50" }).click()
    await update.click()
    await expect(dialog).toBeHidden()
    expect(writes[0]).toMatchObject({ id: task.id, body: { one_h_report_slot: "11:50" } })
    expect(writes[0].body).not.toHaveProperty("title")
    expect(tasks[1].one_h_report_slot).toBe("10:00")

    await edit.click()
    await expect(slot).toHaveText("11:50")
    await update.click()
    await expect(dialog).toBeHidden()
    expect(writes[1].body).not.toHaveProperty("one_h_report_slot")
    if (type === "R1") expect(writes[1].body).not.toHaveProperty("is_1h_report")

    await edit.click()
    await slot.click()
    await page.getByRole("option", { name: "No slot" }).click()
    await update.click()
    await expect(dialog).toBeHidden()
    expect(writes[2]).toMatchObject({ id: task.id, body: { one_h_report_slot: null } })
  })
}

test("My View shows a saved PX Notes point even when the report task stays unchanged", async ({ page }) => {
  const { tasks } = await fixture(page)
  const note = {
    id: "77777777-7777-4777-8777-777777777777",
    content: "SMM DSHB\n1. Existing point",
    author_id: owners[0].id,
    updated_at: "2026-11-16T08:00:00Z",
    is_converted_to_task: true,
  }
  Object.assign(tasks[0], { title: "SMM DSHB", ga_note_origin_id: note.id })
  await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
    tasks_today: [{ task: tasks[0] }], tasks_overdue: [], system_today: [], system_overdue: [],
  } }))
  await page.route("**/api/tasks/by-ga-notes/summary", route => route.fulfill({ json: [tasks[0]] }))
  await page.route(`**/api/ga-notes/${note.id}`, route => route.fulfill({ json: note }))
  await page.route(`**/api/ga-notes/${note.id}/task-bundle`, route => {
    note.content = route.request().postDataJSON().content
    return route.fulfill({ json: { note } })
  })
  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.goto("/departments/development?view=mine&daily=full")
  const row = page.locator("table.daily-report-table:visible").first().getByRole("row").filter({ hasText: "SMM DSHB" }).first()
  await expect(row).toContainText("Existing point")
  await row.getByRole("button", { name: "Edit task", exact: true }).click()
  const editor = page.getByRole("dialog").filter({ has: page.getByRole("heading", { name: "Edit Note", exact: true }) })
  const content = editor.locator("textarea").first()
  await content.fill(await content.inputValue() + "\n2. New point")
  await editor.getByRole("button", { name: "Save changes", exact: true }).filter({ visible: true }).click()
  await expect(editor).toBeHidden()
  expect(note.content).toContain("New point")
  await expect(row).toContainText("New point")
})

test("My View edits a PX JAV task through the source note for all assignees", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  const note = {
    id: "77777777-7777-4777-8777-777777777777",
    content: "Shared PX JAV task\n1. Complete the draft",
    author_id: owners[0].id,
    updated_at: "2026-11-16T08:00:00Z",
    is_converted_to_task: true,
  }
  for (const task of tasks) Object.assign(task, { title: note.content, plan_note_origin_id: note.id })
  await page.route(/\/api\/reports\/daily\?/, (route) => route.fulfill({ json: {
    tasks_today: [{ task: tasks[0] }], tasks_overdue: [], system_today: [], system_overdue: [],
  } }))
  const noteWrites: Record<string, unknown>[] = []
  const noteUploads: Array<string | null> = []
  await page.route("**/api/tasks/by-ga-notes/summary", (route) => route.fulfill({ json: tasks }))
  await page.route(`**/api/plan-notes/${note.id}`, (route) => route.fulfill({ json: note }))
  await page.route(`**/api/plan-notes/${note.id}/attachments`, (route) => {
    noteUploads.push(route.request().postData())
    return route.fulfill({ status: 201, json: [] })
  })
  await page.route(`**/api/plan-notes/${note.id}/task-bundle`, (route) => {
    const draft = route.request().postDataJSON()
    noteWrites.push(draft)
    note.content = draft.content
    for (const task of tasks) task.title = draft.content
    return route.fulfill({ json: { note } })
  })

  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.goto("/departments/development?view=mine&daily=full")
  const taskRow = page.locator("table.daily-report-table:visible").first().getByRole("row").filter({ hasText: "Shared PX JAV task" }).first()
  await taskRow.getByRole("button", { name: "Edit task", exact: true }).click()
  const editor = page.getByRole("dialog").filter({ has: page.getByRole("heading", { name: "Edit Note", exact: true }) })
  const content = editor.locator("textarea").first()
  await expect(content).toHaveValue("Shared PX JAV task\nCOM: Keep this comment\n1. Complete the draft")
  expect(await content.evaluate((element) => {
    const clipboardData = new DataTransfer()
    clipboardData.items.add(new File(["PDF"], "plan.pdf", { type: "application/pdf" }))
    return !element.dispatchEvent(new ClipboardEvent("paste", { bubbles: true, cancelable: true, clipboardData }))
  })).toBe(true)
  await expect(editor.getByText("plan.pdf", { exact: true })).toBeVisible()
  await content.fill("Shared PX JAV task\n1. Complete the revised draft")
  await content.press("End")
  await editor.getByRole("button", { name: "Mark / undo selected done" }).click()
  await editor.getByRole("button", { name: "Save changes", exact: true }).filter({ visible: true }).click()
  await expect.poll(() => noteWrites.length).toBe(1)
  await expect.poll(() => noteUploads[0]).toContain('filename="plan.pdf"')
  expect(noteWrites[0]).toMatchObject({ expected_updated_at: note.updated_at })
  expect(note.content).toContain("[[done]]")
  expect(note.content).toContain("revised")
  expect(note.content).not.toContain("COM:")
  expect(writes).toEqual([])
  await expect(editor).toBeHidden()
  await expect(taskRow).toContainText("Complete the revised draft")
  await taskRow.getByRole("button", { name: "Edit task", exact: true }).click()
  await expect(editor.locator("textarea").first()).toHaveValue(/Complete the revised draft/)
  const revisedItem = editor.getByRole("listitem").filter({ hasText: "Complete the revised draft" })
  await expect(revisedItem.locator(".line-through").first()).toBeVisible()
})

test("a regular task keeps strike through a text edit and can undo it", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.goto("/departments/development?view=mine&daily=full")
  const edit = page.getByRole("button", { name: /Edit .*Shared task/ }).first()
  await edit.click()
  const dialog = page.getByRole("dialog", { name: "Edit Task" })
  const title = dialog.getByRole("textbox", { name: "Title" })
  await title.fill("Shared task revised")
  await dialog.getByRole("button", { name: "Strike / undo" }).click()
  await dialog.getByRole("button", { name: "Update", exact: true }).click()
  await expect.poll(() => writes.length).toBe(1)
  expect(tasks[0].title).toContain("[[done]]")
  await expect(dialog).toBeHidden()

  await edit.click()
  await expect(title).toHaveValue("Shared task revised")
  await dialog.getByRole("button", { name: "Strike / undo" }).click()
  await dialog.getByRole("button", { name: "Update", exact: true }).click()
  await expect.poll(() => writes.length).toBe(2)
  expect(tasks[0].title).not.toContain("[[done]]")
  expect(tasks[0].status).toBe("TODO")
})

test("Development saves M1 and M2 reorganization answers separately and shows them in both views", async ({ page }) => {
  await fixture(page)
  const date = "2026-11-27"
  const storedBodies = new Map<string, string>()
  let releaseReport = () => {}
  const reportReady = new Promise<void>((resolve) => { releaseReport = resolve })
  await page.route(/\/api\/departments\/development\/m[12]$/, (route) => route.fulfill({
    json: { date, item_sections: {}, sections: [] },
  }))
  await page.route(/\/api\/departments\/development\/m[12]\/reorganization$/, async (route) => {
    const slot = new URL(route.request().url()).pathname.split("/").at(-2)!
    if (route.request().method() === "PUT") {
      const payload = route.request().postDataJSON()
      expect(payload.report_date).toBe(date)
      storedBodies.set(slot, payload.body)
      return route.fulfill({ json: { body: payload.body } })
    }
    if (slot === "m1") await reportReady
    return route.fulfill({ json: { date, body: storedBodies.get(slot) ?? "", can_edit: true } })
  })

  async function openM1(path: string) {
    await page.goto(path)
    await page.getByRole("button", { name: "Meetings", exact: true }).click()
    await page.getByRole("button", { name: "M1", exact: true }).click()
    return page.getByRole("region", { name: "A KA RIORGANIZIM?" })
  }

  let form = await openM1("/departments/development?view=mine&daily=full")
  try {
    await expect(form.getByRole("heading", { name: "A KA RIORGANIZIM?" })).toBeVisible({ timeout: 5000 })
    await expect(form.getByLabel("KOMENT")).not.toBeEditable()
    await expect(form.getByLabel("SI BËHET RIORGANIZIMI?")).toBeVisible()
    await expect(form.getByLabel("SHKAKTARI I MUNGESËS OSE VONESËS")).toBeVisible()
  } finally {
    releaseReport()
  }
  await form.getByRole("checkbox", { name: "BZ M1" }).check()
  await form.getByLabel("KOMENT").fill("Ndryshojmë planin")
  await form.getByLabel("SI BËHET RIORGANIZIMI?").fill("Rishpërndajmë punën")
  await form.getByLabel("SHKAKTARI I MUNGESËS OSE VONESËS").fill("U diskutua në takim")
  await form.getByRole("button", { name: "Ruaj", exact: true }).click()
  await expect(page.getByText("Përgjigjja e riorganizimit u ruajt.", { exact: true })).toBeVisible()

  form = await openM1("/departments/development?view=department")
  await expect(form.getByRole("checkbox", { name: "BZ M1" })).toBeChecked()
  await expect(form.getByLabel("KOMENT")).toHaveValue("Ndryshojmë planin")
  await expect(form.getByLabel("SI BËHET RIORGANIZIMI?")).toHaveValue("Rishpërndajmë punën")
  await expect(form.getByLabel("SHKAKTARI I MUNGESËS OSE VONESËS")).toHaveValue("U diskutua në takim")
  await page.getByRole("button", { name: "M2", exact: true }).click()
  await expect(form.getByLabel("KOMENT")).toHaveValue("")
  await form.getByLabel("KOMENT").fill("Vetëm M2")
  await form.getByRole("button", { name: "Ruaj", exact: true }).click()
  await expect.poll(() => storedBodies.get("m2")).toContain("KOMENT: Vetëm M2")
  await page.getByRole("button", { name: "M1", exact: true }).click()
  await expect(form.getByLabel("KOMENT")).toHaveValue("Ndryshojmë planin")
  await page.getByRole("button", { name: "M2", exact: true }).click()
  await expect(form.getByLabel("KOMENT")).toHaveValue("Vetëm M2")
  await page.getByRole("button", { name: "M3", exact: true }).click()
  await expect(form).toHaveCount(0)
})

for (const { slug, name, code } of [
  { slug: "development", name: "Development", code: "DEV" },
  { slug: "graphic-design", name: "Graphic Design", code: "GD" },
  { slug: "project-content-manager", name: "Project Content Manager", code: "PCM" },
]) {
  test(`${slug} returns from Meetings to All using My View Dep`, async ({ page }) => {
    await fixture(page)
    await page.route("**/api/departments", route => route.fulfill({ json: [{ ...department, name, code }] }))
    await page.route("**/api/reports/daily?*", route => route.fulfill({ status: 404, json: {} }))
    await page.goto(`/departments/${slug}?view=mine&daily=full`)

    const shortcut = page.getByRole("link", { name: "My View Dep", exact: true })
    const meetings = page.getByRole("button", { name: /^meetings(?:\s+\d+)?$/i })
    const all = page.getByRole("button", { name: /^all\s+\(?\d+\)?$/i })
    await expect(shortcut).toHaveAttribute("href", `/departments/${slug}?view=mine&daily=full`)
    await meetings.click()
    await expect(page).toHaveURL(/tab=meetings/)
    await shortcut.click()
    await expect(all).toHaveAttribute("aria-pressed", "true")

    await meetings.click()
    await page.getByRole("button", { name: "Department", exact: true }).click()
    await expect(page).toHaveURL(/view=department/)
    await shortcut.click()
    await expect(page).toHaveURL(`/departments/${slug}?view=mine&daily=full`)
    await expect(all).toHaveAttribute("aria-pressed", "true")
  })
}

test("Development opens the complete email only when its note is expanded", async ({ page }) => {
  await fixture(page)
  const items = ["M1", "M2", "M3"].map(day => ({
    id: `notes-${day}`, day, item_type: "CHECKBOX", position: 0, is_checked: true, title: "PX NOTES",
  }))
  const heading = "EM IT: 08:00 PROJECT"
  const manualHeading = "EM HF: 08:00 MANUAL"
  const originalUrl = "https://outlook.office.com/mail/inbox/id/example"
  let requests = 0
  await page.route("**/api/reports/daily?*", route => route.fulfill({ status: 404, json: {} }))
  await page.route(/\/api\/checklists\?group_key=development_internal_meetings/, route => route.fulfill({
    json: [{ id: "development-checklist", items }],
  }))
  await page.route(/\/api\/checklist-items\?checklist_id=development-checklist/, route => route.fulfill({ json: items }))
  await page.route(/\/api\/departments\/development\/m[123]$/, route => {
    const slot = new URL(route.request().url()).pathname.split("/").at(-1)!.toUpperCase()
    return route.fulfill({ json: {
      date: "2026-12-17", item_sections: { [`notes-${slot}`]: "notes" }, sections: [{
        key: "notes", title: "PX Notes", message: null, rows: [
          { id: "imported", title: `${heading} · Project subject`, email_heading: heading, detail: "" },
          { id: "manual", title: manualHeading, email_heading: manualHeading, detail: "" },
        ],
      }],
    } })
  })
  await page.route("**/api/ga-notes/imported/email", route => {
    requests++
    return route.fulfill({ json: { subject: "Project subject", sender: "Project owner", body: "Full original email", original_email_url: originalUrl } })
  })
  await page.route("**/api/ga-notes/manual/email", route => route.fulfill({ status: 404, json: {} }))
  await page.route("**/api/ga-notes/manual", route => route.fulfill({ json: { content: `${manualHeading}\nSaved manual note` } }))

  for (const [index, slot] of ["M1", "M2", "M3"].entries()) {
    const view = slot === "M2" ? "department" : "mine&daily=full"
    await page.goto(`/departments/development?tab=meetings&view=${view}`)
    await page.getByRole("button", { name: slot, exact: true }).click()
    await page.locator("summary").filter({ hasText: "PX NOTES" }).click()
    await page.locator("summary").filter({ hasText: "Email-et (2)" }).click()

    const imported = page.locator("summary").filter({ hasText: heading })
    await expect(imported).toBeVisible()
    expect(requests).toBe(index)
    await imported.click()
    await expect(page.getByText("Full original email")).toBeVisible()
    await expect(page.getByRole("link", { name: "Hap emailin origjinal" })).toHaveAttribute("href", originalUrl)
    await imported.press("Enter")
    await expect(page.getByText("Full original email")).toBeHidden()

    await page.locator("summary").filter({ hasText: manualHeading }).click()
    await expect(page.getByText("Saved manual note")).toBeVisible()
  }
  expect(requests).toBe(3)
})

async function chooseSymbols(page: Page, id: string, waitForSave = true) {
  const editor = page.locator(`[data-task-marker-id="${id}"]:visible`).first()
  await editor.getByRole("button", { name: "Task symbols (maximum 2)", exact: true }).click()
  const picker = page.getByRole("dialog", { name: "Simbolet", exact: true })
  await picker.getByRole("checkbox", { name: "!!!", exact: true }).check()
  await picker.getByRole("checkbox", { name: "M3", exact: true }).check()
  await picker.getByRole("button", { name: "Ruaj", exact: true }).click()
  const comment = page.getByRole("dialog", { name: "Task comment", exact: true })
  await comment.getByRole("button", { name: "Save", exact: true }).click()
  if (waitForSave) await expect(editor.locator('[data-task-marker-symbol]')).toHaveText(['!!!', 'M3'])
}

test("M3 opens the Tomorrow table by default and filters task cards by multiple symbols", async ({ page }) => {
  await fixture(page)
  await page.route(/\/api\/meetings-report\?report_date=/, (route) => route.fulfill({ json: {
    id: "m3-test", report_date: "2026-11-19", tomorrow_date: "2026-11-20", subject: "M3", status: "DRAFT",
    recipients: { to: [], cc: [], bcc: [] },
    sections: [
      { title: "SHIKO DET ME SIMBOLE NE 1H SHTYPI NESER", body: "" },
      { title: "(GA) ZHV: TIKETAT E STD?", body: "Old ticket totals" },
      {
        title: "N- (GA) DET TE REJA LAST WEEK/THIS WEEK/08:00/ME DEADLINE?",
        body: [
          "DET 08:00:", "+---+", "| NR | KUSH | TITULLI |", "+---+",
          "| 1 | GA | Pending morning task [[st:TODO]] |", "+---+",
          "| 2 | GA | Active morning task [[st:IN_PROGRESS]] |", "+---+",
        ].join("\n"),
      },
    ],
    generated_snapshot: { tomorrow_symbols_html: `
      <table><tbody>
        <tr data-task-card-row="content"><th rowspan="2">1H 10:00</th>
          <td data-task-id="f" data-task-marker="F,QUESTION"><span data-task-title-text="true">Physical task</span></td>
          <td data-task-id="ka" data-task-marker="KA"><span data-task-title-text="true">KA task</span></td>
        </tr>
        <tr data-task-card-row="dates"><td>Physical date</td><td>KA date</td></tr>
        <tr data-task-card-row="content"><th rowspan="2">1H 11:00</th>
          <td data-task-id="gent" data-task-marker="GENT"><span data-task-title-text="true">Genti task</span></td>
        </tr>
        <tr data-task-card-row="dates"><td>Genti date</td></tr>
      </tbody></table>` },
  } }))

  await page.goto("/meetings-report")
  await expect(page.getByText("Physical task", { exact: true })).toBeVisible()
  await expect(page.getByText("TIKETAT E STD?", { exact: false })).toHaveCount(0)
  await expect(page.getByText("Old ticket totals", { exact: true })).toHaveCount(0)
  await expect(page.getByRole("row").filter({ hasText: "Pending morning task" })).toHaveClass(/\bbg-pink-200\b/)
  await expect(page.getByRole("row").filter({ hasText: "Active morning task" })).toHaveClass(/\bbg-yellow-100\b/)
  const management = page.locator("summary").filter({ hasText: "Menaxhimi i raportit dhe email-it" })
  const preview = page.getByRole("button", { name: "Email preview", exact: true })
  await expect(management.getByText("+", { exact: true })).toBeVisible()
  await expect(preview).toBeHidden()
  await management.press("Enter")
  await expect(management.getByText("−", { exact: true })).toBeVisible()
  await expect(preview).toBeVisible()
  await expect(page.getByText("Last update", { exact: true })).toBeVisible()
  await management.click()
  await expect(preview).toBeHidden()
  await expect(page.getByText("Physical task", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Fshihe tabelën" }).click()
  await expect(page.getByText("Physical task", { exact: true })).toBeHidden()
  await page.getByRole("button", { name: "Shfaq tabelën" }).click()
  await page.getByText("Simbolet Të gjitha", { exact: true }).click()
  await page.getByRole("checkbox", { name: "?", exact: true }).check()
  await expect(page.getByText("Physical task", { exact: true })).toBeVisible()
  await expect(page.getByText("KA date", { exact: true })).toBeHidden()
  await expect(page.getByText("1H 11:00", { exact: true })).toBeHidden()
  await page.getByRole("checkbox", { name: "KA", exact: true }).check()
  await expect(page.getByText("KA task", { exact: true })).toBeVisible()
  await page.getByRole("checkbox", { name: "X", exact: true }).check()
  await page.getByRole("checkbox", { name: "KA", exact: true }).uncheck()
  await page.getByRole("checkbox", { name: "?", exact: true }).uncheck()
  await expect(page.getByText("Asnjë detyrë me simbolet e zgjedhura.")).toBeVisible()
  await page.getByRole("button", { name: "Të gjitha simbolet" }).click()
  await expect(page.getByText("Genti task", { exact: true })).toBeVisible()
})

test("Weekly Planner shows company holidays in Graphic Design from All Departments", async ({ page }) => {
  await fixture(page, "oneH", false, owners[0].email, { role: "MANAGER", department_id: department.id })
  const day = "2027-01-04"
  const graphicDesign = { id: "99999999-9999-4999-8999-999999999998", name: "Graphic Design", code: "GDS" }
  await page.route("**/api/departments", route => route.fulfill({ json: [department, graphicDesign] }))
  await page.route("**/api/planners/weekly-table?*", route => route.fulfill({ json: {
    week_start: day, week_end: "2027-01-08", departments: [{
      department_id: graphicDesign.id, department_name: graphicDesign.name,
      days: [{ date: day, users: [{
        user_id: owners[1].id, user_name: owners[1].full_name,
        am_projects: [], pm_projects: [], am_system_tasks: [], pm_system_tasks: [], am_fast_tasks: [], pm_fast_tasks: [],
      }] }],
    }],
  } }))
  await page.route("**/api/common-entries/blocks?**", route => {
    const params = new URL(route.request().url()).searchParams
    return route.fulfill({ json: params.get("include_company_holidays") === "true" ? [{
      user_id: owners[1].id, start_date: day, end_date: day, full_day: true, note: "Festë PX · PX NEW YEAR HOLIDAY",
    }] : [] })
  })
  await page.goto("/weekly-planner?week=next")
  await expect(page.getByText("Graphic Design", { exact: true })).toBeVisible()
  await expect(page.getByText("Festë PX · PX NEW YEAR HOLIDAY", { exact: true })).toHaveCount(4)
})

test("Weekly Planner shades only the paused cards and keeps long reasons inside the badge tooltip", async ({ page }) => {
  const { tasks } = await fixture(page)
  const pauseLabel = `[Pauzë] Arsyeja: ${"Pritet përfundimi i platformës dhe konfirmimi nga ekipi. ".repeat(8).trim()}`
  const pausedTask = { ...tasks[0], status: "IN_PROGRESS", is_paused: true, pause_label: pauseLabel, is_deadline_important: true }
  const activeTask = { ...tasks[1], title: "Active task", task_title: "Active task", status: "IN_PROGRESS" }
  await page.route("**/api/planners/weekly-table?*", async route => {
    const date = new URL(route.request().url()).searchParams.get("week_start") || "2026-11-16"
    const slots = {
      am_projects: [{ project_id: "project", project_title: "Project", task_count: 1, tasks: [pausedTask] }],
      am_system_tasks: [{ ...pausedTask, task_id: "system-task", title: "Paused system task" }],
      am_fast_tasks: [{ ...pausedTask, task_id: "fast-task", title: "Paused fast task" }],
      pm_projects: [], pm_system_tasks: [], pm_fast_tasks: [],
    }
    await route.fulfill({ json: { week_start: date, week_end: date, departments: [{
      department_id: department.id, department_name: department.name, days: [{ date, users: [
        { user_id: owners[0].id, user_name: owners[0].full_name, ...slots },
        { user_id: owners[1].id, user_name: owners[1].full_name, ...slots, am_projects: [], am_system_tasks: [], am_fast_tasks: [activeTask] },
      ] }],
    }] } })
  })
  await page.goto("/weekly-planner?week=next")

  const paused = page.getByText("Pauzë", { exact: true })
  await expect(paused).toHaveCount(3)
  for (const badge of await paused.all()) {
    const tooltip = badge.locator("..")
    const card = badge.locator("xpath=ancestor::div[.//button[contains(@class, 'weekly-task-title')]][1]")
    await expect(tooltip).toHaveAttribute("title", pauseLabel)
    await expect(card).toHaveCSS("background-color", "rgb(203, 210, 218)")
    await expect(card.locator("xpath=ancestor::td[1]")).not.toHaveCSS("background-color", "rgb(203, 210, 218)")
    const cardBox = (await card.boundingBox())!
    const badgeBox = (await badge.boundingBox())!
    expect(badgeBox.x + badgeBox.width).toBeLessThanOrEqual(cardBox.x + cardBox.width)
  }
  const activeCard = page.getByRole("button", { name: /Active task/ }).locator("../..")
  await expect(activeCard).toHaveCSS("background-color", "rgb(255, 255, 0)")
  await expect(page.getByText(pauseLabel, { exact: true })).toHaveCount(0)
})

test("Weekly Planner saves only one owner's task and synchronizes all repeated cards", async ({ page }, info) => {
  const { tasks, writes } = await fixture(page)
  await page.goto("/weekly-planner?week=next")
  await expect(page.locator(`[data-task-marker-id="${taskIds[0]}"]`).first()).toBeVisible()
  await chooseSymbols(page, taskIds[0])
  expect(writes).toEqual([{ id: taskIds[0], body: { one_h_marker: "CLIENT_URGENT,M3", one_h_marker_comment: "Keep this comment" } }])
  expect(tasks[1].one_h_marker).toBeNull()
  for (const button of await page.locator(`[data-task-marker-id="${taskIds[0]}"] button[aria-haspopup="dialog"]`).all()) {
    await expect(button.locator('[data-task-marker-symbol]')).toHaveText(['!!!', 'M3'])
  }
  await expect(page.getByRole("dialog", { name: "Task Title", exact: true })).toHaveCount(0)
  await page.emulateMedia({ media: 'print' })
  await expect(page.locator(`[data-task-marker-id="${taskIds[0]}"]`).first()).toBeHidden()
  await expect(page.locator(`[data-task-marker-print="${taskIds[0]}"]`).first()).toBeVisible()
  await expect(page.locator(`[data-task-marker-print="${taskIds[0]}"]`).first()).toHaveText('!!! + M3')
  await page.emulateMedia({ media: 'screen' })
  await page.screenshot({ path: info.outputPath("weekly-symbols.png"), fullPage: true })
})

async function openGroup(page: Page) {
  await page.goto('/common')
  await page.getByRole('button', { name: /^This Week$/i }).click()
  const weekly = page.locator('.week-table-view')
  await expect(weekly.locator('[data-task-marker-group]')).toHaveCount(1)
  await expect(weekly.locator('[data-task-marker-id]')).toHaveCount(0)
  await weekly.getByRole('button', { name: 'Simbolet e grupit', exact: true }).click()
  return page.getByRole('dialog', { name: 'Simbolet e grupit', exact: true })
}

test("Common View distinguishes WFC INT from WFE and shows the selected confirmer", async ({ page }) => {
  await fixture(page)
  await page.route(/\/api\/common-view\?/, (route) => {
    const params = new URL(route.request().url()).searchParams
    const week = params.get("week_start")!
    const included = params.get("include")!.split(",")
    return route.fulfill({ json: {
      week_start: week, included, requested: included, missing: [], users: owners, departments: [department],
      items: {
        feedback: [], blocked: [], oneH: [], r1: [], problems: [],
        personal: [{ title: "GA: Personal work", status: "TODO", date: week }],
        external: [], internal: [], bz: [], late: [], absent: [], leave: [], externalHoliday: [], priority: [], diamond: [],
        waitingConfirmation: [{
          title: "Internal approval", status: "WAITING_CONFIRMATION", date: week,
          taskId: taskIds[0], userId: owners[0].id, assignees: [owners[0].full_name],
          confirmation_assignee_initials: "HS",
        }],
        waitingClient: [{
          title: "Client reply", status: "WAITING_CLIENT", date: week,
          taskId: taskIds[1], userId: owners[1].id, assignees: [owners[1].full_name],
        }],
      },
    } })
  })

  await page.goto("/common")
  await page.getByRole("button", { name: "This Week", exact: true }).click()
  const confirmation = page.locator(".week-table-row.waiting-confirmation")
  const client = page.locator(".week-table-row.waiting-client")
  await expect(confirmation.locator(".week-table-label")).toHaveCSS("background-color", "rgb(153, 246, 228)")
  await expect(client.locator(".week-table-label")).toHaveCSS("background-color", "rgb(226, 193, 91)")
  await expect(page.locator(".week-table-row.personal .week-table-label").first()).toHaveCSS("background-color", "rgb(243, 232, 255)")
  await expect(confirmation.getByText("CON: HS", { exact: true })).toBeVisible()
  await expect(client.getByText("CON: HS", { exact: true })).toHaveCount(0)
})

test("Common View shows the envelope on an email task card", async ({ page }) => {
  const { tasks } = await fixture(page)
  tasks[0].title = "LH: EM IT: 08:00 FW: BITTE DROP WF"
  tasks[1].title = "Hourly task"
  await page.goto("/common")
  await page.getByRole("button", { name: "This Week", exact: true }).click()
  const table = page.locator(".week-table-view")
  const emailCard = table.locator(".week-table-entry").filter({ hasText: "BITTE DROP WF" }).first()
  const ordinaryCard = table.locator(".week-table-entry").filter({ hasText: "Hourly task" }).first()
  await expect(emailCard.getByRole("img", { name: "Email", exact: true })).toBeVisible()
  await expect(emailCard.getByRole("img", { name: "Email", exact: true })).toHaveCSS("width", "44px")
  await expect(ordinaryCard).toBeVisible()
  await expect(ordinaryCard.getByRole("img", { name: "Email", exact: true })).toHaveCount(0)
})

for (const route of ["/open-tasks", `/tasks/${taskIds[0]}`]) {
  test(`${route} shows the prominent envelope on email tasks`, async ({ page }) => {
    const { tasks } = await fixture(page)
    tasks[0].title = "EM IT: 08:00 FW: BITTE DROP WF"
    await page.goto(route)
    const icon = page.getByRole("img", { name: "Email", exact: true }).first()
    await expect(icon).toBeVisible()
    await expect(icon).toHaveCSS("width", "44px")
  })
}

test("Common View shows clean weekly titles and shades only paused cards in screen and print", async ({ page }) => {
  await fixture(page)
  const title = (name: string) => `[[done]]${name}[[/done]]\n[[done]]${name} completed step[[/done]]`
  await page.route(/\/api\/common-view\?/, (route) => {
    const params = new URL(route.request().url()).searchParams
    const week = params.get("week_start")!
    const included = params.get("include")!.split(",")
    const task = (name: string, fields = {}) => ({
      title: title(name), date: week, status: "IN_PROGRESS", userId: owners[0].id,
      oneHMarker: "CLIENT_URGENT", ...fields,
    })
    return route.fulfill({ json: {
      week_start: week, included, requested: included, missing: [], users: owners,
      items: {
        late: [], absent: [], leave: [], externalHoliday: [], waitingClient: [], waitingConfirmation: [],
        r1: [], external: [], internal: [], bz: [], problems: [], feedback: [], priority: [], diamond: [],
        blocked: [task("Blocked task")],
        oneH: [task("Paused task", { is_paused: true, pause_label: "[Pauzë] Komenti: Në pritje", isDeadlineImportant: true }), task("Hourly task")],
        personal: [task("GA: Personal task")],
      },
    } })
  })
  await page.route("**/api/exports/common-view.xlsx", route => route.fulfill({ status: 200, body: "" }))
  await page.goto("/common")

  const table = page.locator(".week-table-view")
  const pausedTaskText = page.getByText("Paused task", { exact: true })
  const pausedTitle = table.getByText("Paused task", { exact: true })
  const pausedCard = table.locator(".week-table-entry").filter({ has: pausedTaskText })
  const pausedRow = table.locator(".week-table-row").filter({ has: pausedTaskText })
  const expectCardOnlyShading = async () => {
    const pauseGray = "rgb(203, 210, 218)"
    await expect(pausedCard).toHaveCSS("background-color", pauseGray)
    await expect(pausedCard).toHaveCSS("background-image", "none")
    await expect(pausedRow).not.toHaveCSS("background-color", pauseGray)
    for (const cell of await pausedRow.locator("td").all()) {
      await expect(cell).not.toHaveCSS("background-color", pauseGray)
    }
  }
  const titles = ["Blocked task", "Paused task", "Hourly task", "GA: Personal task"]
  for (const week of ["This Week", "Next Week", "This Week Short", "Next Week Short"]) {
    await page.getByRole("button", { name: week, exact: true }).click()
    await expect(pausedTitle).toBeVisible()
    await expectCardOnlyShading()
    for (const name of titles) {
      const visibleTitle = table.getByText(name, { exact: true })
      await expect(visibleTitle).toBeVisible()
      await expect(visibleTitle).toHaveCSS("text-decoration-line", "none")
    }
    await expect(table.getByText(/completed step/)).toHaveCount(0)

    await page.emulateMedia({ media: "print" })
    await expect(pausedTitle).toBeVisible()
    await expectCardOnlyShading()
    await expect(table.getByText(/completed step/)).toHaveCount(0)
    await page.emulateMedia({ media: "screen" })
  }

  await page.getByRole("button", { name: "Next Week", exact: true }).click()
  const [request] = await Promise.all([
    page.waitForRequest("**/api/exports/common-view.xlsx"),
    page.getByRole("button", { name: "Export Excel", exact: true }).click(),
  ])
  const excelText = (request.postDataJSON().rows as string[][]).flat().join("\n")
  for (const name of titles) expect(excelText).toContain(name)
  expect(excelText).not.toMatch(/completed step|\[\[\/?done\]\]/)
})

test("Short displays TT weekly, daily and completed quantities and keeps daily counts without a weekly row", async ({ page }) => {
  await fixture(page)
  const week = "2026-12-14"
  const counts = [[10, 2, 2], [10, 1, 1], [79, 17, 17]]
  const cards = [...counts, [0, 6, 3], []].map(([weekly, total, done], i) => ({
    kind: "task", task_id: `tt-${i}`, reference_id: `tt-${i}`, title: `Task ${i}`,
    project_id: "tt", project_title: "TT - Catalog", department_id: department.id,
    assignments: [{
      user_id: owners[0].id, name: owners[0].full_name, task_id: `tt-${i}`, status: "DONE",
      products_by_day: total ? { [week]: [total, done] } : null,
      planner_products: weekly ? { [week]: {
        department_name: "Project Content Manager", weekly_planned_products: weekly,
        day_total_products: total, day_done_products: done,
      } } : {},
      deadline_slot: { day: week, period: "am" },
    }],
  }))
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: cards }))
  await page.route("**/api/planners/weekly-table?*", route => route.fulfill({ json: { departments: [{
    department_name: "Development", days: [],
  }] } }))
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  for (const label of ["10/2/2 pcs", "10/1/1 pcs", "79/17/17 pcs", "6/3 pcs"]) {
    await expect(page.getByText(label, { exact: true })).toBeVisible()
  }
  await expect(page.getByText(/ pcs$/)).toHaveCount(4)
})

test("Weekly Planner Short shows daily project quantities per owner and falls back to task quantities", async ({ page }) => {
  await fixture(page)
  await page.route("**/api/tasks?*", route => route.fulfill({ json: [
    { id: taskIds[1], daily_products: 2, internal_notes: "completed_products=2" },
  ] }))
  const week = "2026-12-14"
  const task_id = taskIds[0]
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: [{
    kind: "task", reference_id: task_id, task_id, title: "Product check",
    project_id: "project", project_title: "Catalog", department_id: department.id,
    assignments: owners.map(owner => ({
      user_id: owner.id, name: owner.full_name, task_id, status: "TODO", due_date: null,
      total_products: 24, completed_products: 0, deadline_slot: { day: week, period: "am" },
    })),
  }, {
    kind: "task", reference_id: taskIds[1], task_id: taskIds[1], title: "NEVADA",
    project_id: "project", project_title: "TT - Catalog", department_id: department.id,
    assignments: [{ user_id: owners[0].id, task_id: taskIds[1], status: "DONE",
      deadline_slot: { day: week, period: "am" } }],
  }] }))
  await page.route("**/api/planners/weekly-table?*", route => route.fulfill({ json: { departments: [{
    department_name: department.name, days: [{ date: week, users: [{
      user_id: owners[0].id, pm_projects: [],
      am_projects: [{ tasks: [{ task_id, total_products: 12, completed_products: 5 }] }],
    }] }],
  }] } }))
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  await expect(page.getByText("12/5 pcs", { exact: true })).toBeVisible()
  await expect(page.getByText("24/0 pcs", { exact: true })).toBeVisible()
  await expect(page.getByText("2/2 pcs", { exact: true })).toBeVisible()
})

test("Weekly Planner Short hides title markup and preserves it when saving", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  const week = "2026-12-21"
  const heading = "Catalog task"
  const markup = "\n[[added]]Shtuar nga Claude · Compare orders[[/added]]\n[[done]]Check the list[[/done]]"
  tasks[0].title = heading + markup
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: [{
    kind: "task", reference_id: tasks[0].id, task_id: tasks[0].id, title: tasks[0].title,
    department_id: department.id,
    assignments: [{
      user_id: owners[0].id, name: owners[0].full_name, task_id: tasks[0].id, status: "TODO", due_date: null,
      deadline_slot: { day: week, period: "am" },
    }],
  }] }))
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  const edit = page.getByRole("button", { name: `Ndrysho llojin e detyrës: ${heading}` })
  await edit.click()
  const dialog = page.getByRole("dialog", { name: "Edit task" })
  const title = dialog.getByLabel("Title")
  const details = "\nShtuar nga Claude · Compare orders\nCheck the list"
  await expect(title).toHaveValue(heading + details)
  await title.fill("Updated catalog task" + details)
  await dialog.getByRole("button", { name: "Save changes" }).click()
  await expect(dialog).toBeHidden()
  expect(writes[0]?.body.title).toBe("Updated catalog task" + markup)

  Object.assign(tasks[0], { ga_note_origin_id: taskIds[1] })
  await edit.click()
  await expect(title).toBeDisabled()
  await expect(title).toHaveValue("Updated catalog task" + details)
})

test("Weekly Planner Short shows dated assignments only in their AM/PM cells and skips PV/FEST", async ({ page }) => {
  await fixture(page)
  const week = "2027-01-04"
  const tuesday = "2027-01-05"
  const wednesday = "2027-01-06"
  const thursday = "2027-01-07"
  const owner = owners[0]
  const cards = [
    { title: "Dated AM", range: { day: tuesday, period: "am", through: { day: thursday, period: "am" },
      excluded: [{ day: tuesday, period: "pm" }, { day: wednesday, period: "pm" }] } },
    { title: "Dated PM", range: { day: tuesday, period: "pm", through: { day: thursday, period: "pm" },
      excluded: [{ day: wednesday, period: "am" }, { day: thursday, period: "am" }] } },
    { title: "Dated all day", range: { day: tuesday, period: "am", through: { day: tuesday, period: "pm" } } },
    { title: "Only on leave", range: { day: wednesday, period: "am" } },
  ].map(({ title, range }, index) => {
    const taskId = `00000000-0000-4000-8000-00000000000${index}`
    return {
      kind: "task", reference_id: taskId, task_id: taskId, title, department_id: department.id,
      assignments: [{ user_id: owner.id, name: owner.full_name, task_id: taskId, status: "TODO", due_date: null,
        dated_slot: range, date_only: true }],
    }
  })
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: [
    ...cards, {
      kind: "task", reference_id: taskIds[0], task_id: taskIds[0], title: "Overdue urgent PM", department_id: department.id,
      assignments: [{ user_id: owner.id, name: owner.full_name, task_id: taskIds[0], status: "TODO", due_date: null,
        start_slot: { day: week, period: "pm" }, carry_over: true }],
    },
  ] }))
  await page.route("**/api/common-entries/blocks?**", route => route.fulfill({ json: [week, wednesday].map(day => ({
    user_id: owner.id, start_date: day, end_date: day, full_day: true,
  })) }))
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  const shownIn = (day: string, period: string) =>
    page.locator(`[data-short-plan-day="${day}"][data-short-plan-period="${period}"][data-short-plan-owner="${owner.id}"]`)
  for (const date of [tuesday, thursday]) {
    await expect(shownIn(date, "am").getByRole("link", { name: "Dated AM" })).toBeVisible()
    await expect(shownIn(date, "pm").getByRole("link", { name: "Dated PM" })).toBeVisible()
    await expect(shownIn(date, "am").getByRole("link", { name: "Dated PM" })).toHaveCount(0)
    await expect(shownIn(date, "pm").getByRole("link", { name: "Dated AM" })).toHaveCount(0)
  }
  await expect(shownIn(tuesday, "am").getByRole("link", { name: "Dated all day" })).toBeVisible()
  await expect(shownIn(tuesday, "pm").getByRole("link", { name: "Dated all day" })).toBeVisible()
  await expect(shownIn(wednesday, "am").getByText("PV/FEST")).toBeVisible()
  await expect(shownIn(wednesday, "pm").getByRole("link")).toHaveCount(0)
  await expect(page.getByRole("link", { name: "Only on leave" })).toHaveCount(0)
  await expect(shownIn(tuesday, "pm").getByRole("link", { name: "Overdue urgent PM" })).toBeVisible()
  await expect(shownIn(tuesday, "am").getByRole("link", { name: "Overdue urgent PM" })).toHaveCount(0)
})

test("Weekly Planner Short fills an interval while scrolling with the blue handle held", async ({ page }) => {
  await fixture(page)
  const week = "2026-12-21"
  const wednesday = "2026-12-23"
  const taskId = taskIds[0]
  const owner = owners[0]
  const start = { day: week, period: "am" }
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: [{
    kind: "task", reference_id: taskId, task_id: taskId, title: "Extend this interval",
    department_id: department.id,
    assignments: [{ user_id: owner.id, name: owner.full_name, task_id: taskId, status: "TODO", due_date: null, deadline_slot: start }],
  }] }))
  await page.route("**/plan/*/placement", route => route.fulfill({ json: null }))
  await page.setViewportSize({ width: 1280, height: 640 })
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  const handle = page.getByTitle("Tërhiq për ta shtrirë në disa qeliza")
  await expect(handle).toBeVisible()
  await page.addStyleTag({ content: "[data-short-plan-day] { height: 150px; }" })
  await handle.hover()
  const destination = page.locator(`[data-short-plan-day="${wednesday}"][data-short-plan-period="am"][data-short-plan-owner="${owner.id}"]`)
  await expect(destination).not.toBeInViewport()
  const handleBox = (await handle.boundingBox())!
  await page.mouse.down()
  await page.mouse.move(handleBox.x + handleBox.width / 2, handleBox.y + handleBox.height / 2 + 12)
  await page.mouse.wheel(0, 600)
  await expect(destination).toBeInViewport()
  const box = (await destination.boundingBox())!
  await page.mouse.move(box.x + box.width / 2, box.y + box.height / 2)
  await expect(destination).toHaveAttribute("data-short-drag-preview", "range")
  const placement = page.waitForRequest(request => request.method() === "PATCH" && request.url().endsWith("/placement"))
  await page.mouse.up()
  expect((await placement).postDataJSON()).toMatchObject({
    ...start, through: { day: wednesday, period: "am" }, task_id: taskId, user_id: owner.id,
  })
  await expect(destination).not.toHaveAttribute("data-short-drag-preview", "range")
})

test("Weekly Planner Short shades later days per owner in the table and outputs", async ({ page }) => {
  await fixture(page)
  const week = "2026-12-21"
  const tuesday = "2026-12-22"
  const task_id = taskIds[0]
  const title = "Repeated catalog check"
  await page.route(`**/api/weekly-planner-short/${week}`, route =>
    route.fulfill({ json: { questions: [], comments: [], points: [], department_confirmations: {} } }))
  await page.route(`**/api/weekly-planner-short/${week}/plan`, route => route.fulfill({ json: [{
    kind: "task", reference_id: task_id, task_id, title,
    project_id: "project", project_title: "Catalog", department_id: department.id,
    assignments: owners.map((owner, index) => ({
      user_id: owner.id, name: owner.full_name, task_id, status: "TODO", due_date: null,
      deadline_slot: index ? { day: tuesday, period: "am" } : {
        day: week, period: "am", through: { day: tuesday, period: "am" },
      },
    })),
  }] }))
  await page.route(`**/api/weekly-planner-short/${week}/plan.xlsx`, route => route.fulfill({ body: "fixture" }))
  await page.goto(`/weekly-planner-short?tab=plan&week=${week}`)
  const tasks = page.getByRole("link", { name: title, exact: true })
  await expect(tasks).toHaveCount(4)
  const muted = "rgb(156, 163, 175)"
  for (const index of [0, 1, 3]) {
    await expect(tasks.nth(index)).not.toHaveCSS("color", muted)
  }
  await expect(tasks.nth(2)).toHaveCSS("color", muted)
  const repeated = tasks.nth(2).locator("xpath=ancestor::li[1]")
  for (const name of ["Ndrysho llojin e detyrës", "Cakto edhe te një person tjetër", "Shto interval", "Hiqe nga kjo qelizë"]) {
    const control = repeated.getByRole("button", { name: `${name}: ${title}` })
    await expect(control).toBeEnabled()
    await expect(control).toHaveCSS("color", muted)
  }
  await expect(repeated.locator("[data-task-marker-id]")).toHaveCSS("filter", "grayscale(1)")
  await expect(repeated.getByRole("button", { name: `Shto interval: ${title}` }).locator("svg")).toHaveCSS("color", muted)

  await page.evaluate(() => {
    window.open = () => {
      const frame = document.createElement("iframe")
      frame.title = "Short print fixture"
      document.body.append(frame)
      frame.contentWindow!.focus = () => undefined
      frame.contentWindow!.print = () => undefined
      return frame.contentWindow
    }
    const drawText = CanvasRenderingContext2D.prototype.fillText
    CanvasRenderingContext2D.prototype.fillText = function (text, x, y, maxWidth) {
      if (text.includes("Repeated catalog check")) {
        document.body.dataset.shortPngTaskColors = [document.body.dataset.shortPngTaskColors, this.fillStyle].filter(Boolean).join(",")
      }
      drawText.call(this, text, x, y, maxWidth)
    }
  })
  await page.getByRole("button", { name: "Print", exact: true }).click()
  const printed = page.frameLocator('iframe[title="Short print fixture"]').locator("td p").filter({ hasText: title })
  await expect(printed).toHaveCount(4)
  for (const [index, color] of ["rgb(0, 0, 0)", "rgb(0, 0, 0)", muted, "rgb(0, 0, 0)"].entries()) {
    await expect(printed.nth(index)).toHaveCSS("color", color)
  }

  const [excel] = await Promise.all([
    page.waitForRequest(`**/api/weekly-planner-short/${week}/plan.xlsx`),
    page.getByRole("button", { name: "Export Excel", exact: true }).click(),
  ])
  const rows = excel.postDataJSON().sections[0].rows as { cells: { text: string; text_color?: string }[][] }[]
  const exported = rows.flatMap(row => row.cells.flat()).filter(item => item.text.includes(title))
  expect(exported.map(item => item.text_color)).toEqual([undefined, undefined, "9CA3AF", undefined])

  await page.getByRole("combobox", { name: "Departamenti" }).click()
  await page.getByRole("option", { name: department.name, exact: true }).click()
  await page.getByRole("button", { name: "PNG", exact: true }).click()
  await expect(page.locator("body")).toHaveAttribute("data-short-png-task-colors", "#111827,#111827,#9ca3af,#111827")
})

test("Common View Short filters both workweeks and the weekly print", async ({ page }) => {
  await page.setViewportSize({ width: 1440, height: 900 })
  await fixture(page)
  await page.route("**/api/planners/weekly-table?*", route => {
    const week = new URL(route.request().url()).searchParams.get("week_start")!
    const day = new Date(`${week}T12:00:00Z`)
    day.setUTCDate(day.getUTCDate() + 1)
    return route.fulfill({ json: { departments: [{
      department_name: "Development",
      days: [{ date: day.toISOString().slice(0, 10), users: [{
        user_id: owners[0].id, pm_projects: [],
        am_projects: [{ tasks: [{ task_id: "physical-project", total_products: 20, completed_products: 12 }] }],
      }] }],
    }] } })
  })
  let includeShortConfirmations = true
  await page.route(/\/api\/common-view\?/, (route) => {
    const url = new URL(route.request().url())
    const week = url.searchParams.get("week_start")!
    const included = url.searchParams.get("include")!.split(",")
    const task = (offset: number, title: string, fields = {}) => {
      const date = new Date(`${week}T12:00:00Z`)
      date.setUTCDate(date.getUTCDate() + offset)
      return { date: date.toISOString().slice(0, 10), title, status: "TODO", ...fields }
    }
    return route.fulfill({ json: {
      week_start: week, included, requested: included, missing: [], users: owners,
      items: {
        late: [], absent: [], leave: [], externalHoliday: [], problems: [], feedback: [],
        priority: [], bz: [], internal: [],
        external: [task(0, "External meeting", { time: "10:00" })],
        oneH: [
          task(2, "Paused flagged task", { one_h_marker: "CLIENT_URGENT", is_paused: true }),
          task(0, "Urgent review", { oneHMarker: "M3,CLIENT_URGENT" }),
          task(2, "08:00 inventory"),
          task(2, "GA review", { task_id: "ga-review", one_h_marker: "FLAG,CLIENT_URGENT", one_h_marker_by_ga: true }),
          task(0, "Ordinary review", { oneHMarker: "DOUBLE_EXCLAM" }),
        ],
        r1: [
          task(1, "Deadline review", { is_deadline_important: true }),
          task(1, "Flagged R1", { one_h_marker: "F,M3" }),
        ],
        blocked: [task(3, "Blocked review"), task(3, "GA-only block task", { one_h_marker: "FLAG" })],
        personal: [
          task(4, "GA: Personal review"),
          task(0, "GA: Repeated GA review", { task_id: "repeated-personal-ga" }),
          task(2, "GA: Repeated GA review", { task_id: "repeated-personal-ga" }),
          task(4, "GA: GA-only personal task", { one_h_marker: "FLAG" }),
          task(4, "KA: Other review"),
          task(4, "KA: Flagged personal", { one_h_marker: "FLAG,CLIENT_URGENT" }),
          task(4, "DV: Personal PX task", { one_h_marker: "FLAG" }),
          task(4, "DV: PX weekly goal", { one_h_marker: "CLIENT_URGENT" }),
        ],
        important: included.includes("short_tasks") ? [
          task(0, "Flagged project task", { one_h_marker: "FLAG", project_id: "project" }),
          task(1, "GA weekly project goal", {
            one_h_marker: "FLAG,CLIENT_URGENT", project_id: "project",
            planner_products: included.includes("short_products") ? {
              department_name: "Project Content Manager", project_title: "TT - Catalog",
              weekly_planned_products: 79, day_total_products: 17, day_done_products: 17,
            } : undefined,
          }),
          task(1, "Physical project task", {
            task_id: "physical-project", user_id: owners[0].id, one_h_marker: "F,CLIENT_URGENT",
            project_id: "project", total_products: 20, completed_products: 10,
          }),
          task(1, "F-only project task", { one_h_marker: "F", project_id: "project" }),
          task(2, "08:00 Project review", { project_id: "project" }),
          task(3, "Unmarked project task", { project_id: "project" }),
          task(1, "Urgent general task", { one_h_marker: "CLIENT_URGENT" }),
          task(3, "Flagged task waiting for client", { one_h_marker: "FLAG,CLIENT_URGENT", status: "WAITING_CLIENT" }),
          ...(includeShortConfirmations ? [
            task(4, "Flagged approval", { one_h_marker: "FLAG,CLIENT_URGENT", status: "WAITING_CONFIRMATION" }),
          ] : []),
        ] : [],
        waitingConfirmation: [
          task(0, "Ordinary approval", { oneHMarker: "DOUBLE_EXCLAM" }),
          ...(includeShortConfirmations ? [
            task(1, "Deadline approval", { isDeadlineImportant: true }),
            task(2, "08:00 approval workflow"),
            task(3, "Urgent approval", { oneHMarker: "M3,CLIENT_URGENT" }),
            task(4, "Flagged approval", { task_id: "flagged-approval", one_h_marker: "FLAG,CLIENT_URGENT" }),
          ] : []),
        ].map(entry => ({ ...entry, status: "WAITING_CONFIRMATION" })),
      },
    } })
  })

  await page.goto("/common")
  const fullWeek = page.getByRole("button", { name: "Next Week", exact: true })
  const thisWeekShort = page.getByRole("button", { name: "This Week Short", exact: true })
  const nextWeekShort = page.getByRole("button", { name: "Next Week Short", exact: true })
  await expect(nextWeekShort).toBeVisible()
  expect((await thisWeekShort.boundingBox())!.y).toBeGreaterThan((await fullWeek.boundingBox())!.y)
  expect((await nextWeekShort.boundingBox())!.y).toBe((await thisWeekShort.boundingBox())!.y)
  await expect(thisWeekShort).toHaveCSS("background-color", "rgb(240, 253, 250)")
  const table = page.locator(".week-table-view")
  const confirmation = table.locator(".week-table-row.waiting-confirmation")
  const excludedApproval = confirmation.getByText("Ordinary approval")
  const matchingApprovals = ["Deadline approval", "08:00 approval workflow", "Urgent approval", "Flagged approval"]
  const matching = ["Urgent review", "Deadline review", "08:00 inventory", "Blocked review", "Personal review"]
  const markedTasks = [
    ["1H", "GA review"],
    ["P: KA", "Flagged personal"],
    ["WFE", "Flagged task waiting for client"],
    ["DETYRA TË TJERA", "Urgent general task"],
    ["PRJK", "GA weekly project goal"],
    ["PRJK", "Physical project task"],
    ["PRJK", "08:00 Project review"],
  ]
  const rowWithLabel = (label: string) => table.locator(".week-table-row").filter({
    has: page.locator(".week-table-label").getByText(label, { exact: true }),
  })
  const repeatedGA = rowWithLabel("P: GA").locator(".repeat-task-muted").filter({ hasText: "Repeated GA review" })
  const firstGA = rowWithLabel("P: GA").locator(".week-table-entry:not(.repeat-task-muted)").filter({ hasText: "Repeated GA review" })
  const excluded = ["Ordinary review", "Other review", "External meeting"]
  const hiddenInShort = [
    "Personal PX task", "Unmarked project task", "Paused flagged task", "Flagged project task",
    "F-only project task", "Flagged R1", "GA-only block task", "GA-only personal task",
  ]
  for (const week of ["This Week", "Next Week"]) {
    const short = page.getByRole("button", { name: `${week} Short`, exact: true })
    await short.click()
    await expect(short).toHaveAttribute("aria-pressed", "true")
    await expect(table.locator(".week-table-date-header")).toHaveCount(5)
    for (const [day, title] of matching.entries()) {
      await expect(table.locator(`tbody tr td:nth-child(${day + 3})`).getByText(title)).toBeVisible()
    }
    for (const title of [...excluded, ...hiddenInShort]) await expect(table.getByText(title)).toHaveCount(0)
    await expect(rowWithLabel("P: PX").getByText("PX weekly goal")).toBeVisible()
    await expect(firstGA).toHaveCSS("background-color", "rgb(216, 180, 254)")
    await expect(repeatedGA).toHaveCSS("background-color", "rgb(243, 244, 246)")
    await expect(repeatedGA).toHaveCSS("color", "rgb(107, 114, 128)")
    await expect(firstGA.getByText("GA: Repeated GA review")).toHaveCSS("font-weight", "600")
    await expect(repeatedGA.getByText("GA: Repeated GA review")).not.toHaveCSS("font-weight", "600")
    await expect(rowWithLabel("PRJK").getByText("20/12 pcs")).toBeVisible()
    await expect(rowWithLabel("PRJK").getByText("79/17/17 pcs")).toBeVisible()
    await expect(rowWithLabel("PAUZË")).toHaveCount(0)
    for (const title of matchingApprovals) await expect(confirmation.getByText(title, { exact: true })).toBeVisible()
    for (const [label, title] of markedTasks) await expect(rowWithLabel(label).getByText(title)).toBeVisible()
    await expect(table.getByText("Flagged approval", { exact: true })).toHaveCount(1)
    await expect(rowWithLabel("1H").locator('[data-task-marker-symbol="FLAG"]')).toHaveText("(GA)")
    await expect(confirmation.locator('[data-task-marker-symbol="FLAG"]')).toBeVisible()
    await expect(excludedApproval).toHaveCount(0)
  }

  await page.emulateMedia({ media: "print" })
  await expect(table.getByText("COMMON VIEW - WEEK PLAN SHORT")).toBeVisible()
  await expect(table.getByText("Urgent review")).toBeVisible()
  await expect(table.getByText("Ordinary review")).toHaveCount(0)
  for (const title of hiddenInShort) await expect(table.getByText(title)).toHaveCount(0)
  await expect(rowWithLabel("P: PX")).toBeHidden()
  await expect(repeatedGA).toBeVisible()
  await expect(repeatedGA).toHaveCSS("background-color", "rgb(243, 244, 246)")
  await expect(repeatedGA).toHaveCSS("color", "rgb(107, 114, 128)")
  await expect(firstGA.getByText("GA: Repeated GA review")).toHaveCSS("font-weight", "600")
  await expect(repeatedGA.getByText("GA: Repeated GA review")).not.toHaveCSS("font-weight", "600")
  await expect(rowWithLabel("PRJK").getByText("20/12 pcs")).toBeVisible()
  await expect(rowWithLabel("PRJK").getByText("79/17/17 pcs")).toBeVisible()
  await expect(table.locator(".print-header .short-week-task-legend")).not.toContainText("P: PX")
  await expect(rowWithLabel("PAUZË")).toHaveCount(0)
  for (const title of matchingApprovals) await expect(confirmation.getByText(title, { exact: true })).toBeVisible()
  for (const [label, title] of markedTasks) await expect(rowWithLabel(label).getByText(title)).toBeVisible()
  await expect(table.locator('[data-task-marker-print="ga-review"]')).toBeVisible()
  await expect(confirmation.locator('[data-task-marker-print="flagged-approval"]')).toBeVisible()
  await expect(excludedApproval).toHaveCount(0)
  await page.emulateMedia({ media: "screen" })

  await page.route("**/api/exports/common-view.xlsx", route => route.fulfill({ status: 200, body: "" }))
  const shortExportRequest = page.waitForRequest("**/api/exports/common-view.xlsx")
  await page.getByRole("button", { name: "Export Excel", exact: true }).click()
  const shortExportRows = (await shortExportRequest).postDataJSON().rows as string[][]
  expect(shortExportRows.some(row => row[1] === "PAUZË")).toBe(false)
  expect(shortExportRows.find(row => row[1] === "PRJK")?.join("\n")).toContain("20/12 pcs")
  expect(shortExportRows.find(row => row[1] === "PRJK")?.join("\n")).toContain("79/17/17 pcs")
  expect(shortExportRows.flat().join("\n")).not.toContain("Paused flagged task")

  await page.getByRole("button", { name: "Next Week", exact: true }).click()
  for (const title of excluded) await expect(table.getByText(title)).toBeVisible()
  await expect(rowWithLabel("P: PX").getByText("Personal PX task")).toBeVisible()
  await expect(rowWithLabel("PAUZË").getByText("Paused flagged task")).toBeVisible()
  await expect(excludedApproval).toBeVisible()
  await expect(rowWithLabel("DETYRA TË TJERA")).toHaveCount(0)

  const exportRequest = page.waitForRequest("**/api/exports/common-view.xlsx")
  await page.getByRole("button", { name: "Export Excel", exact: true }).click()
  const exportRows = (await exportRequest).postDataJSON().rows as string[][]
  expect(exportRows.some(row => row[1].startsWith("P: GA"))).toBe(true)
  expect(exportRows.some(row => row[1].startsWith("P: PX") || row[1] === "DETYRA TË TJERA")).toBe(false)

  includeShortConfirmations = false
  await page.reload()
  await fullWeek.click()
  await expect(excludedApproval).toBeVisible()
  await nextWeekShort.click()
  await expect(confirmation).toHaveCount(0)
})

test("Common View Short prints one sheet when it fits and two when it overflows", async ({ page }, testInfo) => {
  await fixture(page)
  let taskCount = 4
  await page.route(/\/api\/common-view\?/, (route) => {
    const url = new URL(route.request().url())
    const date = url.searchParams.get("week_start")!
    const included = url.searchParams.get("include")!.split(",")
    return route.fulfill({ json: {
      week_start: date, included, requested: included, missing: [], users: owners,
      items: {
        late: [], absent: [], leave: [], externalHoliday: [], problems: [], feedback: [],
        priority: [], bz: [], internal: [], external: [], blocked: [], r1: [], personal: [],
        waitingConfirmation: [],
        oneH: Array.from({ length: taskCount }, (_, index) => ({
          date, title: `Weekly review task ${index + 1} with a description for the printed column`,
          status: "TODO", oneHMarker: "F", finishPeriod: index < taskCount / 2 ? "AM" : "PM",
        })),
      },
    } })
  })

  await page.goto("/common")
  const shortWeek = page.getByRole("button", { name: "This Week Short", exact: true })
  const table = page.locator(".week-table-view")
  await shortWeek.click()
  await expect(table.getByText("Weekly review task 4 with")).toBeVisible()
  const shortPdf = await page.pdf({ path: testInfo.outputPath("short-week.pdf"), preferCSSPageSize: true })
  expect(shortPdf.toString("latin1").match(/\/Type\s*\/Page\b/g)).toHaveLength(1)

  taskCount = 20
  await page.getByRole("button", { name: "Next Week Short", exact: true }).click()
  await expect(table.getByText("Weekly review task 20 with")).toBeVisible()
  const longPdf = await page.pdf({ path: testInfo.outputPath("long-week.pdf"), preferCSSPageSize: true })
  expect(longPdf.toString("latin1").match(/\/Type\s*\/Page\b/g)).toHaveLength(2)
})

test("Common View Short opens the missing-task list on demand and counts grouped copies as visible", async ({ page }) => {
  await fixture(page)
  let firstWeek: string | undefined
  await page.route(/\/api\/common-view\?/, route => {
    const query = new URL(route.request().url()).searchParams
    const week = query.get("week_start")!
    const included = query.get("include")!.split(",")
    firstWeek ??= week
    const task = (task_id: string, title: string, one_h_marker: string, userIndex = 0) => ({
      task_id, title, date: week, one_h_marker, status: "TODO", person: owners[userIndex].full_name,
      user_id: owners[userIndex].id,
    })
    const grouped = [task("shown-1", "Grouped task", "F,CLIENT_URGENT"), task("shown-2", "Grouped task", "F,CLIENT_URGENT", 1)]
    const hidden = { ...task("missing", "08:00 General task excluded by Short", ""), project_id: null }
    const paused = { ...task("paused", "Paused candidate", "CLIENT_URGENT"), is_paused: true }
    const excluded = [
      paused,
      task("physical", "Physical candidate", "F"),
      task("ga-only", "GA-only candidate", "FLAG"),
    ]
    const candidates = (week === firstWeek ? [...grouped, hidden] : grouped).map(entry => ({
      ...entry, marker: entry.one_h_marker, eight_am: entry.task_id === hidden.task_id, deadline: false,
    }))
    const empty = Object.fromEntries([
      "late", "absent", "leave", "externalHoliday", "waitingConfirmation", "blocked", "r1", "personal",
      "external", "internal", "bz", "problems", "feedback", "priority",
    ].map(key => [key, []]))
    return route.fulfill({ json: {
      week_start: week, included, requested: included, missing: [], users: owners, departments: [department],
      short_task_candidates: included.includes("short_tasks")
        ? [...candidates, ...excluded.map(entry => ({
          ...entry, marker: entry.one_h_marker, eight_am: false, deadline: false,
        }))]
        : null,
      items: { ...empty, oneH: grouped, important: week === firstWeek ? [hidden] : [] },
    } })
  })

  await page.goto("/common")
  await page.getByRole("button", { name: "This Week Short", exact: true }).click()
  const audit = page.getByRole("region", { name: "Kontrolli i detyrave Short" })
  const toggle = audit.getByRole("button", { name: "1 detyrë pa dalë" })
  const missingTask = audit.getByRole("link", { name: "08:00 General task excluded by Short" })
  await expect(toggle).toHaveAttribute("aria-expanded", "false")
  await expect(audit).toHaveCSS("display", "block")
  await expect(missingTask).toBeHidden()
  await toggle.click()
  await expect(toggle).toHaveAttribute("aria-expanded", "true")
  await expect(missingTask).toHaveAttribute("href", "/tasks/missing")
  await expect(audit.getByText("Përjashtuar nga rregullat e rreshtave Short", { exact: false })).toBeVisible()
  await expect(audit.getByText("Grouped task")).toHaveCount(0)
  await expect(audit.getByText("Paused candidate")).toHaveCount(0)
  await toggle.click()
  await expect(missingTask).toBeHidden()
  await toggle.click()
  await page.emulateMedia({ media: "print" })
  await expect(audit).toBeHidden()
  await page.emulateMedia({ media: "screen" })
  await page.getByRole("button", { name: "Next Week Short", exact: true }).click()
  await expect(audit.getByRole("button", { name: /Të gjitha detyrat e kontrolluara kanë dalë/ })).toBeDisabled()
  await page.getByRole("button", { name: "This Week Short", exact: true }).click()
  await expect(toggle).toHaveAttribute("aria-expanded", "false")
  await expect(missingTask).toBeHidden()
})

test("Common View Short groups 1H by period and sorts each user's tasks by priority", async ({ page }) => {
  await fixture(page)
  const orderedUsers = owners.map((owner, index) => ({ ...owner, weekly_planner_sort_order: 2 - index }))
  await page.route(/\/api\/common-view\?/, (route) => {
    const params = new URL(route.request().url()).searchParams
    const week = params.get("week_start")!
    const included = params.get("include")!.split(",")
    const task = (userIndex: number, title: string, fields = {}) => ({
      title, date: week, status: "TODO", finishPeriod: "AM", oneHMarker: "CLIENT_URGENT",
      userId: owners[userIndex].id, person: owners[userIndex].full_name, departmentId: department.id,
      ...fields,
    })
    const items = Object.fromEntries([
      "late", "absent", "leave", "externalHoliday", "waitingClient", "waitingConfirmation", "blocked",
      "r1", "personal", "external", "internal", "bz", "problems", "feedback", "priority", "diamond",
    ].map(name => [name, []]))
    return route.fulfill({ json: {
      week_start: week, included, requested: included, missing: [], users: orderedUsers, departments: [department],
      items: { ...items, oneH: [
        task(0, "08:00 first user"),
        task(1, "Urgent second user", { oneHReportSlot: "10:00" }),
        task(1, "Deadline second user", { oneHMarker: null, isDeadlineImportant: true }),
        task(1, "08:00 second user", { oneHReportSlot: "11:00", isDeadlineImportant: true, status: "DONE" }),
        task(0, "Urgent first user PM", { finishPeriod: "PM" }),
        task(1, "Urgent second user PM", { finishPeriod: "PM", oneHMarkerComment: "Comment in full view" }),
        task(1, "08:00 second user PM", { finishPeriod: "PM" }),
        task(0, "Task spanning both periods", { finishPeriod: "AM/PM" }),
      ] },
    } })
  })

  await page.goto("/common")
  const row = page.locator(".week-table-row.oneh")
  const am = row.getByRole("group", { name: "AM", exact: true })
  const pm = row.getByRole("group", { name: "PM", exact: true })
  const amRow = row.filter({ has: page.getByRole("group", { name: "AM", exact: true }) })
  const pmRow = row.filter({ has: page.getByRole("group", { name: "PM", exact: true }) })
  const expectedAM = ["08:00 second user", "Deadline second user", "Urgent second user", "08:00 first user"]
  const expectedPM = ["08:00 second user PM", "Urgent second user PM", "Urgent first user PM"]
  for (const week of ["This Week Short", "Next Week Short"]) {
    await page.getByRole("button", { name: week, exact: true }).click()
    await expect(amRow.locator(".week-table-period-heading")).toHaveText(Array(5).fill("AM"))
    await expect(pmRow.locator(".week-table-period-heading")).toHaveText(Array(5).fill("PM"))
    await expect(row.getByRole("group")).toHaveText([/^AM/, /^PM/])
    await expect(am.locator(".period-indicator")).toHaveText(["AM/PM"])
    await expect(pm.locator(".period-indicator")).toHaveCount(0)
    await expect(row.getByText("Comment in full view", { exact: false })).toHaveCount(0)
    await expect(am.locator(".week-table-entry-main > span > span").filter({ hasText: /user/ }))
      .toHaveText(expectedAM)
    await expect(pm.locator(".week-table-entry-main > span > span").filter({ hasText: /user/ }))
      .toHaveText(expectedPM)
  }
  await page.emulateMedia({ media: "print" })
  await expect(am.getByText("08:00 second user", { exact: true })).toBeVisible()
  await expect(pm.getByText("Urgent first user PM", { exact: true })).toBeVisible()
  await expect(pm.locator(".period-indicator")).toHaveCount(0)
  await expect(row.getByText("Comment in full view", { exact: false })).toHaveCount(0)
  await expect(pmRow.locator("td").first()).toHaveCSS("border-top-width", "2px")
  await page.emulateMedia({ media: "screen" })
  await page.getByRole("button", { name: "Next Week", exact: true }).click()
  await expect(am).toHaveCount(0)
  await expect(pm).toHaveCount(0)
  await expect(row.locator(".period-indicator").filter({ hasText: /^PM$/ })).toHaveCount(3)
  await expect(row.getByText("Comment in full view", { exact: false })).toBeVisible()
})

async function chooseGroupSymbols(page: Page) {
  await page.getByRole('button', { name: 'Simbolet për të gjithë', exact: true }).click()
  const picker = page.getByRole('dialog', { name: 'Simbolet', exact: true })
  await picker.getByRole('checkbox', { name: '!!!', exact: true }).check()
  await picker.getByRole('checkbox', { name: 'M3', exact: true }).check()
  await picker.getByRole('button', { name: 'Ruaj', exact: true }).click()
}

test("Common View has one control and applies symbols to all owners by default", async ({ page }, info) => {
  const { tasks, writes } = await fixture(page)
  tasks[1].one_h_marker_comment = 'Second owner comment'
  const dialog = await openGroup(page)
  await expect(dialog.getByRole('button', { name: 'Për të gjithë', exact: true })).toHaveAttribute('aria-pressed', 'true')
  await chooseGroupSymbols(page)
  await dialog.getByRole('button', { name: 'Ruaj për të gjithë', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  expect(writes).toEqual(tasks.map(task => ({ id: task.id, body: { one_h_marker: 'CLIENT_URGENT,M3', one_h_marker_comment: task.one_h_marker_comment } })))
  await expect(page.locator('.week-table-view [data-task-marker-group] button').first().locator('[data-task-marker-symbol]')).toHaveText(['!!!', 'M3'])
  for (const owner of owners) await expect(page.locator(`.week-table-view .week-table-avatar[title="${owner.full_name}"]`)).toBeVisible()
  await page.screenshot({ path: info.outputPath("common-week-symbols.png"), fullPage: true })
})

for (const group of ['blocked', 'personal'] as const) {
  test(`Common View ${group}: individual controls appear only inside the dialog`, async ({ page }) => {
    const { tasks, writes } = await fixture(page, group)
    const dialog = await openGroup(page)
    await dialog.getByRole('button', { name: 'Sipas personit', exact: true }).click()
    for (const taskId of taskIds) await expect(dialog.locator(`[data-task-marker-id="${taskId}"]`)).toBeVisible()
    await chooseSymbols(page, taskIds[1])
    expect(writes[0].id).toBe(taskIds[1])
    expect(tasks[0].one_h_marker).toBeNull()
    await dialog.getByRole('button', { name: 'Mbyll', exact: true }).click()
    const groupButton = page.locator('.week-table-view [data-task-marker-group] button').first()
    await expect(groupButton).toHaveText('⋯⌄')
    await expect(groupButton).toHaveAttribute('title', /First Owner: — · Second Owner: !!! \+ M3/)
  })
}

test('Common View canceling the shared symbol draft writes nothing', async ({ page }) => {
  const { writes } = await fixture(page)
  const dialog = await openGroup(page)
  await chooseGroupSymbols(page)
  await dialog.getByRole('button', { name: 'Anulo', exact: true }).click()
  expect(writes).toHaveLength(0)
})

test("An individual symbol difference shows the colleague's value and requires an explanation", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  tasks[0].one_h_marker = "M2"
  await page.route(`**/api/tasks/${taskIds[1]}/one-h-marker`, async route => {
    if (route.request().method() !== "PATCH" || route.request().postDataJSON().reporting_choice_confirmations) {
      return route.fallback()
    }
    return route.fulfill({ status: 409, json: { detail: {
      code: "TASK_REPORTING_CHOICE_REASON_REQUIRED", key: "test-conflict", field: "marker", label: "!!! + M3",
      task_title: tasks[1].title, person: owners[1].full_name, date: "2026-11-25",
      peers: [{ owner_id: owners[0].id, person: owners[0].full_name, label: "M2" }],
    } } })
  })
  const group = await openGroup(page)
  await group.getByRole("button", { name: "Sipas personit", exact: true }).click()
  await chooseSymbols(page, taskIds[1], false)
  const warning = page.getByRole("dialog", { name: "Simbol tjetër për të njëjtën detyrë" })
  await expect(warning.getByText("First Owner", { exact: true })).toBeVisible()
  await expect(warning.getByText("M2", { exact: true })).toBeVisible()
  await expect(warning.getByRole("button", { name: "Vazhdo dhe ruaj" })).toBeDisabled()
  expect(writes).toHaveLength(0)
  await warning.getByRole("textbox", { name: "Komenti i detyrueshëm" }).fill("Dorëzimi im është në fund të ditës.")
  await warning.getByRole("button", { name: "Vazhdo dhe ruaj" }).click()
  await expect(warning).toHaveCount(0)
  await expect.poll(() => writes.length).toBe(1)
  expect(writes[0].body.reporting_choice_confirmations).toEqual({
    marker: { key: "test-conflict", reason: "Dorëzimi im është në fund të ditës." },
  })
  expect(tasks[0].one_h_marker).toBe("M2")
})

test("My View saves the colleague's slot directly from the conflict popup", async ({ page }) => {
  const { tasks } = await fixture(page)
  tasks[1].one_h_report_slot = "11:50"
  const attempts: Record<string, unknown>[] = []
  await page.route(/\/api\/reports\/daily\?/, route => route.fulfill({ json: {
    system_today: [], system_overdue: [], tasks_today: [{ task: tasks[0] }], tasks_overdue: [],
  } }))
  await page.route(`**/api/tasks/${taskIds[0]}/one-h-report-slot`, async route => {
    const body = route.request().postDataJSON()
    attempts.push(body)
    if (body.one_h_report_slot === "11:00") return route.fulfill({ status: 409, json: { detail: {
      code: "TASK_REPORTING_CHOICE_REASON_REQUIRED", key: "slot-conflict", field: "slot", label: "11:00",
      task_title: tasks[0].title, person: owners[0].full_name, owner_id: owners[0].id, date: "2026-11-30",
      peers: [{ owner_id: owners[1].id, person: owners[1].full_name, label: "11:50", value: "11:50" }],
    } } })
    tasks[0].one_h_report_slot = body.one_h_report_slot
    return route.fulfill({ json: tasks[0] })
  })
  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.goto("/departments/development?view=mine&daily=full")
  const slot = page.locator("table.daily-report-table:visible").getByRole("combobox", { name: "1H report time" }).first()
  await slot.selectOption("11:00")
  const warning = page.getByRole("dialog", { name: "Slot tjetër për të njëjtën detyrë" })
  await expect(warning.getByRole("button", { name: "Vazhdo dhe ruaj" })).toBeDisabled()
  const peerSlot = warning.getByRole("button", { name: "Përdor 11:50 të Second Owner" })
  await peerSlot.focus()
  await page.keyboard.press("Enter")
  await expect(warning).toHaveCount(0)
  await expect(slot).toHaveValue("11:50")
  expect(attempts).toEqual([
    { report_date: "2026-11-30", one_h_report_slot: "11:00" },
    { report_date: "2026-11-30", one_h_report_slot: "11:50" },
  ])
})

test("GA saves a symbol for one assignee without opening the comment dialog", async ({ page }) => {
  const { tasks, writes } = await fixture(page, "oneH", false, "ga@primexeu.com")
  tasks[0].one_h_marker = "M2"
  const group = await openGroup(page)
  await group.getByRole("button", { name: "Sipas personit", exact: true }).click()
  const editor = group.locator(`[data-task-marker-id="${taskIds[1]}"]`)
  await editor.getByRole("button", { name: "Task symbols (maximum 2)", exact: true }).click()
  const picker = page.getByRole("dialog", { name: "Simbolet", exact: true })
  await picker.getByRole("checkbox", { name: "KA", exact: true }).check()
  await picker.getByRole("button", { name: "Ruaj", exact: true }).click()
  await expect.poll(() => writes).toEqual([{
    id: taskIds[1], body: { one_h_marker: "KA", one_h_marker_comment: "Keep this comment" },
  }])
  await expect(page.getByRole("dialog", { name: "Task comment", exact: true })).toHaveCount(0)
  expect(tasks[0].one_h_marker).toBe("M2")
})

test('Common View retries a rejected group change without erasing owner comments', async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  let fail = true
  await page.route('**/api/tasks/group/one-h-markers', async route => {
    if (fail) return route.fulfill({ status: 503, json: { detail: 'Unavailable' } })
    return route.fallback()
  })
  const dialog = await openGroup(page)
  await chooseGroupSymbols(page)
  await dialog.getByRole('button', { name: 'Ruaj për të gjithë', exact: true }).click()
  await expect(dialog.getByRole('alert')).toContainText('Simbolet nuk u ruajtën')
  expect(tasks[0].one_h_marker).toBeNull()
  expect(tasks[1].one_h_marker).toBeNull()
  fail = false
  await dialog.getByRole('button', { name: 'Ruaj për të gjithë', exact: true }).click()
  await expect(dialog).toHaveCount(0)
  expect(writes.filter(write => write.id === taskIds[1])).toHaveLength(1)
  expect(tasks[1].one_h_marker_comment).toBe('Keep this comment')
})

test('Common View personal: a genuinely shared task has one control for its single task ID', async ({ page }) => {
  const { writes } = await fixture(page, 'personal', true)
  await page.goto('/common')
  await page.getByRole('button', { name: /^This Week$/i }).click()
  const weekly = page.locator('.week-table-view')
  await expect(weekly.locator(`[data-task-marker-id="${taskIds[0]}"]`)).toHaveCount(1)
  await expect(weekly.locator(`[data-task-marker-id="${taskIds[1]}"]`)).toHaveCount(0)
  await chooseSymbols(page, taskIds[0])
  expect(writes).toHaveLength(1)
  expect(writes[0].id).toBe(taskIds[0])
})

test("Monthly Planner symbol click does not navigate to Task Details", async ({ page }) => {
  const { writes } = await fixture(page)
  await page.goto('/monthly-planner')
  await chooseSymbols(page, taskIds[0])
  await expect(page).toHaveURL(/\/monthly-planner/)
  expect(writes[0].id).toBe(taskIds[0])
})

test("Open Tasks edits the selected task directly", async ({ page }) => {
  const { writes } = await fixture(page)
  await page.goto('/open-tasks')
  await chooseSymbols(page, taskIds[0])
  expect(writes[0].id).toBe(taskIds[0])
})

test("older list data cannot erase an existing comment when a blank symbol is edited", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  await page.route(/\/api\/tasks\?/, route => route.fulfill({ json: tasks.map(task => {
    const copy: Partial<typeof task> = { ...task }
    delete copy.one_h_marker_comment; delete copy.one_h_marker_by_ga
    return copy
  }) }))
  await page.goto('/open-tasks')
  await chooseSymbols(page, taskIds[0])
  expect(writes[0].body.one_h_marker_comment).toBe('Keep this comment')
})

test("Task Details preserves unsaved title edits while saving symbols", async ({ page }) => {
  const { writes } = await fixture(page)
  await page.goto(`/tasks/${taskIds[0]}`)
  await page.getByLabel('Title', { exact: true }).fill('Shared task with an unsaved draft')
  await chooseSymbols(page, taskIds[0])
  await expect(page.getByLabel('Title', { exact: true })).toHaveValue('Shared task with an unsaved draft')
  expect(writes[0].id).toBe(taskIds[0])
  expect(writes[0].body).not.toHaveProperty('title')
})

test("Task Details requires only a pause comment before sending the update", async ({ page }) => {
  const { writes } = await fixture(page)
  await page.goto(`/tasks/${taskIds[0]}`)
  await page.getByRole("button", { name: "Vendos në pauzë", exact: true }).click()
  await page.getByRole("button", { name: "Save", exact: true }).click()
  const pause = page.getByRole("dialog", { name: "Vendos detyrën në pauzë" })
  const save = pause.getByRole("button", { name: "Ruaj pauzën" })
  await expect(save).toBeDisabled()
  await expect(pause.getByLabel("Arsyeja")).toHaveCount(0)
  await pause.getByLabel("Komenti").fill(" ")
  await expect(save).toBeDisabled()
  await pause.getByLabel("Komenti").fill("Presim dokumentet.")
  expect(writes).toHaveLength(0)
  await save.click()
  await expect.poll(() => writes[0]?.body).toMatchObject({
    pause_days: 1, pause_comment: "Presim dokumentet.",
  })
  expect(writes[0].body).not.toHaveProperty("pause_reason")
})

test("WFC INT saves symbols without changing the confirmation status", async ({ page }) => {
  const { tasks, writes } = await fixture(page)
  Object.assign(tasks[0], { status: 'WAITING_CONFIRMATION', confirmation_assignee_id: owners[0].id })
  await page.goto('/waiting-confirmation-ga')
  await expect(page.getByRole('heading', { name: 'WFC INT', exact: true })).toBeVisible()
  await chooseSymbols(page, taskIds[0])
  expect(writes[0].id).toBe(taskIds[0])
  expect(tasks[0].status).toBe('WAITING_CONFIRMATION')
  await expect(page.locator(`[data-task-marker-id="${taskIds[0]}"]`)).toBeVisible()
})

test("1H preview opens the shared picker from the identified task card", async ({ page }) => {
  const { writes } = await fixture(page)
  await page.goto('/admin/1h-reports')
  await page.getByRole('tab', { name: 'Reports', exact: true }).click()
  await page.getByRole('button', { name: 'Preview fresh report', exact: true }).click()
  await page.frameLocator('iframe[title="Email preview"]').getByRole('button', { name: 'Edit task symbols', exact: true }).first().click()
  const picker = page.getByRole('dialog', { name: 'Simbolet', exact: true })
  await picker.getByRole('checkbox', { name: '!!!', exact: true }).check()
  await picker.getByRole('button', { name: 'Ruaj', exact: true }).click()
  await page.getByRole('dialog', { name: 'Task comment', exact: true }).getByRole('button', { name: 'Save', exact: true }).click()
  await expect.poll(() => writes.length).toBe(1)
  expect(writes[0]).toEqual({ id: taskIds[0], body: { one_h_marker: 'CLIENT_URGENT', one_h_marker_comment: 'Keep this comment' } })
})

for (const report of ['morning-report', 'after-break-report', 'meetings-report']) {
  test(`${report}: live task symbols can be edited without rewriting the saved report`, async ({ page }) => {
    const { writes } = await fixture(page)
    await page.goto(`/${report}`)
    await page.locator("summary").filter({ hasText: "Menaxhimi i raportit dhe email-it" }).click()
    await page.getByRole('button', { name: 'Simbolet e detyrave', exact: true }).click()
    await chooseSymbols(page, taskIds[0])
    expect(writes[0].id).toBe(taskIds[0])
    await expect(page.getByText(/Më pas rifresko raportin/)).toBeVisible()
  })
}

async function pxJavCommentFixture(page: Page) {
  await fixture(page)
  const now = new Date().toISOString()
  const note = {
    id: "11111111-1111-4111-8111-111111111111",
    content: "PX JAV comment test",
    comment: "Old search phrase",
    note_type: "GA",
    status: "OPEN",
    created_by: owners[0].id,
    department_id: department.id,
    created_at: now,
    updated_at: now,
    is_converted_to_task: false,
    attachments: [],
  }
  const writes: unknown[] = []
  await page.route(/\/api\/plan-notes(\?|$)/, route => route.fulfill({ json: [note] }))
  await page.route(`**/api/plan-notes/${note.id}`, async route => {
    const body = route.request().postDataJSON()
    writes.push(body)
    if (writes.length === 1) {
      return route.fulfill({ status: 500, json: { detail: "Comment save failed" } })
    }
    Object.assign(note, body)
    return route.fulfill({ json: note })
  })
  return { note, writes }
}

test("PX JAV saves an edited task heading to its source and places the task in Short", async ({ page }) => {
  const { note, writes } = await pxJavCommentFixture(page)
  const originalContent = "Original heading\n[[done]]Keep this step[[/done]]"
  const expectedContent = "New heading\n[[done]]Keep this step[[/done]]"
  note.content = originalContent
  Object.assign(note, { planning_brief: { kush_user_ids: [owners[0].id] } })
  const week = "2027-01-04"
  await page.route("**/api/tasks", (route) => {
    if (route.request().method() !== "POST") return route.fallback()
    const body = route.request().postDataJSON()
    note.content = body.plan_note_edit.content
    note.is_converted_to_task = true
    return route.fulfill({ json: { ...body, title: note.content, id: taskIds[0] } })
  })
  await page.goto("/next-week-plan")
  await page.getByRole("combobox").filter({ hasText: "All Tasks/Notes" }).click()
  await page.getByRole("option", { name: "Notes", exact: true }).click()
  await page.getByRole("button", { name: "Create Task", exact: true }).click()

  const dialog = page.getByRole("dialog", { name: "Create Task from Note" })
  const title = dialog.getByRole("textbox", { name: "Title", exact: true })
  await expect(title).toHaveValue("Original heading\nKeep this step")
  await title.fill("New heading")
  await expect(dialog.getByRole("checkbox", { name: "Përfshije në planin Short" })).toBeChecked()
  await dialog.getByLabel("Java", { exact: true }).fill(week)
  await dialog.getByRole("combobox", { name: "Nga", exact: true }).selectOption("2027-01-05-pm")
  await dialog.getByRole("combobox", { name: "Deri më", exact: true }).selectOption("2027-01-07-am")
  const creation = page.waitForRequest((request) => request.method() === "POST" && request.url().endsWith("/api/tasks"))
  await dialog.getByRole("button", { name: "Create task", exact: true }).click()

  expect((await creation).postDataJSON()).toMatchObject({
    plan_note_origin_id: note.id,
    plan_note_edit: { expected_content: originalContent, content: expectedContent },
    one_h_marker: null,
    weekly_planner_short_week: week,
    weekly_planner_short_interval: {
      day: "2027-01-05", period: "pm", through: { day: "2027-01-07", period: "am" },
    },
  })
  await expect(page.getByRole("row").filter({ hasText: "New heading" }).getByText("Task Created")).toBeVisible()
  expect(writes).toEqual([])
})

test("PX JAV keeps a comment draft editable under search and after a failed save", async ({ page }) => {
  const { note, writes } = await pxJavCommentFixture(page)
  await page.goto("/next-week-plan")
  const search = page.getByRole("textbox", { name: "Search notes" })
  const comment = page.getByRole("textbox", { name: "Koment", exact: true })
  await search.fill(note.comment)
  await expect(comment).toHaveValue(note.comment)
  await comment.fill("New draft")
  await comment.press("End")
  await comment.press("Enter")
  await comment.pressSequentially("Second line")
  const updatedComment = "New draft\nSecond line"
  await expect(comment).toHaveValue(updatedComment)
  expect(writes).toEqual([])

  await search.click()
  await expect(page.getByText("Comment save failed", { exact: true })).toBeVisible()
  await expect(comment).toHaveValue(updatedComment)
  expect(writes).toEqual([{ comment: updatedComment }])

  await comment.focus()
  await comment.press("Control+Enter")
  await expect(comment).toHaveCount(0)
  expect(writes).toEqual([{ comment: updatedComment }, { comment: updatedComment }])
  await search.fill(updatedComment.split("\n")[1])
  await expect(comment).toHaveValue(updatedComment)
})

test("Weekly Planner Short agenda shows planned tasks before their Start Date", async ({ page }) => {
  await fixture(page)
  await page.clock.setFixedTime(new Date("2026-12-15T22:59:00Z"))
  const week = "2026-12-14"
  const projectId = "77777777-7777-4777-8777-777777777777"
  const deferredStart = "2026-12-15T23:00:00Z"
  await page.route(`**/api/weekly-planner-short/${week}`, route => route.fulfill({
    json: { questions: Array.from({ length: 18 }, (_, index) => `Point ${index + 1}`), points: [], comments: [], department_confirmations: {} },
  }))
  await page.route("**/api/common-view?**", route => route.fulfill({ json: {
    guardrails: { truncated: {} },
    items: { priority: [{ id: `priority:${projectId}:${week}`, project: "Projekt prove", date: week }], personal: [
      { task_id: taskIds[0], title: "Detyrë për sot", date: week, start_date: week,
        is_personal_task: false, status: "WAITING_CONFIRMATION", confirmation_owner: "KA" },
      { task_id: taskIds[1], title: "Detyrë e shtyrë", date: "2026-12-16", start_date: deferredStart,
        is_personal_task: false, status: "WAITING_CONFIRMATION", confirmation_owner: "KA" },
    ] },
  } }))
  await page.route(`**/api/tasks?project_id=${projectId}&include_done=false`, route => route.fulfill({ json: [
    { id: taskIds[0], title: "Punë projekti e nisur", start_date: week },
    { id: taskIds[1], title: "Punë projekti e shtyrë", start_date: deferredStart },
  ] }))

  await page.goto(`/weekly-planner-short?tab=agenda&week=${week}`)
  const point = page.getByRole("row").filter({ has: page.getByText("Point 18", { exact: true }) })
  await expect(point.getByRole("link", { name: "Detyrë për sot" })).toBeVisible()
  await expect(point.getByRole("link", { name: "Detyrë e shtyrë" })).toBeVisible()

  await page.getByRole("button", { name: "Projekt prove", exact: true }).click()
  const project = page.getByRole("dialog", { name: "Projekt prove" })
  await expect(project.getByRole("link", { name: "Punë projekti e nisur" })).toBeVisible()
  await expect(project.getByRole("link", { name: "Punë projekti e shtyrë" })).toBeVisible()
})

test("Weekly Planner Short agenda uses the selected workweek for Start Date", async ({ page }) => {
  await fixture(page)
  await page.clock.setFixedTime(new Date("2026-12-18T10:00:00Z"))
  const week = "2026-12-28"
  const projectId = "77777777-7777-4777-8777-777777777777"
  const tasks = [
    { id: taskIds[0], title: "Detyrë e së premtes", start_date: "2027-01-01T12:00:00Z" },
    { id: taskIds[1], title: "Detyrë pas javës", start_date: "2027-01-01T23:00:00Z" },
  ]
  await page.route(`**/api/weekly-planner-short/${week}`, route => route.fulfill({
    json: { questions: Array.from({ length: 18 }, (_, index) => `Point ${index + 1}`), points: [], comments: [], department_confirmations: {} },
  }))
  await page.route("**/api/common-view?**", route => route.fulfill({ json: {
    guardrails: { truncated: {} },
    items: { priority: [{ id: `priority:${projectId}:${week}`, project: "Projekt prove", date: week }],
      personal: tasks.map(({ id, title, start_date }) => ({ task_id: id, title, start_date, date: week,
        is_personal_task: false, status: "WAITING_CONFIRMATION", confirmation_owner: "KA" })),
    },
  } }))
  await page.route(`**/api/tasks?project_id=${projectId}&include_done=false`, route => route.fulfill({ json: tasks }))

  await page.goto(`/weekly-planner-short?tab=agenda&week=${week}`)
  const point = page.getByRole("row").filter({ has: page.getByText("Point 18", { exact: true }) })
  await expect(point.getByRole("link", { name: tasks[0].title })).toBeVisible()
  await expect(point.getByRole("link", { name: tasks[1].title })).toHaveCount(0)
  await page.getByRole("button", { name: "Projekt prove", exact: true }).click()
  const project = page.getByRole("dialog", { name: "Projekt prove" })
  await expect(project.getByRole("link", { name: tasks[0].title })).toBeVisible()
  await expect(project.getByRole("link", { name: tasks[1].title })).toHaveCount(0)
})

test("Weekly Planner Short point 8 keeps the comment after a failed save", async ({ page }) => {
  const { note, writes } = await pxJavCommentFixture(page)
  const week = "2026-12-14"
  await page.route(`**/api/weekly-planner-short/${week}`, route => route.fulfill({
    json: { questions: Array.from({ length: 18 }, (_, index) => `Point ${index + 1}`), points: [], comments: [], department_confirmations: {} },
  }))
  await page.route("**/api/tasks/by-ga-notes/summary", route => route.fulfill({ json: [] }))

  await page.goto(`/weekly-planner-short?tab=agenda&week=${week}`)
  const finding = page.getByRole("button", { name: note.content, exact: true })
  await finding.click()
  const comment = page.getByRole("textbox", { name: "Koment PX JAV", exact: true })
  await expect(comment).toHaveValue(note.comment)
  const updatedComment = "Updated from point 8"
  await comment.fill(updatedComment)
  expect(writes).toEqual([])

  await comment.blur()
  await expect(page.getByText(/Shënimi nuk u ruajt/)).toBeVisible()
  await expect(comment).toBeEnabled()
  await expect(comment).toHaveValue(updatedComment)

  await comment.focus()
  await comment.blur()
  await expect.poll(() => writes.length).toBe(2)
  await expect(comment).toBeEnabled()
  expect(writes).toEqual([{ comment: updatedComment }, { comment: updatedComment }])
  await finding.click()
  await finding.click()
  await expect(comment).toHaveValue(updatedComment)
})

test("PX Notes Create Task saves an edited email heading with the original note body", async ({ page }) => {
  await fixture(page)
  const note = {
    id: "11111111-1111-4111-8111-111111111111",
    content: "EM INFO PX: 08:00 OLD TITLE\n[[done]]1. Existing point[[/done]]",
    note_type: "GA", status: "OPEN", created_by: owners[0].id,
    created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
    is_converted_to_task: false, attachments: [],
  }
  const oldContent = note.content
  await page.route(/\/api\/ga-notes(\?|$)/, route => route.fulfill({ json: [note] }))
  await page.route(`**/api/ga-notes/${note.id}`, route => route.fulfill({ json: note }))
  await page.route("**/api/tasks", route => {
    if (route.request().method() !== "POST") return route.fallback()
    const body = route.request().postDataJSON()
    note.content = body.ga_note_edit?.content ?? note.content
    note.is_converted_to_task = true
    return route.fulfill({ json: { ...body, id: taskIds[0] } })
  })
  await page.goto("/ga-ka-notes")
  const row = page.getByRole("row").filter({ hasText: "OLD TITLE" })
  await row.getByRole("button", { name: "Create Task", exact: true }).first().click()
  const dialog = page.getByRole("dialog", { name: "Create Task from Note" })
  await dialog.locator("textarea").first().fill("NEW TITLE")
  await dialog.getByText("Add assignee", { exact: true }).click()
  await page.getByRole("option", { name: /First Owner/ }).click()
  const creation = page.waitForRequest(request => request.method() === "POST" && request.url().endsWith("/api/tasks"))
  await dialog.getByRole("button", { name: "Create task", exact: true }).click()
  expect((await creation).postDataJSON()).toMatchObject({
    ga_note_origin_id: note.id,
    ga_note_edit: { expected_content: oldContent, content: oldContent.replace("OLD TITLE", "NEW TITLE") },
  })
  await expect(page.getByRole("row").filter({ hasText: "NEW TITLE" })).toBeVisible()
})

test("PX Notes keeps pause controls and full dates visible for each assignee", async ({ page }) => {
  const { tasks } = await fixture(page)
  const note = {
    id: "11111111-1111-4111-8111-111111111111", content: "Scheduled note for two people",
    note_type: "GA", status: "OPEN", created_by: owners[0].id, department_id: department.id,
    created_at: "2026-11-30T08:00:00Z", updated_at: "2026-11-30T08:00:00Z",
    is_converted_to_task: true, attachments: [],
  }
  const linked = tasks.map(task => ({ ...task, ga_note_origin_id: note.id }))
  await page.route("**/api/tasks/by-ga-notes/summary", route => route.fulfill({ json: linked }))
  await page.route(/\/api\/ga-notes(\?|$)/, route => route.fulfill({ json: [note] }))
  await page.route(`**/api/ga-notes/${note.id}`, route => route.fulfill({ json: note }))
  await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
  await page.setViewportSize({ width: 1752, height: 930 })
  await page.goto("/ga-ka-notes")
  await page.getByRole("row").filter({ hasText: note.content }).getByRole("button", { name: "Edit", exact: true }).first().click()
  const editor = page.getByRole("dialog", { name: "Edit Note" })
  const firstPerson = editor.getByRole("group", { name: "Task for First Owner" })
  const secondPerson = editor.getByRole("group", { name: "Task for Second Owner" })
  const firstPause = firstPerson.getByRole("button", { name: "Vendos në pauzë" })
  const checkDates = async (person: typeof firstPerson, labels: string[]) => {
    for (const label of labels) {
      const input = person.getByRole("textbox", { name: label, exact: true })
      await expect(input).toHaveValue(/^\d{2}\/\d{2}\/\d{4}$/)
      expect(await input.evaluate((field: HTMLInputElement) => {
        const style = getComputedStyle(field)
        const measure = document.createElement("canvas").getContext("2d")!
        measure.font = `${style.fontSize} ${style.fontFamily}`
        const available = field.clientWidth - parseFloat(style.paddingLeft) - parseFloat(style.paddingRight)
        return available >= measure.measureText(field.value).width
      })).toBe(true)
    }
  }
  for (const width of [1752, 390]) {
    await page.setViewportSize({ width, height: 930 })
    for (const person of [firstPerson, secondPerson]) {
      await checkDates(person, ["Start date", "Due date"])
      const due = await person.getByRole("textbox", { name: "Due date" }).boundingBox()
      const pause = await person.getByRole("button", { name: "Vendos në pauzë" }).boundingBox()
      expect(pause!.y).toBeGreaterThanOrEqual(due!.y + due!.height)
    }
  }
  await firstPause.click()
  await checkDates(firstPerson, ["Nga", "Deri"])
  await expect(secondPerson.getByRole("button", { name: "Vendos në pauzë" })).toBeVisible()
})

for (const source of ["ga-notes", "plan-notes"]) {
  test(`${source}: Edit Note strikes and reopens task-only Claude points`, async ({ page }) => {
    const { tasks } = await fixture(page)
    const note = {
      id: "11111111-1111-4111-8111-111111111111", content: "NLP ORDERS KO\n1. Existing point",
      note_type: "GA", status: "OPEN", created_by: owners[0].id, department_id: department.id,
      created_at: "2026-11-30T08:00:00Z", updated_at: "2026-11-30T08:00:00Z",
      is_converted_to_task: true, attachments: [],
    }
    const points = ["Kontrolloni tetë listat", "Plotësoni listën e gabimeve"]
      .map(point => `[[added]]Shtuar nga Claude · ${point}[[/added]]`)
    const linked = tasks.map(task => ({
      ...task, claude_task_notes: points,
      ga_note_origin_id: source === "ga-notes" ? note.id : null,
      plan_note_origin_id: source === "plan-notes" ? note.id : null,
    }))
    await page.route("**/api/tasks/by-ga-notes/summary", route => route.fulfill({ json: linked }))
    await page.route(new RegExp(`/api/${source}(\\?|$)`), route => route.fulfill({ json: [note] }))
    for (const suffix of ["", "/task-bundle"]) {
      await page.route(`**/api/${source}/${note.id}${suffix}`, route => {
        if (route.request().method() === "PATCH") note.content = route.request().postDataJSON().content
        return route.fulfill({ json: suffix ? { note } : note })
      })
    }
    await page.clock.setFixedTime(new Date("2026-11-30T10:00:00+01:00"))
    await page.goto(source === "ga-notes" ? "/ga-ka-notes" : "/next-week-plan")
    const row = page.getByRole("row").filter({ hasText: "NLP ORDERS KO" })
    const editor = page.getByRole("dialog", { name: "Edit Note" })
    const textarea = editor.locator("textarea").first()
    const strike = editor.getByRole("button", { name: /Mark \/ undo selected done|Strike \/ Undo/ })
    const save = editor.getByRole("button", { name: "Save changes", exact: true }).filter({ visible: true })
    const open = () => row.getByRole("button", { name: "Edit", exact: true }).first().click()
    const selectFirstPoint = () => textarea.evaluate((element: HTMLTextAreaElement) => {
      const line = "Shtuar nga Claude · Kontrolloni tetë listat"
      const start = element.value.indexOf(line)
      element.focus()
      element.setSelectionRange(start, start + line.length)
    })
    await open()
    await expect(textarea).toHaveValue(/Kontrolloni tetë listat\nShtuar nga Claude · Plotësoni listën e gabimeve$/)
    await selectFirstPoint()
    await strike.click()
    await expect(editor.locator(".line-through").filter({ hasText: "Kontrolloni tetë listat" })).toBeVisible()
    await save.click()
    await expect(editor).toBeHidden()
    expect(note.content.match(/Kontrolloni tetë listat/g)).toHaveLength(1)
    expect(note.content).toContain("[[done]][[added]]Shtuar nga Claude · Kontrolloni tetë listat")
    await open()
    await expect(textarea).toHaveValue(/Kontrolloni tetë listat[^\n]*\nShtuar nga Claude · Plotësoni listën e gabimeve$/)
    await selectFirstPoint()
    await strike.click()
    await save.click()
    await expect(editor).toBeHidden()
    expect(note.content).not.toContain("[[done]]")
    expect(note.content.match(/Kontrolloni tetë listat/g)).toHaveLength(1)
  })
}

for (const source of ['ga-notes', 'plan-notes']) {
  test(`${source}: an unconverted Note ${source === 'ga-notes' ? 'shows read-only symbols in PX Notes' : 'edits its own symbol without changing task copies'}`, async ({ page }) => {
    const { writes } = await fixture(page)
    const note = { id: '11111111-1111-4111-8111-111111111111', content: 'Unconverted direct Note',
      note_type: 'GA', status: 'OPEN', created_by: owners[0].id, department_id: department.id,
      created_at: new Date().toISOString(), updated_at: new Date().toISOString(),
      is_converted_to_task: false, one_h_marker: null, one_h_marker_comment: 'Keep this comment', attachments: [] }
    const noteWrites: Record<string, unknown>[] = []
    await page.route(/\/api\/(ga-notes|plan-notes)(\?|\/|$)/, async route => {
      const path = new URL(route.request().url()).pathname
      if (path === `/api/${source}/${note.id}` && route.request().method() === 'PATCH') {
        const body = route.request().postDataJSON(); noteWrites.push(body); Object.assign(note, body)
        return route.fulfill({ json: note })
      }
      return route.fulfill({ json: path === `/api/${source}` ? [note] : [] })
    })
    await test.step('Open the Note list', async () => {
      await page.goto(source === 'plan-notes' ? '/next-week-plan' : '/ga-ka-notes')
    })
    if (source === 'ga-notes') {
      const row = page.getByRole('row').filter({ hasText: note.content })
      await expect(row).toBeVisible()
      await expect(row.locator('[data-task-marker-id]')).toHaveCount(0)
      await expect(row.getByRole('button', { name: 'Task symbols (maximum 2)', exact: true })).toHaveCount(0)
      expect(noteWrites).toHaveLength(0)
      expect(writes).toHaveLength(0)
      return
    }
    await test.step('Save the Note symbols and comment', async () => {
      await chooseSymbols(page, note.id)
    })
    expect(noteWrites).toEqual([{ one_h_marker: 'CLIENT_URGENT,M3', one_h_marker_comment: 'Keep this comment' }])
    expect(writes).toHaveLength(0)
  })
}
