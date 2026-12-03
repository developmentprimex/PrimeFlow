export type ReportingChoiceDetails = {
  key: string
  field: "slot" | "marker" | "task_type"
  confirmation_field?: string
  owner_id?: string
  date: string
  person: string
  task_title: string
  label: string
  peers: { owner_id: string; person: string; label: string; value?: string | null }[]
}

export type ReportingChoiceAnswer = { reason: string } | { slot: string }
export type SlotReminderDetails = { message: string; slots: string[] }

const SLOT_REMINDER_HEADER = "X-PrimeFlow-One-H-Slot-Reminder"
const REPORTING_CHOICE_PATH = /^\/(?:tasks\/[^/?]+(?:\/(?:one-h-report-slot|one-h-marker))?|(?:ga-notes|plan-notes)\/[^/?]+\/task-bundle)(?:\?|$)/

export async function withTaskReportingChoice(
  path: string,
  init: RequestInit,
  send: (init: RequestInit, noteActualRequest: (request: RequestInit) => void) => Promise<Response>,
  explain: (details: ReportingChoiceDetails, signal?: AbortSignal | null) => Promise<ReportingChoiceAnswer | null>,
  confirmSlot: (details: SlotReminderDetails, signal?: AbortSignal | null) => Promise<string | null>,
): Promise<Response> {
  if (typeof init.body !== "string") return send(init, () => {})
  const allowChoice = init.method?.toUpperCase() === "PATCH" && REPORTING_CHOICE_PATH.test(path)
  const headers = new Headers(init.headers)
  let requestBody = init.body
  const updateBody = (body: object) => { requestBody = JSON.stringify(body) }

  while (true) {
    if (!headers.has(SLOT_REMINDER_HEADER) && /"one_h_report_slot"\s*:\s*"16:00"/.test(requestBody)) {
      headers.set(SLOT_REMINDER_HEADER, "ask")
    }
    const response = await send({ ...init, headers: new Headers(headers), body: requestBody }, (request) => {
      // Keep any pause or postponement explanations added during this attempt.
      if (typeof request.body === "string") requestBody = request.body
    })
    if (response.status !== 409 || init.signal?.aborted) return response
    let detail
    try { detail = (await response.clone().json()).detail } catch { return response }

    if (detail?.code === "ONE_H_PM_BLOCK_REMINDER" && headers.get(SLOT_REMINDER_HEADER) === "ask") {
      const slots: string[] = Array.isArray(detail.slots) ? detail.slots : []
      const answer = await confirmSlot({ message: detail.message, slots }, init.signal)
      if (!answer || (answer !== "continue" && !slots.includes(answer)) || init.signal?.aborted) {
        return Response.json({ detail: "Sloti nuk u ndryshua." }, { status: 409 })
      }
      headers.set(SLOT_REMINDER_HEADER, "continue")
      if (answer !== "continue") {
        const body = JSON.parse(requestBody)
        if (body.one_h_report_slot === "16:00") body.one_h_report_slot = answer
        const affected = new Set(detail.assignee_ids ?? [])
        if (Array.isArray(body.assignee_states)) {
          for (const state of body.assignee_states) {
            if (state.one_h_report_slot === "16:00" && affected.has(state.assignee_id)) setAssigneeSlot(state, answer)
          }
        }
        updateBody(body)
      }
      continue
    }

    if (!allowChoice || detail?.code !== "TASK_REPORTING_CHOICE_REASON_REQUIRED") return response
    const answer = await explain(detail, init.signal)
    if (!answer || init.signal?.aborted || ("reason" in answer && !answer.reason.trim())) {
      return Response.json({ detail: "Ndryshimi u anulua." }, { status: 409 })
    }
    const body = JSON.parse(requestBody)
    const field = detail.confirmation_field ?? detail.field
    const confirmations = { ...body.reporting_choice_confirmations }
    if ("reason" in answer) {
      confirmations[field] = { key: detail.key, reason: answer.reason.trim() }
    } else {
      if (detail.field !== "slot" || !detail.peers?.some((peer: ReportingChoiceDetails["peers"][number]) => peer.value === answer.slot)) return response
      if (Array.isArray(body.assignee_states)) {
        const state = body.assignee_states.find((item: { assignee_id: string }) => item.assignee_id === detail.owner_id)
        if (!state) return response
        setAssigneeSlot(state, answer.slot)
      } else {
        if (!("one_h_report_slot" in body)) return response
        body.one_h_report_slot = answer.slot
      }
      delete confirmations[field]
      if (answer.slot === "16:00") headers.delete(SLOT_REMINDER_HEADER)
    }
    if (Object.keys(confirmations).length) body.reporting_choice_confirmations = confirmations
    else delete body.reporting_choice_confirmations
    updateBody(body)
  }
}

function setAssigneeSlot(state: { one_h_report_slot?: string; finish_period?: string }, slot: string) {
  state.one_h_report_slot = slot
  state.finish_period = slot === "14:20" || slot === "16:00" ? "PM" : "AM"
}
