import { FileText, Folder } from "lucide-react"

export function KnowledgeDestination({ path, folder = false, label = "Destinacioni i propozuar", note }: {
  path: string; folder?: boolean; label?: string; note?: string
}) {
  const Icon = folder ? Folder : FileText
  return (
    <div className="space-y-1 rounded-md border bg-muted/25 p-3 text-sm">
      <p className="font-medium">{label}</p>
      <div className="flex min-w-0 items-start gap-2 font-mono text-xs text-muted-foreground">
        <Icon className="size-4 shrink-0" aria-hidden="true" />
        <span className="wrap-anywhere" dir="ltr">{path.split("/").map((segment, index) => (
          <span key={index}>{index > 0 ? <span className="mx-0.5">/</span> : null}{segment}</span>
        ))}</span>
      </div>
      {note ? <p className="text-xs text-muted-foreground">{note}</p> : null}
    </div>
  )
}
