import { meetingClientLabel } from "./meeting-client-label"
import type { MeetingNotePage, MeetingOverviewRow } from "./meeting-notes"

function titleKey(text: string) {
  return text.normalize("NFKC").toLocaleLowerCase("sq").match(/[\p{L}\p{N}]+/gu)?.join(" ") ?? ""
}

function mentions(title: string, term: string) {
  return Boolean(term) && ` ${title} `.includes(` ${term} `)
}

function cadence(title: string, recurrence?: string | null) {
  if (recurrence?.toLowerCase() === "weekly" || mentions(title, "weekly")) return "weekly"
  if (mentions(title, "daily")) return "daily"
  return null
}

export function suggestMeetingPages(rows: MeetingOverviewRow[], pages: MeetingNotePage[], clients: [string, string][]) {
  const aliases = clients.map(([id, name]) => ({
    id, names: new Set([titleKey(name), titleKey(meetingClientLabel(name))]),
  }))
  const members = new Map<string, MeetingOverviewRow[]>()
  for (const row of rows) {
    if (!row.note_page_id) continue
    const list = members.get(row.note_page_id) ?? []
    list.push(row)
    members.set(row.note_page_id, list)
  }
  const catalog = pages.map(page => ({
    ...page, titleKey: titleKey(page.title),
    meetings: (members.get(page.id) ?? []).map(row => ({
      title: titleKey(row.meeting.title), recurrence: row.meeting.recurrence_type, kind: row.kind,
      departmentId: row.meeting.department_id,
    })),
  }))
  const suggestions = new Map<string, string>()
  const automatic = new Map<string, string>()

  for (const row of rows) {
    const meeting = row.meeting
    if (row.note_page_id || row.note_page_manually_set || (!meeting.client_id && meeting.client_name)) continue
    const title = titleKey(meeting.title)
    if (!title) continue
    const matchesClient = (text: string) => aliases.filter(client =>
      [...client.names].some(name => mentions(text, name))).map(client => client.id)
    // PX is also the prefix used before a client's code in calendar titles.
    const namesAfterPrefix = !meeting.client_id && title.startsWith("px ") ? matchesClient(title.slice(3)) : []
    const namedClients = meeting.client_id ? [meeting.client_id]
      : namesAfterPrefix.length ? namesAfterPrefix : matchesClient(title)
    if (namedClients.length > 1) continue
    const identifiedClient = namedClients[0]
    if (!identifiedClient && !title.includes(" ")) continue
    const clientNames = aliases.find(client => client.id === identifiedClient)?.names ?? []
    const withoutPrefix = (name: string) => name.startsWith("px ") && [...clientNames].some(client =>
      name.slice(3) === client || name.slice(3).startsWith(`${client} `)) ? name.slice(3) : name
    const matchesTitle = (candidate: string) => withoutPrefix(candidate) === withoutPrefix(title)
    const eligible = catalog.filter(page => (!identifiedClient || page.client_id === identifiedClient)
      && (page.client_id || page.meetings.some(member => member.departmentId === meeting.department_id && member.kind === row.kind))
      && (!page.meetings.length || page.meetings.some(member => member.kind === row.kind)))
    const exact = eligible.filter(page => matchesTitle(page.titleKey)
      || page.meetings.some(member => member.kind === row.kind && matchesTitle(member.title)))
    const named = exact.length ? exact : eligible.filter(page =>
      page.titleKey.includes(" ") && mentions(title, page.titleKey))
    let suggested = named.length === 1 ? named[0] : null
    if (!named.length && identifiedClient && eligible.length === 1) {
      const [page] = eligible
      const frequency = cadence(title, meeting.recurrence_type)
      if (frequency && (cadence(page.titleKey) === frequency
        || page.meetings.some(member => member.kind === row.kind && cadence(member.title, member.recurrence) === frequency))) {
        suggested = page
      }
    }
    if (suggested) suggestions.set(meeting.id, suggested.id)
    if (exact.length === 1 && (identifiedClient || (
      exact[0].titleKey === title && title.split(" ").some(word => /^[\p{L}]+$/u.test(word)
        && !["px", "weekly", "daily", "meeting", "takim", "takimi", "general", "am", "pm"].includes(word))
    ))) automatic.set(meeting.id, exact[0].id)
  }
  return { suggestions, automatic }
}
