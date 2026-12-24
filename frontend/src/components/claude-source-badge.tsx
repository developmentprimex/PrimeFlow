import { Badge } from "@/components/ui/badge"
import { CLAUDE_SOURCE_LABEL } from "@/lib/task-source"

export function ClaudeSourceBadge({ label = CLAUDE_SOURCE_LABEL, read }: { label?: string; read?: boolean }) {
  return (
    <Badge variant="outline" data-claude-source="true" data-read={read} className="claude-origin">
      {label}
    </Badge>
  )
}
