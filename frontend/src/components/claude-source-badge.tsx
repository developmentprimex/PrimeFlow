import { Badge } from "@/components/ui/badge"
import { CLAUDE_SOURCE_LABEL } from "@/lib/task-source"

export function ClaudeSourceBadge({ label = CLAUDE_SOURCE_LABEL }: { label?: string }) {
  return (
    <Badge variant="outline" className="rounded-full border-sky-300 bg-sky-50 px-1.5 text-[10px] font-semibold text-sky-900 print:[print-color-adjust:exact]">
      {label}
    </Badge>
  )
}
