import type { ComponentProps, CSSProperties } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

export const PX_NOTE_ACTIONS = {
  close: {
    label: "Close",
    colors: {
      "--note-action-text": "oklch(50.8% 0.118 165.612)",
      "--note-action-border": "oklch(90.5% 0.093 164.15)",
      "--note-action-hover": "oklch(97.9% 0.021 166.113)",
    },
  },
  create: {
    label: "Create Task",
    colors: {
      "--note-action-text": "oklch(45.7% 0.24 277.023)",
      "--note-action-border": "oklch(87% 0.065 274.039)",
      "--note-action-hover": "oklch(96.2% 0.018 272.314)",
    },
  },
} as const

export type PxNoteAction = keyof typeof PX_NOTE_ACTIONS

export function PxNoteActionButton({ action, className, style, ...props }: {
  action: PxNoteAction
} & Omit<ComponentProps<typeof Button>, "variant" | "size" | "children">) {
  const { label, colors } = PX_NOTE_ACTIONS[action]
  return <Button
    type="button"
    variant="outline"
    size="sm"
    className={cn("h-7 border-[color:var(--note-action-border)] text-xs text-[color:var(--note-action-text)] hover:bg-[var(--note-action-hover)]", className)}
    style={{ ...colors, ...style } as CSSProperties}
    {...props}
  >{label}</Button>
}
