"use client"

import type { ReorganizationReason } from "@/components/report-reorganization-reasons"

import type { ReactNode } from "react"
import { MorningTaskFeedback, type TaskFeedback, type TaskFeedbackRow, type TaskFeedbackRows } from "@/components/morning-task-feedback"
import { EmailNoteDisclosure, EmailNoteIcon, EmailNoteKind, emailNoteTitleKind, isEmailNoteText, NoteEmailPreview, splitManualEmailNote } from "@/components/note-email-preview"
import type { NoteEmailPreview as EmailPreview } from "@/lib/types"
import { ReportNoteCell } from "@/components/report-note-attachments"
import { useResolvedReportNotes } from "@/components/report-px-note-actions"
import { Badge } from "@/components/ui/badge"
import { TaskPauseBadge } from "@/components/task-pause-field"
import { TaskOneHMarkerFromLabel } from "@/components/task-one-h-marker"
import { getPlainMarkedText, renderMarkedNoteContent } from "@/lib/note-markup"
import { DiscordDeliveryTable, reportDate, reportTime, ReportingTaskTable } from "@/components/m3-reporting-points-view"
import type { DeliverySlot, TaskRow as GaTaskRow } from "@/components/m3-reporting-points-view"
import { ClaudeSourceBadge } from "@/components/claude-source-badge"
import { MorningReorganization, REORGANIZATION_SECTION } from "@/components/morning-reorganization"

export { reportDate, reportTime }
export type ManualKey = "reorganization" | "reorganization_form"
export type ManualAnswers = Partial<Record<ManualKey, string>>

type AttendanceRow = { id: string; person: string; note?: string | null; from?: string; to?: string; start?: string; until?: string }
type NoteRow = { id: string; source?: string; author?: string; content: string; created_at: string; email_preview?: EmailPreview; from_claude?: boolean; claude_read?: boolean }
function PointNote({ note }: { note: NoteRow }) {
  if (note.email_preview) return <NoteEmailPreview email={note.email_preview} />
  const email = splitManualEmailNote(note.content)
  if (email) return <EmailNoteDisclosure title={email.title} sourceUrl={email.sourceUrl} kind={email.kind}>{renderMarkedNoteContent(email.body)}</EmailNoteDisclosure>
  const content = renderMarkedNoteContent(note.content)
  if (!isEmailNoteText(note.content)) return content
  return <div className="flex items-start gap-2"><EmailNoteIcon /><div className="min-w-0">
    {content}<EmailNoteKind kind={emailNoteTitleKind(note.content)} />
  </div></div>
}
type TaskRow = { id: string; is_paused?: boolean; pause_label?: string; title: string; status: string; created_at: string; start_date?: string | null; assignees?: string; department?: string; am_pm?: string; task_type?: string; marker?: string; planned_for?: string; from_claude?: boolean }
export type ReportingPointsReport = {
  id: string; report_date: string; subject: string; status: string
  manual_answers: ManualAnswers
  discord_delivery_slot?: DeliverySlot
  data: { reorganization_reasons?: ReorganizationReason[]; captured_until?: string; absences?: AttendanceRow[]; delays?: AttendanceRow[]; notes?: NoteRow[]; tasks?: TaskRow[]; ga_progress?: GaTaskRow[]; delivery?: GaTaskRow[]; postponed?: GaTaskRow[]; morning_task_body?: string; morning_task_draft_id?: string; morning_task_rows?: TaskFeedbackRows }
  generated_at: string | null; sent_at: string | null; last_error: string | null
}

const STATUS_COLORS: Record<string, string> = {
  TODO: "#FFC4ED", IN_PROGRESS: "#FFFF00", PAUSED: "#CBD5E1", DONE: "#C4FDC4",
  WAITING_CLIENT: "#E2C15B", WAITING_CONFIRMATION: "#CCFBF1",
}
const cellClass = "border border-black px-2 py-2 whitespace-pre-wrap break-words"
const taskTitle = (value: string) => getPlainMarkedText(value).split(/\r?\n/).find((line) => line.trim())?.trim() || "—"
const noteAuthorInitials = (value?: string) => {
  const name = value?.trim() || ""
  if (/^[A-Z]{1,4}$/.test(name)) return name
  return (name.match(/\p{L}+/gu) || []).map((part) => part[0]).join("").toUpperCase() || "—"
}

function Point({ id, title, count, description, children }: {
  id: string; title: string; count?: number; description?: string; children: ReactNode
}) {
  return <section className="overflow-hidden rounded-xl border bg-card" aria-labelledby={id}>
    <div className="border-b bg-slate-50 px-5 py-4">
      <div className="flex items-center gap-3"><h3 id={id} className="font-semibold text-slate-950">{title}</h3>{count != null ? <Badge variant="secondary">{count}</Badge> : null}</div>
      {description ? <p className="mt-1 text-xs text-muted-foreground">{description}</p> : null}
    </div>
    {children}
  </section>
}

function Grid({ labels, widths, rows, empty, name, compact = false, flexColumnIndex = widths.length - 1 }: {
  labels: string[]; widths: number[]; rows: { id: string; fill: string; cells: ReactNode[] }[]; empty: string; name: string; compact?: boolean; flexColumnIndex?: number
}) {
  if (!rows.length) return <p className="px-5 py-6 text-sm text-muted-foreground">{empty}</p>
  return <div className="mx-3 my-3 overflow-x-auto sm:mx-5"><table className="table-fixed border-collapse border border-black text-xs leading-5 text-slate-950" style={{ width: compact ? widths.reduce((sum, width) => sum + width, 0) : "100%", minWidth: widths.reduce((sum, width) => sum + width, 0) }} aria-label={name}>
    <colgroup>{widths.map((width, index) => <col key={index} style={index === flexColumnIndex ? undefined : { width }} />)}</colgroup>
    <thead className="bg-slate-200"><tr>{labels.map((label, index) => <th key={label} dir={index < 2 ? "ltr" : undefined} className={`border border-black px-2 py-1.5 text-left text-[11px] font-semibold ${index < 2 ? "align-bottom" : "align-top"}`}>{label}</th>)}</tr></thead>
    <tbody>{rows.map((row) => <tr key={row.id} style={{ backgroundColor: row.fill }}>
      {row.cells.map((cell, index) => <td key={index} dir={index < 2 ? "ltr" : undefined} className={`${cellClass} ${index < 2 ? "align-bottom text-left" : "align-top"} ${index === 0 ? "font-semibold" : ""}`}>{cell}</td>)}
    </tr>)}</tbody>
  </table></div>
}

function Attendance({ rows, kind }: { rows: AttendanceRow[]; kind: "absence" | "delay" }) {
  return <Grid name={kind === "absence" ? "Mungesat" : "Vonesat"} labels={["NR", "PERSONI", "ORA"]} widths={[32, 120, 120]} compact
    empty={kind === "absence" ? "Asnjë mungesë për këtë datë." : "Asnjë vonesë për këtë datë."}
    rows={rows.map((row, index) => ({ id: row.id, fill: kind === "absence" ? "#fee2e2" : "#fef3c7", cells: [
      index + 1, <strong key="person">{row.person}</strong>,
      kind === "absence" ? `${row.from || "08:00"}–${row.to || "23:00"}` : `${row.start || "08:00"}–${row.until || "09:00"}`,
    ] }))} />
}

function GaTaskGrid({ name, rows }: { name: string; rows: GaTaskRow[] }) {
  return <Grid name={name} labels={["NR", "KUSH", "DEP", "PRJK", "AM/PM", "LLOJI", "SIMBOLI", "TITULLI"]}
    widths={[32, 58, 55, 96, 65, 65, 60, 450]} empty="Asnjë detyrë."
    rows={rows.map((row, index) => ({
      id: row.task_id,
      fill: row.deadline_important ? "#dc2626" : STATUS_COLORS[row.status] || "#ffffff",
      cells: [index + 1, row.assignees || "—", row.department || "—", row.project || "—", row.am_pm || "—",
        row.task_type || "—", <TaskOneHMarkerFromLabel key="marker" label={row.marker} />, <strong key="title">{renderMarkedNoteContent(row.title)}{row.is_paused && <TaskPauseBadge reportLabel={row.pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}</strong>]
        .map((cell, column) => <span key={column} style={{ color: row.is_paused ? "inherit" : row.deadline_important ? "white" : "black" }}>{cell}</span>),
    }))} />
}

function Created({ rows, kind, onNoteResolved }: { rows: NoteRow[] | TaskRow[]; kind: "note" | "task"; onNoteResolved?: (id: string) => void }) {
  return <Grid name={kind === "note" ? "Notes të reja" : "Detyrat e reja"} flexColumnIndex={kind === "note" ? 2 : 5}
    labels={kind === "note" ? ["NR", "KUSH", "NOTE", "KRIJUAR"] : ["NR", "KUSH", "DEP", "AM/PM", "LLOJI", "DETYRA", "SIMBOLI", "PËR KUR", "KRIJUAR"]}
    widths={kind === "note" ? [32, 48, 510, 150] : [32, 58, 55, 65, 65, 510, 60, 100, 150]}
    empty={kind === "note" ? "Asnjë note e re në këtë interval." : "Asnjë detyrë e krijuar në këtë interval."}
    rows={rows.map((row, index) => ({ id: row.id, fill: kind === "note" ? "#dbeafe" : STATUS_COLORS[(row as TaskRow).status] || "#ffffff", cells: kind === "note" ? [
      index + 1, <strong key="author">{noteAuthorInitials((row as NoteRow).author)}</strong>,
      <div key="note" className="whitespace-pre-wrap">
        <ReportNoteCell text={<PointNote note={row as NoteRow} />} noteId={(row as NoteRow).source === "PX Notes" ? row.id : undefined} onNoteResolved={onNoteResolved} />
        {row.from_claude && <ClaudeSourceBadge read={(row as NoteRow).claude_read}
          label={(row as NoteRow).claude_read ? "Nga Claude · E lexuar" : "Nga Claude · E palexuar"} />}
      </div>,
      `${reportDate(row.created_at)} ${reportTime(row.created_at)}`,
    ] : [
      index + 1, (row as TaskRow).assignees || "—", (row as TaskRow).department || "—",
      (row as TaskRow).am_pm || "—", (row as TaskRow).task_type || "—",
      <strong key="task">{taskTitle((row as TaskRow).title)}{(row as TaskRow).is_paused && <TaskPauseBadge reportLabel={(row as TaskRow).pause_label} />}{row.from_claude && <> <ClaudeSourceBadge /></>}</strong>,
      <TaskOneHMarkerFromLabel key="marker" label={(row as TaskRow).marker} />,
      (row as TaskRow).planned_for || "—",
      `${reportDate(row.created_at)} ${reportTime(row.created_at)}`,
    ] }))} />
}

export function M1ReportingPointsView({ report, answers, disabled, onAnswerChange, onMorningTaskSave }: {
  report: ReportingPointsReport; answers: ManualAnswers; disabled: boolean
  onAnswerChange: (key: ManualKey, value: string) => void
  onMorningTaskSave?: (row: TaskFeedbackRow, edit: Partial<TaskFeedback>) => void
}) {
  const cutoffTime = report.data.captured_until ? reportTime(report.data.captured_until) : "08:30"
  const resolvedNotes = useResolvedReportNotes()
  const notes = (report.data.notes || []).filter(note => !resolvedNotes.ids.has(note.id))
  const tasks = report.data.tasks || []
  const todayTasks = tasks.filter((task) => task.start_date === report.report_date)
  const otherTasks = tasks.filter((task) => task.start_date !== report.report_date)
  return <div className="space-y-5">
    <div><h2 className="text-xl font-bold">PIKAT PËR RAPORTIM M1</h2><p className="mt-1 text-sm text-muted-foreground">Gjendja për {reportDate(report.report_date)} deri në {cutoffTime}.</p></div>
    <Point id="m1-absences" title="1. MUNGESA" count={(report.data.absences || []).length}><Attendance rows={report.data.absences || []} kind="absence" /></Point>
    <Point id="m1-delays" title="2. VONESA" count={(report.data.delays || []).length}><Attendance rows={report.data.delays || []} kind="delay" /></Point>
    <Point id="m1-postponed" title="3. DETYRAT E SHTYRA">
      {report.data.postponed?.length
        ? <ReportingTaskTable rows={report.data.postponed} kind="postponed" />
        : <p className="px-5 py-6 text-sm text-muted-foreground">Asnjë detyrë e shtyrë.</p>}
    </Point>
    <Point id="m1-notes" title="4. NOTES TË REJA?" count={notes.length} description={`Të krijuara nga dje 16:30 deri sot ${cutoffTime}.`}><Created rows={notes} kind="note" onNoteResolved={resolvedNotes.resolve} /></Point>
    <Point id="m1-tasks" title="5. DETYRA TË REJA TË KRIJUARA SOT?" count={tasks.length} description={`Të krijuara sot nga 00:00 deri në ${cutoffTime}.`}>
      {([
        ["1. TË KRIJUARA SOT ME START DATE SOT", todayTasks],
        ["2. TË KRIJUARA SOT ME START DATE NË DITË TJETËR", otherTasks],
      ] as const).map(([title, rows]) => <div key={title}>
        <div className="flex items-center gap-3 border-y bg-slate-50 px-5 py-3"><h4 className="text-sm font-semibold">{title}</h4><Badge variant="secondary">{rows.length}</Badge></div>
        {rows === otherTasks && rows.some((task) => !task.start_date) ? <p className="px-5 pt-3 text-xs text-muted-foreground">Përfshihen edhe detyrat pa Start Date.</p> : null}
        <Created rows={rows} kind="task" />
      </div>)}
    </Point>
    <Point id="m1-ga_progress" title="6. DET ME GA: PERSONALISHT DHE ME SIMBOLE F, GA"
      count={(report.data.ga_progress || []).length}
      description="Detyrat AM dhe AM/PM personale me GA ose me simbolet F/GA, brenda intervalit start–due.">
      <GaTaskGrid name="Detyrat me GA" rows={report.data.ga_progress || []} />
    </Point>
    <Point id="m1-morning-tasks" title="7. GA/HV/DV TASKS">
      {report.data.morning_task_body ? (
        <div className="px-5 py-4">
          <MorningTaskFeedback body={report.data.morning_task_body} rows={report.data.morning_task_rows}
            onSave={report.data.morning_task_draft_id ? onMorningTaskSave : undefined} />
        </div>
      ) : <p className="px-5 py-6 text-sm text-muted-foreground">S’ka draft të M1 Start of Day për këtë datë.</p>}
    </Point>
    <Point id="m1-delivery" title="8. SA PER DOREZIM M2?"
      count={report.discord_delivery_slot ? undefined : (report.data.delivery || []).length}
      description={report.discord_delivery_slot ? undefined : "Detyrat me simbolet M2 dhe M2/3, AM dhe PM, brenda intervalit start–due, si te M2."}>
      {report.discord_delivery_slot
        ? <DiscordDeliveryTable rows={report.data.delivery || []} slot={report.discord_delivery_slot} />
        : <GaTaskGrid name="Detyrat për dorëzim M2" rows={report.data.delivery || []} />}
    </Point>
    <Point id="m1-reorganization" title={`9. ${REORGANIZATION_SECTION}`}>
      <div className="px-5 pb-5">
        <MorningReorganization body={answers.reorganization_form ?? answers.reorganization ?? ""}
          reasons={report.data.reorganization_reasons ?? null} showAllFollowUps legacyComment
          reportPath={`/m1-reporting-points/${report.id}`}
          readOnly={disabled} maxLength={10000} onChange={(body) => onAnswerChange("reorganization_form", body)} />
      </div>
    </Point>
  </div>
}
