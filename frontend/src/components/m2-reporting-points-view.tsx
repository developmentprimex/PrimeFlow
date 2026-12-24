"use client"

import { renderMarkedNoteContent } from "@/lib/note-markup"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import type { ReorganizationReason } from "@/components/report-reorganization-reasons"

import * as React from "react"
import Link from "next/link"
import { TaskPauseBadge } from "@/components/task-pause-field"
import { Textarea } from "@/components/ui/textarea"
import { MorningReorganization, REORGANIZATION_SECTION } from "@/components/morning-reorganization"
import { DiscordDeliveryTable, reportDate, type DeliverySlot, type TaskRow } from "@/components/m3-reporting-points-view"
import { DAILY_RLZ_REASONS, dailyRlzReasonLabel } from "@/lib/daily-rlz-ui"
import { ReportProposalForTask } from "@/components/mira/report-proposals"

export { reportDate, reportTime } from "@/components/m3-reporting-points-view"
export const MANUAL_POINTS = {
  reorganization: `7. ${REORGANIZATION_SECTION}`,
} as const
export type ManualKey = keyof typeof MANUAL_POINTS | `delivery:${string}` | `delivery_choice:${string}` | `postponed_comment:${string}` | `unfinished_comment:${string}` | `progress_reason:${string}` | `progress_comment:${string}` | `postponed_reason:${string}` | `unfinished_reason:${string}` | `pm_choice:${string}` | `pm_comment:${string}`
export type ManualAnswers = Partial<Record<ManualKey, string>>
export type UnfinishedPriorityRow = {
  task_id?: string; reason?: string; comment?: string; mira_source_url?: string; from_claude?: boolean
  assignees: string; department: string; am_pm: string; status: string
  priority: string; task_type: string; title: string; due_label: string
  deadline_important: boolean; eight_am: boolean; is_paused?: boolean; pause_label?: string
}
export type ReportingPointsReport = {
  id: string; report_date: string; subject: string; status: string
  discord_delivery_slot?: DeliverySlot
  manual_answers: ManualAnswers; data: { reorganization_reasons?: ReorganizationReason[]; unfinished_priority?: UnfinishedPriorityRow[]; postponed?: TaskRow[]; postponed_am?: TaskRow[]; ga_progress?: TaskRow[]; delivery?: TaskRow[]; pm_due_today?: TaskRow[]; pm_continuation?: TaskRow[] }
  generated_at: string | null; sent_at: string | null; last_error: string | null
}

const TASK_COLORS: Record<string, string> = { TODO: "#FFC4ED", IN_PROGRESS: "#FFFF00", PAUSED: "#CBD5E1", DONE: "#C4FDC4", WAITING_CLIENT: "#E2C15B", WAITING_CONFIRMATION: "#CCFBF1" }

function text(row: TaskRow, key: keyof TaskRow) { return String(row[key] ?? "—") }
function dateChange(row: TaskRow, old: boolean) {
  if (row.postponement_kind === "start_due") {
    return `START: ${reportDate(old ? row.old_start_date : row.start_date)}\nDUE: ${reportDate(old ? row.old_due_date : row.due_date)}`
  }
  return reportDate(row.postponement_kind === "start" ? old ? row.old_start_date : row.start_date : old ? row.old_due_date : row.due_date)
}

export function M2ReportingPointsView({ report, answers, disabled, onAnswerChange }: {
  report: ReportingPointsReport; answers: ManualAnswers; disabled: boolean
  onAnswerChange: (key: ManualKey, value: string) => void
}) {
  const deliveryRows = report.data.delivery || []
  const unfinishedRows = report.data.unfinished_priority || []
  const progressRows = report.data.ga_progress || []
  const pmDueRows = [...(report.data.pm_due_today || [])].sort((left, right) => Number(left.status === "DONE") - Number(right.status === "DONE"))
  const unfinishedColumns: [keyof UnfinishedPriorityRow, string][] = [
    ["assignees", "KUSH"], ["department", "DEP"], ["am_pm", "AM/PM"], ["priority", "LLOJI"],
    ["task_type", "TIPI"], ["title", "TITULLI"], ["due_label", "DUE DATE"],
    ["reason", "ARSYEJA"], ["comment", "KOMENTI"],
  ]
  const deliveredCount = deliveryRows.filter((row) => answers[`delivery_choice:${row.task_id}`] === "PO").length
  const common: [keyof TaskRow, string][] = [["assignees", "KUSH"], ["department", "DEP"], ["project", "PRJK"], ["am_pm", "AM/PM"], ["task_type", "LLOJI"]]
  const renderTable = (rows: TaskRow[], delivery: boolean, pm = false) => <div className="overflow-x-auto border">
    <table className="w-full min-w-[1150px] border-collapse text-xs">
      <thead className="bg-slate-100"><tr>
        {["NR", ...common.map(([, title]) => title), ...(delivery ? ["SIMBOLI", "TITULLI", "PO/JO", "PËRGJIGJA MANUALE"] : ["NGA", "NË", "TITULLI / SIMBOLI", "ARSYEJA", "KOMENTI", "VLERËSIMI", "KOMENT MANUAL"])].map((title, columnIndex) => <th key={title} className={`border py-2 text-left ${delivery && (columnIndex === 6 || columnIndex === 8) ? "px-1" : "px-2"}${(delivery ? columnIndex < 7 || columnIndex === 8 : columnIndex < 8) ? " w-px whitespace-nowrap" : ""}`}>{title}</th>)}
      </tr></thead>
      <tbody>{rows.map((row, index) => {
        const key: ManualKey = pm ? `pm_comment:${row.task_id}` : `delivery:${row.task_id}`
        const choiceKey: ManualKey = pm ? `pm_choice:${row.task_id}` : `delivery_choice:${row.task_id}`
        const commentKey: ManualKey = `postponed_comment:${row.task_id}`
        return <tr key={row.task_id} style={{ background: row.deadline_important ? "#dc2626" : TASK_COLORS[row.status] || "white", color: row.deadline_important ? "white" : "black" }}>
          <td className="w-px whitespace-nowrap border p-2 align-top">{index + 1}</td>
          {common.map(([field]) => <td key={field} className="w-px whitespace-nowrap border p-2 align-top">{text(row, field)}</td>)}
          {!delivery ? <><td className="w-px whitespace-pre border p-2 align-top">{dateChange(row, true)}</td><td className="w-px whitespace-pre border p-2 align-top">{dateChange(row, false)}</td></> : null}
          {delivery ? <td className="w-px whitespace-nowrap border px-1 py-2 align-top font-bold">{row.marker || "—"}</td> : null}
          <td className="min-w-[280px] border p-2 align-top">{!delivery ? <strong className="mr-1">{row.marker}</strong> : null}{renderMarkedNoteContent(row.title)}{row.is_paused && <TaskPauseBadge reportLabel={row.pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}
            {pm && !unfinishedRows.some(task => task.task_id === row.task_id) && <ReportProposalForTask taskId={row.task_id} />}
          </td>
          {delivery ? <><td className="w-px whitespace-nowrap border px-1 py-2 align-top">
            <select aria-label={`PO/JO për ${row.title}`} value={answers[choiceKey] || ""} disabled={disabled}
              className={`w-14 rounded border px-1 py-2 ${answers[choiceKey] === "PO" ? "border-green-700 bg-green-600 font-bold text-white" : answers[choiceKey] === "JO" ? "border-red-800 bg-red-600 font-bold text-white" : "bg-white text-black"}`} onChange={(event) => onAnswerChange(choiceKey, event.target.value)}>
              <option value="">—</option><option value="PO">PO</option><option value="JO">JO</option>
            </select>
          </td><td className="min-w-[240px] border p-2 align-top">
            {pm && Object.entries(report.manual_answers).filter(([name]) => name.startsWith(`pm_my_view_comment:${row.task_id}:`))
              .map(([name, comment]) => <div key={name} className="mb-2 whitespace-pre-wrap">{comment}</div>)}
            <Textarea aria-label={`PËRGJIGJA manuale për ${row.title}`} value={answers[key] || ""} disabled={disabled} maxLength={10000}
              className="min-h-20 bg-white text-black" placeholder={pm ? "A vazhdon në PM? Shëno komentin." : "A është dorëzuar? Shëno përgjigjjen."} onChange={(event) => onAnswerChange(key, event.target.value)} />
          </td></> : <><td className="min-w-[150px] whitespace-pre-wrap border p-2 align-top">{dailyRlzReasonLabel(answers[`postponed_reason:${row.task_id}`]) || row.reason || "—"}</td><td className="min-w-[220px] whitespace-pre-wrap border p-2 align-top">{row.comment || "—"}</td><td className="border p-2 align-top font-bold" style={{ background: row.risk === "RREZIK" ? "#fee2e2" : "#dcfce7", color: row.risk === "RREZIK" ? "#7f1d1d" : "#14532d" }}>{row.risk}</td><td className="min-w-[240px] border p-2 align-top">
            <Textarea aria-label={`Koment manual për ${row.title}`} value={answers[commentKey] || ""} disabled={disabled} maxLength={10000}
              className="min-h-20 bg-white text-black" placeholder="Shëno komentin." onChange={(event) => onAnswerChange(commentKey, event.target.value)} />
          </td></>}
        </tr>
      })}</tbody>
    </table>
    {!rows.length ? <p className="p-5 text-sm text-muted-foreground">Asnjë detyrë.</p> : null}
  </div>

  return <div className="space-y-7">
    <section className="space-y-3" aria-labelledby="m2-unfinished-priority"><h2 id="m2-unfinished-priority" className="text-lg font-bold">1. DET TE PAKRYERA, 08:00/DEADLINE/AM</h2>
      <div className="overflow-x-auto border">
        <table className="w-full min-w-[900px] border-collapse text-xs">
          <thead className="bg-slate-100"><tr>{["NR", ...unfinishedColumns.map(([, title]) => title)].map((title) => <th key={title} className="border px-2 py-2 text-left">{title}</th>)}</tr></thead>
          <tbody>{unfinishedRows.map((row, index) => {
            const commentKey: ManualKey = `unfinished_comment:${row.task_id}`
            const cells: React.ReactNode[] = [String(index + 1), ...unfinishedColumns.map(([field]) =>
              field === "comment" && row.task_id ? <Textarea key="comment" aria-label={`Komenti për ${row.title}`}
                value={answers[commentKey] ?? (row.comment && !["-", "—"].includes(row.comment) ? row.comment : "")}
                disabled={disabled} maxLength={10000} rows={1} autoResize
                className="min-h-9 min-w-[180px] bg-white text-black" placeholder="Shëno komentin." onChange={(event) => onAnswerChange(commentKey, event.target.value)} />
                : field === "title" ? <>{row.title} {row.is_paused && <TaskPauseBadge reportLabel={row.pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}
                  {row.mira_source_url && <Link href={row.mira_source_url} className="ml-1 underline">Burimi · Mira</Link>}
                  <ReportProposalForTask taskId={row.task_id} /></>
                : field === "reason" ? dailyRlzReasonLabel(answers[`unfinished_reason:${row.task_id}`]) || row.reason || "—" : String(row[field] || "—"))]
            return <tr key={row.task_id || index} style={{ background: row.deadline_important ? "#dc2626" : row.status === "PAUSED" ? "#CBD5E1" : row.status === "IN_PROGRESS" ? "#FFFF00" : "#FFC4ED", color: row.deadline_important ? "white" : "black" }}>
              {cells.map((value, columnIndex) => <td key={columnIndex} className={`border p-2 align-top ${columnIndex === 6 ? "min-w-[280px]" : columnIndex >= 8 ? "min-w-[160px] whitespace-pre-wrap break-words" : "w-px whitespace-nowrap"}`} style={row.eight_am ? {
                borderTop: "3px solid #dc2626", borderBottom: "3px solid #dc2626",
                ...(columnIndex === 0 ? { borderLeft: "3px solid #dc2626" } : {}),
                ...(columnIndex === cells.length - 1 ? { borderRight: "3px solid #dc2626" } : {}),
              } : undefined}>{value}</td>)}
            </tr>
          })}</tbody>
        </table>
        {!unfinishedRows.length ? <p className="p-5 text-sm text-muted-foreground">Asnjë detyrë.</p> : null}
      </div>
    </section>
    {([
      ["postponed", "2. A KA DET QË SHTYHEN (SOT/SOT) OSE DEADLINE?"],
      ["postponed_am", "DET QË JANË SHTYER SOT AM — PARA PAUZËS"],
    ] as const).map(([section, title]) => <section key={section} className="space-y-3" aria-labelledby={`m2-${section}`}><h2 id={`m2-${section}`} className="text-lg font-bold">{title}</h2>
      <p className="text-sm text-muted-foreground">{section === "postponed" ? "Shtyrjet e bëra sot për detyrat Deadline Important ose të krijuara, filluara dhe planifikuara për sot." : "Shtyrjet e bëra sot para orës 12:00 për detyrat që, para shtyrjes, ishin të planifikuara për ditën e raportit (brenda intervalit Start–Due)."}</p>
      <p className="text-sm font-bold">Shtyrjet e bëra gjatë ditës. <span className="rounded bg-green-100 px-1 py-0.5 text-green-900">Brenda javës: OK.</span>{" "}<span className="rounded bg-red-100 px-1 py-0.5 text-red-900">Për të premten ose javën tjetër: RREZIK.</span></p>
      {[["start_due", "SHTYRË START DHE DUE DATE"], ["due", "SHTYRË DUE DATE"], ["start", "SHTYRË START DATE"]].map(([kind, title]) => <div key={kind} className="space-y-2"><h3 className="text-sm font-semibold">{title}</h3>{renderTable((report.data[section] || []).filter((row) => row.postponement_kind === kind), false)}</div>)}
    </section>)}
    <section className="space-y-3" aria-labelledby="m2-ga-progress"><h2 id="m2-ga-progress" className="text-lg font-bold">3. PROGRESI I DET ME GA (AM)</h2>
      <p className="text-sm text-muted-foreground">Detyrat AM dhe AM/PM me simbolin F ose GA dhe detyrat personale me GA, brenda intervalit start–due të datës së raportit.</p>
      <div className="overflow-x-auto border">
        <table className="w-full min-w-[900px] border-collapse text-xs">
          <thead className="bg-slate-100"><tr>{["NR", ...common.map(([, title]) => title), "SIMBOLI", "TITULLI", "ARSYEJA", "KOMENTI / PROGRESI"].map((title) => <th key={title} className="border px-2 py-2 text-left whitespace-nowrap">{title}</th>)}</tr></thead>
          <tbody>{progressRows.map((row, index) => <tr key={row.task_id} style={{ background: row.deadline_important ? "#dc2626" : TASK_COLORS[row.status] || "white", color: row.deadline_important ? "white" : "black" }}>
            <td className="w-px whitespace-nowrap border p-2 align-top">{index + 1}</td>
            {common.map(([field]) => <td key={field} className="w-px whitespace-nowrap border p-2 align-top">{text(row, field)}</td>)}
            <td className="w-px whitespace-nowrap border p-2 align-top font-bold">{row.marker || "—"}</td>
            <td className="min-w-[280px] border p-2 align-top">{renderMarkedNoteContent(row.title)}{row.is_paused && <TaskPauseBadge reportLabel={row.pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}</td>
            <td className="min-w-[180px] border p-2 align-top">
              <select aria-label={`Arsyeja për ${row.title}`} disabled={disabled}
                value={answers[`progress_reason:${row.task_id}`] || ""}
                className="w-full rounded border bg-white p-2 text-black"
                onChange={(event) => onAnswerChange(`progress_reason:${row.task_id}`, event.target.value)}>
                <option value="">Zgjidh arsyen</option>
                {DAILY_RLZ_REASONS.map(([code, label]) => <option key={code} value={code}>{label}</option>)}
              </select>
              {row.reason && row.reason !== "-" ? <p className="mt-2 whitespace-pre-wrap">{row.reason}</p> : null}
            </td>
            <td className="min-w-[240px] border p-2 align-top">
              <Textarea aria-label={`Progresi për ${row.title}`} disabled={disabled} maxLength={10000}
                value={answers[`progress_comment:${row.task_id}`] ?? (row.comment && row.comment !== "-" ? row.comment : "")}
                className="min-h-20 bg-white text-black" placeholder="Shëno progresin dhe komentin."
                onChange={(event) => onAnswerChange(`progress_comment:${row.task_id}`, event.target.value)} />
            </td>
          </tr>)}</tbody>
        </table>
        {!progressRows.length ? <p className="p-5 text-sm text-muted-foreground">Asnjë detyrë.</p> : null}
      </div>
    </section>
    <section className="space-y-3" aria-labelledby="m2-pm-due-today"><h2 id="m2-pm-due-today" className="text-lg font-bold">4. DET PM ME DUE DATE SOT</h2>
      <p className="text-sm text-muted-foreground">Të gjitha detyrat PM dhe AM/PM me Due Date në datën e raportit.</p>
      <div className="overflow-x-auto border">
        <table className="w-full min-w-[900px] border-collapse text-xs">
          <thead className="bg-slate-100"><tr>{["NR", ...common.map(([, title]) => title), "SIMBOLI", "TITULLI", "DUE DATE"].map((title) => <th key={title} className="border px-2 py-2 text-left whitespace-nowrap">{title}</th>)}</tr></thead>
          <tbody>{pmDueRows.map((row, index) => <tr key={row.task_id} style={{ background: row.deadline_important ? "#dc2626" : TASK_COLORS[row.status] || "white", color: row.deadline_important ? "white" : "black" }}>
            <td className="w-px whitespace-nowrap border p-2 align-top">{index + 1}</td>
            {common.map(([field]) => <td key={field} className="w-px whitespace-nowrap border p-2 align-top">{text(row, field)}</td>)}
            <td className="w-px whitespace-nowrap border p-2 align-top font-bold">{row.marker || "—"}</td>
            <td className="min-w-[280px] border p-2 align-top">{renderMarkedNoteContent(row.title)}{row.is_paused && <TaskPauseBadge reportLabel={row.pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}</td>
            <td className="w-px whitespace-nowrap border p-2 align-top">{reportDate(row.due_date)}</td>
          </tr>)}</tbody>
        </table>
        {!pmDueRows.length ? <p className="p-5 text-sm text-muted-foreground">Asnjë detyrë.</p> : null}
      </div>
    </section>
    {report.discord_delivery_slot ? <section className="space-y-3" aria-labelledby="m2-delivery">
      <h2 id="m2-delivery" className="text-lg font-bold">5. SA PER DOREZIM M2?</h2>
      <DiscordDeliveryTable rows={deliveryRows} slot={report.discord_delivery_slot} notes={answers} onNoteChange={onAnswerChange} disabled={disabled} />
    </section> : <section className="space-y-3" aria-labelledby="m2-delivery"><div className="flex flex-wrap items-center gap-3"><h2 id="m2-delivery" className="text-lg font-bold">5. SA PER DOREZIM M2?</h2>
      <span className="inline-flex items-center gap-2 rounded bg-slate-100 px-2 py-1 text-sm font-bold text-slate-900" aria-live="polite">SA/TOTALI: <span className="text-2xl font-extrabold tabular-nums">{deliveredCount}/{deliveryRows.length}</span></span></div>
      <p className="text-sm text-muted-foreground">Detyrat me simbolet M2 dhe M2/3, kur data e raportit është brenda intervalit start–due. Përgjigju për secilën detyrë në kolonën e fundit.</p>
      {renderTable(deliveryRows, true)}
    </section>}
    <section className="space-y-3" aria-labelledby="m2-pm-continuation">
      <h2 id="m2-pm-continuation" className="text-lg font-bold">6. A VAZHDOJNË DETYRAT NË PM?</h2>
      <p className="text-sm text-muted-foreground">Përgjigjet për detyrat e planifikuara në PM sot. Kërkesat për shtyrje në Discord ndryshojnë datat vetëm pas konfirmimit të Diellza Veliut.</p>
      {renderTable(report.data.pm_continuation || [], true, true)}
    </section>
    <section className="space-y-3" aria-labelledby="m2-reorganization">
      <h2 id="m2-reorganization" className="text-lg font-bold">{MANUAL_POINTS.reorganization}</h2>
      <MorningReorganization body={answers.reorganization || ""} reasons={report.data.reorganization_reasons ?? null}
        reportPath={`/m2-reporting-points/${report.id}`}
        showAllFollowUps legacyComment readOnly={disabled}
        maxLength={10000} onChange={(body) => onAnswerChange("reorganization", body)} />
    </section>
  </div>
}
