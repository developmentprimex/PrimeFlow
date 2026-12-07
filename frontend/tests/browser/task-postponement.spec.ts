import { test, expect, type Page } from "@playwright/test"
import { currentTaskPauseDay, formatTaskPauseRange, shiftTaskPauseDay, type TaskPauseRange } from "../../src/lib/task-pause"

const taskId = "11111111-1111-4111-8111-111111111111"
const owner = "22222222-2222-4222-8222-222222222222"
const department = "33333333-3333-4333-8333-333333333333"
const user = { id: owner, full_name: "Test owner", email: "owner@example.com", role: "STAFF", is_active: true, department_id: department }
const day = (offset = 0) => new Date(Date.now() + offset * 86400000).toISOString().slice(0, 10)
const inputDay = (offset: number) => day(offset).split("-").reverse().join("/")

async function shell(page: Page, initialStatus = "TODO") {
  let task = { id: taskId, title: "DT: Test postponement", status: initialStatus, priority: "NORMAL", created_at: `${day()}T08:00:00Z`,
    start_date: `${day()}T10:00:00Z`, due_date: `${day(14)}T10:00:00Z`, system_template_origin_id: taskId,
    assigned_to: owner, assignees: [user], is_active: true, department_id: department }
  const writes: Record<string, unknown>[] = []
  await page.addInitScript(({ user }) => {
    localStorage.setItem("primex_access_token", "test-only-browser-token")
    localStorage.setItem("primex_user", JSON.stringify(user))
  }, { user })
  await page.route("http://127.0.0.1:8013/api/**", async route => {
    const request = route.request(), path = new URL(request.url()).pathname
    if (path === "/api/auth/me") return route.fulfill({ json: user })
    if (path === "/api/users" || path === "/api/users/lookup") return route.fulfill({ json: [user] })
    if (path === "/api/departments") return route.fulfill({ json: [{ id: department, name: "Development", code: "DEV" }] })
    if (path === "/api/system-tasks/templates") return route.fulfill({ json: [{ id: taskId, title: task.title, frequency: "DAILY" }] })
    if (path === "/api/tasks") return route.fulfill({ json: [task] })
    if (path === `/api/tasks/${taskId}` && request.method() === "PATCH") {
      const body = request.postDataJSON()
      writes.push(body)
      const movesDateForward = ["start_date", "due_date"].some(field =>
        body[field]?.slice(0, 10) > task[field as "due_date"].slice(0, 10),
      )
      const explained = ["PV", "WEEKLY_PLANNING"].includes(body.postponement_reason_code)
        || (body.postponement_reason_code && body.postponement_comment?.trim())
      if (movesDateForward && !explained) {
        return route.fulfill({ status: 409, json: { detail: { code: "TASK_POSTPONEMENT_EXPLANATION_REQUIRED",
          task_id: taskId, task_title: task.title, changes: ["start_date", "due_date"].flatMap(field =>
            body[field]?.slice(0, 10) > task[field as "due_date"].slice(0, 10)
              ? [{ field, from: task[field as "due_date"].slice(0, 10), to: body[field].slice(0, 10) }] : []) } } })
      }
      task = { ...task, ...body }
      return route.fulfill({ json: task })
    }
    return route.fulfill({ json: path.includes("count") ? { count: 0 } : [] })
  })
  await page.goto("/system-task-instances")
  await page.getByRole("button", { name: "Edit", exact: true }).click()
  await expect(page.getByRole("dialog", { name: "Edit task" })).toBeVisible()
  return { writes }
}

test("a task can be stopped, reloaded, and resumed without moving its dates", async ({ page }) => {
  const { writes } = await shell(page, "IN_PROGRESS")
  const edit = page.getByRole("dialog", { name: "Edit task" })
  await edit.getByRole("combobox").filter({ hasText: "In progress" }).click()
  await page.getByRole("option", { name: "Stopped", exact: true }).click()
  await edit.getByRole("button", { name: "Save changes" }).click()
  await expect(edit).toHaveCount(0)

  await page.reload()
  await expect(page.getByText("Stopped", { exact: true })).toBeVisible()
  await page.getByRole("button", { name: "Edit", exact: true }).click()
  await edit.getByRole("combobox").filter({ hasText: "Stopped" }).click()
  await page.getByRole("option", { name: "In progress", exact: true }).click()
  await edit.getByRole("button", { name: "Save changes" }).click()
  await expect(edit).toHaveCount(0)

  expect(writes.map(write => write.status)).toEqual(["PAUSED", "IN_PROGRESS"])
  for (const write of writes) {
    if (write.start_date) expect(String(write.start_date).slice(0, 10)).toBe(day())
    if (write.due_date) expect(String(write.due_date).slice(0, 10)).toBe(day(14))
  }
})

for (const movement of ["start", "due", "both"]) {
  test(`${movement} postponement cannot save until both explanation fields are filled`, async ({ page }) => {
    const { writes } = await shell(page)
    if (movement !== "due") await page.getByLabel("Start date", { exact: true }).fill(inputDay(7))
    if (movement !== "start") await page.getByLabel("Due date", { exact: true }).fill(inputDay(21))
    await page.getByRole("button", { name: "Save changes" }).click()
    const dialog = page.getByRole("dialog", { name: "Arsyeja e shtyrjes" })
    await expect(dialog).toBeVisible()
    const save = dialog.getByRole("button", { name: "Ruaj shtyrjen" })
    await expect(save).toBeDisabled()
    await dialog.getByLabel("Arsyeja *", { exact: true }).selectOption("MISSING_INFORMATION")
    await expect(save).toBeDisabled()
    await dialog.getByLabel("Komenti *", { exact: true }).fill("   ")
    await expect(save).toBeDisabled()
    expect(writes).toHaveLength(1)
    await dialog.getByLabel("Komenti *", { exact: true }).fill("  Presim përgjigjjen e klientit.  ")
    await save.click()
    await expect(dialog).toHaveCount(0)
    await expect(page.getByRole("dialog", { name: "Edit task" })).toHaveCount(0)
    expect(writes).toHaveLength(2)
    expect(writes[1]).toMatchObject({ postponement_reason_code: "MISSING_INFORMATION", postponement_comment: "Presim përgjigjjen e klientit." })
    expect(writes[1].start_date).toBe(writes[0].start_date)
    expect(writes[1].due_date).toBe(writes[0].due_date)
  })
}

test("PV allows saving a postponement with a blank comment", async ({ page }) => {
  const { writes } = await shell(page)
  await page.getByLabel("Due date", { exact: true }).fill(inputDay(21))
  await page.getByRole("button", { name: "Save changes" }).click()
  const dialog = page.getByRole("dialog", { name: "Arsyeja e shtyrjes" })
  await dialog.getByLabel("Arsyeja *", { exact: true }).selectOption("PV")
  await expect(dialog.getByLabel("Komenti (opsional)", { exact: true })).toHaveValue("")
  await dialog.getByRole("button", { name: "Ruaj shtyrjen" }).click()
  await expect(page.getByRole("dialog", { name: "Edit task" })).toHaveCount(0)
  expect(writes[1]).toMatchObject({ postponement_reason_code: "PV", postponement_comment: "" })
})

test("weekly planning saves a postponement without asking for a comment", async ({ page }) => {
  const { writes } = await shell(page)
  await page.getByLabel("Due date", { exact: true }).fill(inputDay(21))
  await page.getByRole("button", { name: "Save changes" }).click()
  const dialog = page.getByRole("dialog", { name: "Arsyeja e shtyrjes" })
  await dialog.getByLabel("Arsyeja *", { exact: true }).selectOption({ label: "Planifikim javor" })
  await expect(dialog.getByRole("textbox")).toHaveCount(0)
  await dialog.getByRole("button", { name: "Ruaj shtyrjen" }).click()
  await expect(page.getByRole("dialog", { name: "Edit task" })).toHaveCount(0)
  expect(writes[1]).toMatchObject({ postponement_reason_code: "WEEKLY_PLANNING", postponement_comment: "" })
})

test("canceling the explanation keeps the edit form and does not retry the date write", async ({ page }) => {
  const { writes } = await shell(page)
  await page.getByLabel("Due date", { exact: true }).fill(inputDay(21))
  await page.getByRole("button", { name: "Save changes" }).click()
  const dialog = page.getByRole("dialog", { name: "Arsyeja e shtyrjes" })
  await expect(dialog).toBeVisible()
  await dialog.getByRole("button", { name: "Anulo" }).click()
  await expect(dialog).toHaveCount(0)
  await expect(page.getByRole("dialog", { name: "Edit task" })).toBeVisible()
  await expect(page.getByRole("button", { name: "Save changes" })).toBeEnabled()
  expect(writes).toHaveLength(1)
})

for (const source of ["ga-notes", "plan-notes"]) {
  async function openNote(page: Page, pause?: TaskPauseRange) {
    const noteId = "44444444-4444-4444-8444-444444444444"
    let note = { id: noteId, content: "EF: Notes postponement test", created_at: `${day()}T08:00:00Z`, updated_at: `${day()}T08:00:00Z`,
      created_by: owner, department_id: department, project_id: null, status: "OPEN", note_type: "GENERAL", priority: "NORMAL",
      is_converted_to_task: true, is_discussed: false, attachments: [], one_h_marker: null }
    let task = { id: taskId, title: note.content, description: "Task description", status: "IN_PROGRESS", priority: "NORMAL", progress_percentage: 50,
      assigned_to: owner, assignees: [user], is_active: true, department_id: department, created_at: note.created_at,
      start_date: `${day()}T10:00:00Z`, due_date: `${day(14)}T10:00:00Z`,
      ga_note_origin_id: source === "ga-notes" ? noteId : null, plan_note_origin_id: source === "plan-notes" ? noteId : null,
      pause_periods: pause ? [pause] : [] }
    const writes: Record<string, unknown>[] = []
    await page.addInitScript(({ user }) => {
      localStorage.setItem("primex_access_token", "test-only-browser-token")
      localStorage.setItem("primex_user", JSON.stringify(user))
    }, { user })
    await page.route("http://127.0.0.1:8013/api/**", async route => {
      const request = route.request(), path = new URL(request.url()).pathname
      if (path.includes("marker-comments")) return route.fulfill({ json: { items: [], unread_count: 0 } })
      if (path === "/api/auth/me") return route.fulfill({ json: user })
      if (path === "/api/users" || path === "/api/users/lookup") return route.fulfill({ json: [user] })
      if (path === "/api/departments") return route.fulfill({ json: [{ id: department, name: "Development", code: "DEV" }] })
      if (path === "/api/ga-notes" || path === "/api/plan-notes") return route.fulfill({ json: path === `/api/${source}` ? [note] : [] })
      if (path === `/api/${source}/${noteId}`) return route.fulfill({ json: note })
      if (path === "/api/tasks/by-ga-notes/summary") {
        const body = request.postDataJSON()
        const ids = source === "ga-notes" ? body.ga_note_origin_ids : body.plan_note_origin_ids
        return route.fulfill({ json: ids?.includes(noteId) ? [task] : [] })
      }
      if (path === `/api/${source}/${noteId}/task-bundle`) {
        const body = request.postDataJSON()
        writes.push(body)
        if (pause) {
          const state = body.assignee_states?.[0]
          if (!state?.pause_comment) return route.fulfill({ status: 422, json: { detail: "Missing pause comment" } })
          const today = currentTaskPauseDay()
          if (state.pause_from < today) return route.fulfill({ status: 422, json: { detail: "Pause starts in the past" } })
          const yesterday = shiftTaskPauseDay(today, -1)
          task.pause_periods = [
            ...task.pause_periods.filter(range => range.from < today).map(range => ({
              ...range, until: range.until < today ? range.until : yesterday,
            })),
            { from: state.pause_from, until: shiftTaskPauseDay(state.pause_from, state.pause_days - 1) },
          ]
          return route.fulfill({ json: { note, active_task_ids: [taskId], assignee_ids: [owner] } })
        }
        if (!body.postponement_explanations?.[taskId]?.postponement_comment) return route.fulfill({ status: 409, json: {
          detail: { code: "TASK_POSTPONEMENT_EXPLANATION_REQUIRED", postponements: [{ task_id: taskId, task_title: task.title,
            assignee_name: user.full_name, changes: [{ field: "due_date", from: day(14), to: day(21) }] }] },
        } })
        task = { ...task, ...body.assignee_states[0] }
        note = { ...note, content: body.content }
        return route.fulfill({ json: { note, active_task_ids: [taskId], assignee_ids: [owner] } })
      }
      return route.fulfill({ json: path.includes("count") ? { count: 0 } : [] })
    })
    await page.goto("/ga-ka-notes")
    const row = page.getByRole("row").filter({ hasText: note.content }).last()
    const open = () => row.getByRole("cell", { name: "Edit", exact: true }).getByRole("button", { name: "Edit", exact: true }).click()
    await open()
    const edit = page.getByRole("dialog", { name: "Edit Note" })
    await expect(edit).toBeVisible()
    return { edit, open, writes }
  }

  test(`${source}: editing the task dates from Notes opens the mandatory explanation dialog`, async ({ page }) => {
    const { edit, writes } = await openNote(page)
    const dates = edit.locator('input[placeholder="dd/mm/yyyy"]')
    await dates.nth(1).fill(inputDay(21))
    await edit.getByRole("button", { name: "Save changes", exact: true }).click()
    const dialog = page.getByRole("dialog", { name: "Arsyeja e shtyrjes" })
    await expect(dialog).toBeVisible()
    await expect(dialog.getByText(user.full_name, { exact: false })).toBeVisible()
    await expect(dialog.getByRole("button", { name: "Ruaj shtyrjen" })).toBeDisabled()
    await dialog.getByLabel("Arsyeja *", { exact: true }).selectOption("WAITING_CLIENT")
    await dialog.getByLabel("Komenti *", { exact: true }).fill("Presim përgjigjjen nga Notes.")
    await dialog.getByRole("button", { name: "Ruaj shtyrjen" }).click()
    await expect(dialog).toHaveCount(0)
    await expect(edit).toHaveCount(0)
    expect(writes).toHaveLength(2)
    expect(writes[1].postponement_explanations).toEqual({ [taskId]: {
      postponement_reason_code: "WAITING_CLIENT", postponement_comment: "Presim përgjigjjen nga Notes.",
    } })
  })

  for (const { label, start, end } of [
    { label: "starts today", start: 0, end: 2 },
    { label: "already started", start: -1, end: 3 },
    { label: "starts in the future", start: 2, end: 6 },
  ]) {
    test(`${source}: Edit Note keeps both dates when a pause ${label}`, async ({ page }) => {
      const today = currentTaskPauseDay()
      const from = shiftTaskPauseDay(today, start)
      const previousUntil = shiftTaskPauseDay(today, Math.max(0, start))
      const until = shiftTaskPauseDay(today, end)
      const { edit, open, writes } = await openNote(page, { from, until: previousUntil })
      const startField = edit.getByLabel("Nga", { exact: true })
      const endField = edit.getByLabel("Deri", { exact: true })
      const displayDate = (date: string) => date.split("-").reverse().join("/")
      await edit.getByRole("button", { name: "Ndrysho datat" }).click()
      await expect(startField).toHaveValue(displayDate(from))
      await endField.fill(displayDate(until))
      await edit.getByRole("button", { name: "Save changes", exact: true }).click()
      const comment = page.getByRole("dialog", { name: "Vendos detyrën në pauzë" })
      await comment.getByLabel("Komenti", { exact: true }).fill("Kontrolli i pauzës")
      await comment.getByRole("button", { name: "Ruaj pauzën" }).click()
      await expect(edit).toHaveCount(0)
      expect(writes).toHaveLength(1)
      const effectiveStart = Math.max(0, start)
      expect(writes[0].assignee_states).toMatchObject([{
        pause_from: shiftTaskPauseDay(today, effectiveStart), pause_days: end - effectiveStart + 1,
        pause_comment: "Kontrolli i pauzës",
      }])
      await open()
      await expect(edit.getByText(formatTaskPauseRange({ from, until }), { exact: true })).toBeVisible()
      await edit.getByRole("button", { name: "Ndrysho datat" }).click()
      await expect(startField).toHaveValue(displayDate(from))
      await expect(endField).toHaveValue(displayDate(until))
    })
  }
}
