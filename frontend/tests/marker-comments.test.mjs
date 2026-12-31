import assert from "node:assert/strict"
import { readFileSync } from "node:fs"
import { createRequire } from "node:module"
import { test } from "node:test"
import vm from "node:vm"
import React from "react"
import { renderToStaticMarkup } from "react-dom/server"
import ts from "typescript"

const require = createRequire(import.meta.url)
let context
let pathname = "/common"
let searchParams = ""
let teamItems = []
let teamProgress = null
let myView = false
const item = {
  id: "receipt", task_id: "task", task_ids: ["task", "copy"], revision: "revision",
  title: "Task title", marker: "QUESTION", symbol: "?", comment: "Review with KA",
  author_id: "author", author_name: "Comment author", comment_created_at: "2026-10-18T10:00:00Z",
  updated_at: "2026-10-19T08:30:00Z", read_at: null,
  can_mark_read: true, is_mine: true, recipients: [{ user_id: "user", name: "First", initials: "F", read_at: null }],
  recipient_count: 1, read_count: 0, all_read: false,
}
const noop = () => {}
const component = (tag = "div") => ({ children }) => React.createElement(tag, null, children)
function load(relativePath, mockContextHook = false) {
  const source = readFileSync(new URL(relativePath, import.meta.url), "utf8")
  const loaded = { exports: {} }
  const localRequire = name => {
    if (name === "react") return { ...React, useContext: () => relativePath.endsWith("team-marker-comment-progress.tsx") ? teamProgress : context, useState: initial => React.useState(Array.isArray(initial) ? teamItems : initial) }
    if (name === "next/navigation") return { usePathname: () => pathname, useSearchParams: () => new URLSearchParams(searchParams), useRouter: () => ({ replace: noop }) }
    if (name === "next/link") return { __esModule: true, default: ({ children, scroll: _scroll, ...props }) => React.createElement("a", props, children) }
    if (name === "@/components/marker-comments-context") {
      if (mockContextHook) return { useMarkerComments: () => context, useMyViewMarkerScope: () => myView }
      return load("../src/components/marker-comments-context.tsx")
    }
    if (name === "@/lib/auth") return { useAuth: () => ({ user: { id: "user" }, apiFetch: noop }) }
    if (name === "@/components/comment-task-edit-dialog") return { CommentTaskEditDialog: component() }
    if (name === "@/components/team-marker-comment-progress") return load("../src/components/team-marker-comment-progress.tsx")
    if (name === "@/components/mira/comment-inbox") return { MiraCommentInbox: component() }
    if (name === "@/lib/note-markup") return load("../src/lib/note-markup.tsx")
    if (name === "@/lib/task-markers") return load("../src/lib/task-markers.ts")
    if (name === "@/lib/task-marker-updates") return load("../src/lib/task-marker-updates.ts")
    if (name === "@/lib/team-marker-comments-refresh") return load("../src/lib/team-marker-comments-refresh.ts")
    if (name === "@/lib/person-initials") return load("../src/lib/person-initials.ts")
    if (name === "@/components/task-marker-display") return load("../src/components/task-marker-display.tsx")
    if (name === "@/components/task-marker-select") return load("../src/components/task-marker-select.tsx")
    if (name === "@/lib/utils") return { cn: (...values) => values.filter(Boolean).join(" ") }
    if (name === "@/components/ui/button") return { Button: ({ children, ...props }) => {
      delete props.variant
      delete props.size
      delete props.asChild
      return React.createElement("button", props, children)
    } }
    if (name === "@/components/ui/dialog") return Object.fromEntries(["Dialog", "DialogContent", "DialogDescription", "DialogFooter", "DialogHeader", "DialogTitle"].map(name => [name, component()]))
    if (name === "@/components/ui/select") return Object.fromEntries(["Select", "SelectContent", "SelectItem", "SelectTrigger", "SelectValue"].map(name => [name, component()]))
    if (name === "@/components/ui/textarea") return { Textarea: component("textarea") }
    return require(name)
  }
  const { outputText } = ts.transpileModule(source, { compilerOptions: {
    module: ts.ModuleKind.CommonJS, target: ts.ScriptTarget.ES2020,
    jsx: ts.JsxEmit.ReactJSX, esModuleInterop: true,
  } })
  vm.runInNewContext(outputText, { module: loaded, exports: loaded.exports, require: localRequire, Map, Intl, URLSearchParams,
    window: refreshWindow, document: refreshDocument, AbortController, Event, CustomEvent })
  return loaded.exports
}

const refreshWindow = new EventTarget()
const refreshDocument = new EventTarget()

const { TaskMarkerComment } = load("../src/components/task-marker-comment.tsx", true)
const { TaskOneHMarkerEditor } = load("../src/components/task-one-h-marker-editor.tsx", true)
const { MarkerCommentsPanel } = load("../src/components/marker-comments-context.tsx")
const { default: CommentsPage } = load("../src/app/(app)/comments/page.tsx")
const { TeamMarkerCommentsButton } = load("../src/components/team-marker-comments-button.tsx")
function setContext(values = [item]) {
  context = {
    items: values, unread: values.filter(item => !item.read_at && !item.discussed_at),
    byTask: new Map(values.flatMap(item => item.task_ids.map(id => [id, item]))),
    loading: false, error: null, open: noop, openTask: noop, refresh: noop, markRead: noop,
  }
}

test("saving a symbol comment refreshes the saved task through the shared task-change event", async () => {
  const { saveTaskMarkerComment, TASK_MARKER_UPDATED_EVENT } = load("../src/lib/task-marker-updates.ts")
  const events = []
  const markerUpdated = event => events.push(event.detail.markerComment)
  const tasksChanged = () => events.push("reload tasks")
  refreshWindow.addEventListener(TASK_MARKER_UPDATED_EVENT, markerUpdated)
  refreshWindow.addEventListener("primex:tasks-changed", tasksChanged)
  try {
    await saveTaskMarkerComment(async () => ({
      ok: true, json: async () => [{ task_id: "task", one_h_marker_comment: "Saved comment" }],
    }), "task", "Saved comment")
    assert.deepEqual(events, ["Saved comment", "reload tasks"])
  } finally {
    refreshWindow.removeEventListener(TASK_MARKER_UPDATED_EVENT, markerUpdated)
    refreshWindow.removeEventListener("primex:tasks-changed", tasksChanged)
  }
})

test("linked notes insert task comments below the heading and retain marked source details", () => {
  const { parseMarkedNoteContent, withTaskTitleComments } = load("../src/lib/note-markup.tsx")
  const source = parseMarkedNoteContent("Source heading\nCOM: Discussed\n[[done]]Source details[[/done]]")
  const title = "Task heading\nCOM: Follow-up\nCOM: Discussed\nTask details"
  const { parsed, insertion } = withTaskTitleComments(source, title)
  assert.equal(parsed.text, "Source heading\nCOM: Follow-up\nCOM: Discussed\nSource details")
  assert.equal(parsed.text.slice(insertion.start, insertion.end), "\nCOM: Follow-up")
  assert.equal(parsed.text.slice(parsed.doneRanges[0].start, parsed.doneRanges[0].end), "Source details")
  assert.equal(withTaskTitleComments(source, "Task heading\nCOM: Discussed").parsed, source)
})

test("team refresh picks up changes independently, skips hidden polls, and coalesces writes during a read", async () => {
  const { startTeamMarkerCommentsRefresh } = load("../src/lib/team-marker-comments-refresh.ts")
  let poll
  refreshWindow.setInterval = (callback, interval) => { assert.equal(interval, 5000); poll = callback; return 1 }
  refreshWindow.clearInterval = () => { poll = undefined }
  refreshDocument.visibilityState = "visible"
  const requests = []
  const subscription = startTeamMarkerCommentsRefresh((signal) => new Promise(resolve => {
    requests.push({ signal, resolve })
  }), 5000)
  try {
    assert.equal(requests.length, 1)
    poll()
    assert.equal(requests.length, 1)
    refreshWindow.dispatchEvent(new Event("primeflow:task-marker-updated"))
    refreshWindow.dispatchEvent(new Event("primeflow:task-marker-updated"))
    requests[0].resolve()
    await new Promise(setImmediate)
    assert.equal(requests.length, 2)
    requests[1].resolve()
    await new Promise(setImmediate)
    refreshDocument.visibilityState = "hidden"
    poll()
    assert.equal(requests.length, 2)
    refreshDocument.visibilityState = "visible"
    refreshDocument.dispatchEvent(new Event("visibilitychange"))
    assert.equal(requests.length, 3)
    requests[2].resolve()
    await new Promise(setImmediate)
    poll()
    assert.equal(requests.length, 4)
    subscription.stop()
    assert.equal(requests[3].signal.aborted, true)
    assert.equal(poll, undefined)
  } finally {
    subscription.stop()
  }
})

test("tasks without symbols still expose a comment editor", () => {
  setContext([])
  const html = renderToStaticMarkup(React.createElement(TaskOneHMarkerEditor, { taskId: "task", marker: null }))
  assert.match(html, /aria-label="Add task comment"/)
  const withComment = renderToStaticMarkup(React.createElement(TaskOneHMarkerEditor, {
    taskId: "task", marker: null, markerComment: "Standalone comment",
  }))
  assert.match(withComment, /aria-label="View task comment"/)
  assert.match(withComment, /title="Standalone comment"/)
})

test("a shared task copy shows NEW only for its matching unread comment", () => {
  setContext()
  const render = comment => renderToStaticMarkup(React.createElement(TaskMarkerComment, { taskId: "copy", comment }))
  assert.match(render(item.comment), /E RE/)
  assert.match(render(item.comment), /role="button"/)
  assert.match(render(item.comment), /tabindex="0"/)
  assert.doesNotMatch(render("Older snapshot comment"), /E RE/)
  setContext([{ ...item, read_at: "2026-10-19T09:00:00Z" }])
  assert.doesNotMatch(render(item.comment), /E RE/)
})

test("comments remain available to open after reading and text is escaped", () => {
  setContext([])
  const html = renderToStaticMarkup(React.createElement(TaskMarkerComment, { taskId: "task", comment: '<script>alert("x")</script>' }))
  assert.match(html, /role="button"/)
  assert.match(html, /&lt;script&gt;/)
  assert.doesNotMatch(html, /<script>/)
})

test("planner comment badges and buttons stay blue until every recipient has read the matching text", () => {
  setContext([{ ...item, read_at: "2026-10-19T09:00:00Z" }])
  const render = comment => [
    renderToStaticMarkup(React.createElement(TaskMarkerComment, { taskId: "task", comment })),
    renderToStaticMarkup(React.createElement(TaskOneHMarkerEditor, { taskId: "task", markerComment: comment })),
  ]
  try {
    teamProgress = new Map([["task", { ...item, recipient_count: 2, read_count: 1 }]])
    for (const html of render(item.comment)) {
      assert.match(html, /bg-\[#0055FF\]/)
      assert.match(html, /Në pritje të leximit/)
      assert.doesNotMatch(html, /E RE/)
    }

    teamProgress.set("task", { ...item, recipient_count: 2, read_count: 2, all_read: true })
    for (const html of render(item.comment)) {
      assert.match(html, /bg-emerald-50/)
      assert.match(html, /Lexuar nga të gjithë/)
      assert.doesNotMatch(html, /bg-\[#0055FF\]/)
    }

    for (const html of render("New revision")) {
      assert.match(html, /bg-slate-100/)
      assert.doesNotMatch(html, /Lexuar nga të gjithë/)
    }
  } finally {
    teamProgress = null
  }
})

test("persistent attention panel appears on Common View and department views", () => {
  setContext()
  for (const route of ["/common", "/departments/development", "/today-print-report"]) {
    pathname = route
    const html = renderToStaticMarkup(React.createElement(MarkerCommentsPanel))
    assert.match(html, /Simbole dhe komente të palexuara/)
    assert.match(html, /href="\/comments"/)
    assert.match(html, /aria-expanded="false"/)
  }
  setContext([])
  assert.equal(renderToStaticMarkup(React.createElement(MarkerCommentsPanel)), "")
})

test("the dedicated inbox displays unread comments with authors and both filters", () => {
  setContext([item, { ...item, id: "read", task_id: "other", task_ids: ["other"], read_at: "2026-10-19T09:00:00Z", comment: "Already read" }])
  const html = renderToStaticMarkup(React.createElement(CommentsPage))
  assert.match(html, /Të palexuara \(1\)/)
  assert.match(html, /Të miat \(2\)/)
  assert.match(html, /Gjendja e leximit/)
  assert.match(html, /Review with KA/)
  assert.match(html, /Comment author/)
  assert.match(html, /title="Comment author"[^>]*>CA<\/span>/)
  assert.doesNotMatch(html, />Comment author<\/td>/)
  assert.match(html, /<tr class="group bg-blue-100 text-blue-950 hover:bg-blue-200">/)
  assert.match(html, /Leximin e konfirmojnë vetëm personat përgjegjës të detyrës/)
  assert.match(html, /<table/)
  for (const column of ["NR", "AKTUALISHT", "PARA", "DETYRA", "KOMENTI", "PËR", "SHTUAR MË", "LEXIMI", "DISK", "VEPRIMET"]) {
    assert.match(html, new RegExp(`scope="col"[^>]*>${column}</th>`))
  }
  assert.match(html, /Already read/)
  assert.match(html, /<time dateTime="2026-10-18T10:00:00Z"/i)
  assert.doesNotMatch(html, /Përdoruesi \(autor ose marrës\)/)
  assert.match(html, /option value="all" selected=""/)
})

test("both inbox tabs show the current comment and its saved history on a Done task", () => {
  const completed = { ...item, title: "Finished task", task_status: "DONE", comment: "test 3 koment", comment_history: ["test 2 komente", "test 1 koment"] }
  setContext([completed])
  teamItems = [completed]
  try {
    for (const scope of ["mine", "all"]) {
      searchParams = `scope=${scope}`
      const html = renderToStaticMarkup(React.createElement(CommentsPage))
      assert.match(html, /Finished task<\/span><span[^>]*>Done<\/span>/)
      assert.match(html, /test 3 koment<\/span>.*Historiku i komenteve.*test 2 komente<\/li>.*test 1 koment<\/li>/)
    }
  } finally { searchParams = ""; teamItems = []; setContext([]) }
})

test("team comments filter by recipient or author ID together with reading status", () => {
  setContext([])
  teamItems = [
    { ...item, comment: "By selected user", author_id: "selected", author_name: "A Person" },
    { ...item, id: "to", comment: "For selected user", recipients: [{ ...item.recipients[0], user_id: "selected", name: "A Person" }] },
    { ...item, id: "other", comment: "Same name, another user", author_id: "different", author_name: "A Person" },
    { ...item, id: "read", comment: "Completed by selected user", author_id: "selected", author_name: "A Person", all_read: true },
  ]
  searchParams = "scope=all&read=unread&user=selected"
  try {
    const html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /<option value="selected" selected="">A Person<\/option>/)
    assert.match(html, /By selected user/)
    assert.match(html, /For selected user/)
    assert.match(html, /Të palexuara \(2\)/)
    assert.doesNotMatch(html, /Same name, another user|Completed by selected user/)
  } finally { searchParams = ""; teamItems = [] }
})

test("both inboxes sort comments and symbols together by displayed date, with optional GA priority", () => {
  teamItems = [
    { ...item, id: "ga-old", comment: "Older priority comment", author_is_ga: true, updated_at: "2026-10-23T10:00:00Z" },
    { ...item, id: "ga-new", comment: "Newer priority comment", author_is_ga: true, comment_created_at: null, updated_at: "2026-10-19T10:00:00Z" },
    { ...item, id: "newest", comment: "Newest comment", comment_created_at: "2026-10-20T10:00:00Z", updated_at: "2026-10-20T10:00:00Z", read_at: "2026-10-21T10:00:00Z", all_read: true, marker_by_ga: true },
    { ...item, id: "symbol-only", title: "Symbol without comment", comment: "", author_is_ga: true, comment_created_at: null, updated_at: "2026-10-24T10:00:00Z" },
  ]
  setContext(teamItems)
  try {
    for (const scope of ["mine", "all"]) {
      searchParams = `scope=${scope}&read=all`
      let html = renderToStaticMarkup(React.createElement(CommentsPage))
      assert.match(html, /aria-pressed="false"[^>]*>GA së pari/)
      assert.match(html, /Symbol without comment.*Newest comment.*Newer priority comment.*Older priority comment/)

      searchParams += "&sort=ga-first"
      html = renderToStaticMarkup(React.createElement(CommentsPage))
      assert.match(html, /aria-pressed="true"[^>]*>GA së pari/)
      assert.match(html, /Symbol without comment.*Newer priority comment.*Older priority comment.*Newest comment/)
    }
  } finally { searchParams = ""; teamItems = []; setContext([]) }
})

test("team viewers cannot confirm others' reads; blue rows show pending recipients and completion names", () => {
  setContext([])
  searchParams = "scope=all&read=all"
  const read_at = "2026-10-19T09:00:00Z"
  const recipient = item.recipients[0]
  try {
    teamItems = [{ ...item, can_mark_read: false, is_mine: false, recipient_count: 2, read_count: 1,
      recipients: [{ ...recipient, read_at }, { user_id: "second", name: "Second", initials: "S", read_at: null }] }]
    let html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /Lexuar 1\/2/)
    assert.match(html, /group bg-blue-100/)
    assert.match(html, />Shiko<\/button>/)
    assert.doesNotMatch(html, /Shëno si të lexuar|>Lexo komentin<\/button>/)
    assert.match(html, /First: Lexuar/)
    assert.match(html, /Second: Pa lexuar/)

    teamItems = [{ ...teamItems[0], read_count: 2, all_read: true }]
    html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /Lexuar 2\/2/)
    assert.match(html, /group bg-white/)
    assert.doesNotMatch(html, /group bg-blue-100/)

    teamItems = [{ ...item, can_mark_read: false, is_mine: false, read_count: 1, all_read: true, recipients: [{ ...recipient, read_at }] }]
    html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /Lexuar nga F/)
    teamItems = [{ ...item, can_mark_read: true, is_mine: true }]
    html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, />Lexo komentin<\/button>/)
    assert.match(html, /Shëno si të lexuar/)
  } finally { searchParams = ""; teamItems = [] }
})

test("the PX Notes destination selects comments across all departments", () => {
  setContext([])
  searchParams = "scope=all&read=all"
  try {
    const html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /Simbolet dhe komentet e të gjithë përdoruesve, pavarësisht departamentit/)
    assert.match(html, /aria-pressed="true"[^>]*>Të gjitha/)
    assert.match(html, /option value="all" selected=""/)
  } finally { searchParams = "" }
})

test("new symbols without comments show unread with recipient initials and full names on hover", () => {
  setContext([{ ...item, marker: "M3", symbol: "M3", comment: "", recipient_count: 2, recipients: [
    { user_id: "ef", name: "Elsa Ferati", initials: "EF", read_at: null },
    { user_id: "ra", name: "Rinesa Ahmedi", initials: "RA", read_at: null },
  ] }])
  const html = renderToStaticMarkup(React.createElement(CommentsPage))
  assert.match(html, /Pa koment/)
  assert.doesNotMatch(html, />Diskutuar<\/button>/)
  assert.match(html, />Lexo simbolin<\/button>/)
  assert.match(html, /group bg-blue-100/)
  assert.match(html, />E RE<\/span>/)
  assert.match(html, /title="Elsa Ferati"[^>]*>EF<\/span>/)
  assert.match(html, /title="Rinesa Ahmedi"[^>]*>RA<\/span>/)
})

test("staff viewing another person's comment see the discussion button", () => {
  setContext([])
  searchParams = "scope=all&read=all"
  teamItems = [{ ...item, can_discuss: true, can_mark_read: false, is_mine: false }]
  try {
    const html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /aria-pressed="false"[^>]*title="Shëno komentin si të diskutuar">Diskutuar<\/button>/)
    assert.doesNotMatch(html, /Shëno si të lexuar/)
  } finally { searchParams = ""; teamItems = [] }
})

test("discussed entries stay in My View and the discussion table, outside active alerts", () => {
  setContext([{ ...item, discussed_at: item.updated_at, can_discuss: true }])
  try {
    searchParams = "discussion=discussed"
    let html = renderToStaticMarkup(React.createElement(CommentsPage))
    assert.match(html, /aria-pressed="true"[^>]*title="Rihap komentin[^"]*">Diskutuar<\/button>/)
    assert.match(html, /Review with KA/)
    assert.doesNotMatch(html, /group bg-blue-100/)
    searchParams = "discussion=active"
    assert.doesNotMatch(renderToStaticMarkup(React.createElement(CommentsPage)), /Review with KA/)

    pathname = "/common"
    assert.equal(renderToStaticMarkup(React.createElement(MarkerCommentsPanel)), "")
    const comment = React.createElement(TaskMarkerComment, { taskId: "task", comment: item.comment })
    assert.equal(renderToStaticMarkup(comment), "")
    myView = true
    assert.match(renderToStaticMarkup(comment), /Diskutuar.*Review with KA/)
    const markerEditor = React.createElement(TaskOneHMarkerEditor, { taskId: "task", marker: "QUESTION", markerComment: item.comment })
    for (const mine of [true, false]) {
      myView = mine
      html = renderToStaticMarkup(markerEditor)
      assert.match(html, /data-task-marker-print="task"[^>]*>\?<\/span>/)
      assert.doesNotMatch(html, /Review with KA/)
    }
  } finally { searchParams = ""; myView = false }
})

test("PX Notes opens everyone's comments and its button reflects team unread state, not personal unread state", () => {
  setContext([])
  try {
    teamItems = [{ ...item, is_mine: false, can_mark_read: false, recipient_count: 2, read_count: 1, all_read: false }]
    let html = renderToStaticMarkup(React.createElement(TeamMarkerCommentsButton))
    assert.match(html, /href="\/comments\?scope=all&amp;read=all"/)
    assert.match(html, /bg-\[#0055FF\] text-white/)
    assert.match(html, /Komentet e të gjithëve, 1 të palexuara/)
    teamItems = [{ ...teamItems[0], all_read: true, read_count: 2 }]
    html = renderToStaticMarkup(React.createElement(TeamMarkerCommentsButton))
    assert.match(html, /border-blue-300 bg-white text-blue-700/)
    assert.doesNotMatch(html, /bg-\[#0055FF\]/)
    assert.match(html, /Komentet e të gjithëve, 0 të palexuara/)
  } finally { teamItems = [] }
})
