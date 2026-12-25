"use client"

import * as React from "react"
import { Snowflake } from "lucide-react"

import { cn } from "@/lib/utils"

// The winter look. Set to false after the holidays to turn it off for everyone.
export const WINTER_MODE = true

const STORAGE_KEY = "primeflow-winter-snow"
const FLAKE_COUNT = 140
const BANK_MAX = 22 // px: the snowbank at the bottom never grows taller, so it never hides the page.
const BANK_STEP = 6 // px between the snowbank's points
const SLEIGH_EVERY_MS = 45_000

type Flake = {
  x: number
  y: number
  r: number
  speed: number
  sway: number
  phase: number
  spin: number
  angle: number
  vx: number
  crystal: boolean
}

function newFlake(width: number, height: number, top = false): Flake {
  const r = 0.6 + Math.random() * 1.6
  return {
    x: Math.random() * width,
    y: top ? -10 - Math.random() * 40 : Math.random() * height,
    r,
    speed: 0.45 + r * 0.3 + Math.random() * 0.3,
    sway: 0.3 + Math.random() * 0.8,
    phase: Math.random() * Math.PI * 2,
    spin: (Math.random() - 0.5) * 0.02,
    angle: Math.random() * Math.PI,
    vx: 0,
    crystal: r > 1.8,
  }
}

// A six-armed crystal with small side branches, for the larger flakes.
function drawCrystal(ctx: CanvasRenderingContext2D, f: Flake) {
  const arm = f.r * 1.7
  ctx.save()
  ctx.translate(f.x, f.y)
  ctx.rotate(f.angle)
  ctx.lineWidth = Math.max(0.6, f.r * 0.3)
  ctx.lineCap = "round"
  ctx.beginPath()
  for (let i = 0; i < 6; i += 1) {
    ctx.rotate(Math.PI / 3)
    ctx.moveTo(0, 0)
    ctx.lineTo(0, -arm)
    ctx.moveTo(0, -arm * 0.55)
    ctx.lineTo(arm * 0.28, -arm * 0.8)
    ctx.moveTo(0, -arm * 0.55)
    ctx.lineTo(-arm * 0.28, -arm * 0.8)
  }
  ctx.stroke()
  ctx.restore()
}

export function WinterMode() {
  const canvasRef = React.useRef<HTMLCanvasElement>(null)
  const [enabled, setEnabled] = React.useState(true)
  const [ready, setReady] = React.useState(false)

  React.useEffect(() => {
    setEnabled(window.localStorage.getItem(STORAGE_KEY) !== "off")
    setReady(true)
  }, [])

  function toggle() {
    setEnabled((on) => {
      window.localStorage.setItem(STORAGE_KEY, on ? "off" : "on")
      return !on
    })
  }

  React.useEffect(() => {
    if (!ready || !enabled) return
    const canvas = canvasRef.current
    const ctx = canvas?.getContext("2d")
    if (!canvas || !ctx) return
    const reduceMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches

    let width = 0
    let height = 0
    let flakes: Flake[] = []
    let bank: number[] = []
    const mouse = { x: -9999, y: -9999 }
    let wind = 0
    let windTarget = 0
    let frame = 0
    let raf = 0
    let lastSleigh = performance.now() - SLEIGH_EVERY_MS + 6_000 // first sleigh a few seconds after opening
    let sleigh: { x: number; y: number; dir: 1 | -1; t: number } | null = null
    const sparkles: { x: number; y: number; life: number }[] = []

    function resize() {
      const dpr = Math.min(window.devicePixelRatio || 1, 2)
      width = window.innerWidth
      height = window.innerHeight
      canvas!.width = width * dpr
      canvas!.height = height * dpr
      canvas!.style.width = `${width}px`
      canvas!.style.height = `${height}px`
      ctx!.setTransform(dpr, 0, 0, dpr, 0, 0)
      const count = reduceMotion ? 40 : Math.round(FLAKE_COUNT * Math.min(1.4, Math.max(0.5, width / 1400)))
      flakes = Array.from({ length: count }, () => newFlake(width, height))
      const points = Math.ceil(width / BANK_STEP) + 2
      bank = Array.from({ length: points }, (_, i) => bank[i] ?? 0)
    }

    const onMove = (e: PointerEvent) => {
      mouse.x = e.clientX
      mouse.y = e.clientY
    }
    const onLeave = () => {
      mouse.x = -9999
      mouse.y = -9999
    }

    function colors() {
      const dark = document.documentElement.classList.contains("dark")
      return dark
        ? { flake: "rgba(255,255,255,0.9)", bankTop: "rgba(255,255,255,0.95)", bankBottom: "rgba(214,230,248,0.85)", edge: "rgba(160,195,235,0.6)" }
        : { flake: "rgba(120,170,225,0.75)", bankTop: "rgba(255,255,255,0.98)", bankBottom: "rgba(225,238,252,0.95)", edge: "rgba(150,190,232,0.8)" }
    }

    function drawBank(c: ReturnType<typeof colors>) {
      if (!bank.some((h) => h > 0.3)) return
      const gradient = ctx!.createLinearGradient(0, height - BANK_MAX, 0, height)
      gradient.addColorStop(0, c.bankTop)
      gradient.addColorStop(1, c.bankBottom)
      ctx!.beginPath()
      ctx!.moveTo(0, height)
      for (let i = 0; i < bank.length; i += 1) ctx!.lineTo(i * BANK_STEP, height - bank[i])
      ctx!.lineTo(width, height)
      ctx!.closePath()
      ctx!.fillStyle = gradient
      ctx!.fill()
      ctx!.beginPath()
      for (let i = 0; i < bank.length; i += 1) {
        const y = height - bank[i]
        if (i === 0) ctx!.moveTo(0, y)
        else ctx!.lineTo(i * BANK_STEP, y)
      }
      ctx!.strokeStyle = c.edge
      ctx!.lineWidth = 1
      ctx!.stroke()
    }

    function drawSleigh(now: number) {
      if (!sleigh) {
        if (reduceMotion || now - lastSleigh < SLEIGH_EVERY_MS) return
        const dir = Math.random() < 0.5 ? 1 : -1
        sleigh = { x: dir === 1 ? -220 : width + 220, y: 70 + Math.random() * Math.min(160, height * 0.2), dir, t: 0 }
        lastSleigh = now
      }
      sleigh.t += 1
      sleigh.x += sleigh.dir * 2.6
      const y = sleigh.y + Math.sin(sleigh.t / 22) * 10
      ctx!.save()
      ctx!.translate(sleigh.x, y)
      // The emoji face left; mirror them when the sleigh flies to the right.
      if (sleigh.dir === 1) ctx!.scale(-1, 1)
      ctx!.font = "26px 'Segoe UI Emoji','Apple Color Emoji','Noto Color Emoji',sans-serif"
      ctx!.textBaseline = "middle"
      ctx!.fillText("🦌🦌🛷🎅", 0, 0)
      ctx!.restore()
      if (sleigh.t % 3 === 0) sparkles.push({ x: sleigh.x - sleigh.dir * 10, y: y + 8, life: 1 })
      if (sleigh.x < -260 || sleigh.x > width + 260) sleigh = null
    }

    function drawSparkles() {
      for (let i = sparkles.length - 1; i >= 0; i -= 1) {
        const s = sparkles[i]
        s.life -= 0.02
        s.y += 0.6
        if (s.life <= 0) {
          sparkles.splice(i, 1)
          continue
        }
        ctx!.fillStyle = `rgba(255, 200, 60, ${s.life})`
        ctx!.beginPath()
        ctx!.arc(s.x + Math.sin(s.life * 12) * 3, s.y, 1.6 * s.life + 0.4, 0, Math.PI * 2)
        ctx!.fill()
      }
    }

    function tick(now: number) {
      frame += 1
      if (frame % 240 === 0) windTarget = (Math.random() - 0.5) * 1.4
      wind += (windTarget - wind) * 0.01
      const c = colors()
      ctx!.clearRect(0, 0, width, height)
      ctx!.fillStyle = c.flake
      ctx!.strokeStyle = c.flake

      for (const f of flakes) {
        // The pointer blows the flakes near it away.
        const dx = f.x - mouse.x
        const dy = f.y - mouse.y
        const dist2 = dx * dx + dy * dy
        if (dist2 < 90 * 90) {
          const push = (1 - Math.sqrt(dist2) / 90) * 1.6
          f.vx += (dx >= 0 ? 1 : -1) * push
          f.y -= push * 0.6
        }
        f.vx *= 0.94
        f.phase += 0.012
        f.angle += f.spin
        f.x += Math.sin(f.phase) * f.sway * 0.5 + wind * (0.4 + f.r * 0.2) + f.vx
        f.y += f.speed

        const index = Math.max(0, Math.min(bank.length - 1, Math.round(f.x / BANK_STEP)))
        if (f.y >= height - bank[index]) {
          // Land on the snowbank and let it grow a little, smoothed across its neighbours.
          for (let k = -2; k <= 2; k += 1) {
            const j = index + k
            if (j >= 0 && j < bank.length) bank[j] = Math.min(BANK_MAX, bank[j] + f.r * 0.05 * (3 - Math.abs(k)) / 3)
          }
          Object.assign(f, newFlake(width, height, true))
          continue
        }
        if (f.x < -20) f.x = width + 20
        else if (f.x > width + 20) f.x = -20

        if (f.crystal) drawCrystal(ctx!, f)
        else {
          ctx!.beginPath()
          ctx!.arc(f.x, f.y, f.r, 0, Math.PI * 2)
          ctx!.fill()
        }
      }

      // The snowbank settles slowly, so it stays a thin drift.
      if (frame % 30 === 0) for (let i = 0; i < bank.length; i += 1) bank[i] = Math.max(0, bank[i] - 0.04)

      drawBank(c)
      drawSleigh(now)
      drawSparkles()
      raf = window.requestAnimationFrame(tick)
    }

    const onVisibility = () => {
      window.cancelAnimationFrame(raf)
      if (!document.hidden) raf = window.requestAnimationFrame(tick)
    }

    resize()
    window.addEventListener("resize", resize)
    window.addEventListener("pointermove", onMove, { passive: true })
    document.addEventListener("pointerleave", onLeave)
    document.addEventListener("visibilitychange", onVisibility)
    raf = window.requestAnimationFrame(tick)
    return () => {
      window.cancelAnimationFrame(raf)
      window.removeEventListener("resize", resize)
      window.removeEventListener("pointermove", onMove)
      document.removeEventListener("pointerleave", onLeave)
      document.removeEventListener("visibilitychange", onVisibility)
    }
  }, [enabled, ready])

  if (!WINTER_MODE || !ready) return null

  return (
    <>
      {enabled && (
        <canvas ref={canvasRef} aria-hidden="true" className="pointer-events-none fixed inset-0 z-[90] print:hidden" />
      )}
      <button
        type="button"
        onClick={toggle}
        title={enabled ? "Ndal borën" : "Lësho borën"}
        aria-label={enabled ? "Ndal borën" : "Lësho borën"}
        aria-pressed={enabled}
        className={cn(
          "fixed right-4 bottom-4 z-[95] flex size-9 items-center justify-center rounded-full border shadow-md transition-all print:hidden",
          "hover:scale-110 hover:shadow-lg",
          enabled ? "bg-sky-500 text-white border-sky-400" : "bg-background text-sky-500",
        )}
      >
        <Snowflake className={cn("size-5", enabled && "animate-[spin_8s_linear_infinite]")} />
      </button>
    </>
  )
}
