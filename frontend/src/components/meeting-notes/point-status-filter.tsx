import { meetingTranslator } from "@/lib/meeting-notes-language"
import { PICKABLE_STATUSES, STATUS_STYLE, type MeetingPointStatusFilter } from "@/lib/meeting-notes"

const OPTIONS = [
  ["all", "Të gjitha"],
  ["open", "Të hapura"],
  ["closed", "Të mbyllura"],
] as const

export function PointStatusFilter({ english, value, onChange }: {
  english: boolean
  value: MeetingPointStatusFilter
  onChange: (value: MeetingPointStatusFilter) => void
}) {
  const t = meetingTranslator(english)

  return <label className="grid w-fit gap-1 text-xs font-medium">
    {t("Pikat e takimit")}
    <select className="h-9 rounded-md border bg-background px-2 text-sm" value={value}
      onChange={(event) => onChange(event.currentTarget.value as MeetingPointStatusFilter)}>
      {OPTIONS.map(([key, label]) => <option key={key} value={key}>{t(label)}</option>)}
      <optgroup label={english ? "Status" : "Statusi"}>
        {PICKABLE_STATUSES.map((status) => <option key={status} value={status}>
          {english && status === "WAITING_CLIENT" ? "WAITING" : STATUS_STYLE[status].label}
        </option>)}
      </optgroup>
    </select>
  </label>
}
