import { Badge } from "@/components/ui/badge"
import { CLAUDE_SOURCE_LABEL } from "@/lib/task-source"

export function ClaudeSourceBadge({ label = CLAUDE_SOURCE_LABEL, read }: { label?: string; read?: boolean }) {
  return (
    <Badge variant="outline" className={`rounded-full px-1.5 text-[10px] font-semibold print:[print-color-adjust:exact] ${
      read ? "border-slate-300 bg-slate-50 text-slate-700" : "border-sky-300 bg-sky-50 text-sky-900"
    }`}>
      {label}
    </Badge>
  )
}
