"use client"

import { AudioLines, Loader2, Mic, MicOff, Square } from "lucide-react"
import { Button } from "@/components/ui/button"

type Props = {
  phase: string; muted: boolean; error: string; audioBlocked: boolean
  onStart: () => void; onStop: () => void; onMute: () => void; onResume: () => void
  startLabel?: string
}

export function PxNotesMiraControls({ phase, muted, error, audioBlocked, onStart, onStop, onMute, onResume, startLabel }: Props) {
  const active = phase !== "idle"
  const StartIcon = startLabel ? AudioLines : Mic
  const label = startLabel ?? "Mira · Start"
  const actionLabel = audioBlocked && startLabel ? "Rikthe audion" : active && !audioBlocked ? (startLabel ? "Ndalo Mira" : "Stop") : label
  return <div className="flex max-w-full flex-wrap items-center gap-2" aria-label="Mira për PX Notes">
    <Button type="button" size="sm" className="h-11 gap-2" variant={active ? "default" : "outline"}
      onMouseDown={event => event.preventDefault()} onClick={audioBlocked ? onResume : active ? onStop : onStart}>
      {phase === "connecting" || phase === "working" ? <Loader2 className="size-4 animate-spin" /> : active ? <Square className="size-4" /> : <StartIcon className="size-4" />}
      {actionLabel}
    </Button>
    {active && <Button type="button" size="sm" className="h-11 gap-2" variant="outline" onMouseDown={event => event.preventDefault()}
      disabled={phase === "connecting"} onClick={onMute} aria-pressed={muted}>
      {muted ? <MicOff className="size-4" /> : <Mic className="size-4" />}{muted ? "Unmute" : "Mute"}
    </Button>}
    {active && phase !== "connecting" && <span className="text-xs text-muted-foreground" role="status">{muted ? "Në heshtje" : phase === "working" ? "Po shkruaj…" : "Po dëgjoj…"}</span>}
    {error && <p className="w-full text-xs text-destructive" role="alert">{error}</p>}
  </div>
}
