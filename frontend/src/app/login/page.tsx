"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { postSignIn, useAuth, type SignInChallenge, type SignInToken } from "@/lib/auth"
import { API_HTTP_URL } from "@/lib/config"
import { isHomeScreenApp, PX_NOTES_QUICK_URL } from "@/lib/px-notes-quick"

export default function LoginPage() {
  const router = useRouter()
  const { login, completeSignIn } = useAuth()

  const [email, setEmail] = React.useState("")
  const [password, setPassword] = React.useState("")
  const [submitting, setSubmitting] = React.useState(false)
  const [error, setError] = React.useState<string | null>(null)
  const [challenge, setChallenge] = React.useState<SignInChallenge | null>(null)
  const [setupCode, setSetupCode] = React.useState("")
  const [setupKey, setSetupKey] = React.useState("")
  const [code, setCode] = React.useState("")
  const [passkeyEnabled, setPasskeyEnabled] = React.useState(false)
  const [passkeyEnrollment, setPasskeyEnrollment] = React.useState<SignInToken | null>(null)

  React.useEffect(() => {
    if (typeof PublicKeyCredential === "undefined"
        || typeof PublicKeyCredential.parseRequestOptionsFromJSON !== "function"
        || typeof PublicKeyCredential.parseCreationOptionsFromJSON !== "function") return
    const controller = new AbortController()
    void fetch(`${API_HTTP_URL}/auth/features`, { cache: "no-store", signal: controller.signal })
      .then(async (res) => { if (res.ok) setPasskeyEnabled((await res.json()).passkeys === true) })
      .catch(() => undefined)
    return () => controller.abort()
  }, [])

  const openPrimeFlow = () => {
    const next = new URLSearchParams(window.location.search).get("next") || ""
    router.push(next.startsWith("/oauth/consent?") || next === "/mira/shenime-private"
      ? next : isHomeScreenApp() ? PX_NOTES_QUICK_URL : "/dashboard")
  }

  const run = async (action: () => Promise<void>) => {
    setError(null)
    setSubmitting(true)
    try {
      await action()
    } catch (cause) {
      const message = cause instanceof Error ? cause.message : "Sign-in failed"
      setError(message === "network_error" ? "PrimeFlow is temporarily unavailable. Try again." : message)
    } finally {
      setSubmitting(false)
    }
  }

  const onSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    void run(async () => {
      if (!challenge) {
        const result = await login(email, password)
        if ("challenge_id" in result) {
          setChallenge(result)
          setPassword("")
          return
        }
        openPrimeFlow()
        return
      }
      if (challenge.next_step === "setup" && !setupKey) {
        const data = await postSignIn<{ setup_key: string }>("factor/setup", {
          challenge_id: challenge.challenge_id, setup_code: setupCode,
        })
        setSetupCode("")
        setSetupKey(data.setup_key)
        return
      }
      const result = await postSignIn<SignInToken>("factor/verify", { challenge_id: challenge.challenge_id, code })
      await completeSignIn(result)
      setCode("")
      setSetupKey("")
      if (result.offer_passkey && passkeyEnabled) {
        setPasskeyEnrollment(result)
        return
      }
      openPrimeFlow()
    })
  }

  const signInWithPasskey = () => run(async () => {
    const data = await postSignIn<{ challenge_id: string; options: PublicKeyCredentialRequestOptionsJSON }>(
      "passkey/options", { email },
    )
    const credential = await navigator.credentials.get({ publicKey: PublicKeyCredential.parseRequestOptionsFromJSON(data.options) })
    if (!(credential instanceof PublicKeyCredential)) throw new Error("No passkey was selected")
    const result = await postSignIn<SignInToken>("passkey/login", {
      challenge_id: data.challenge_id, credential: credential.toJSON(),
    })
    await completeSignIn(result)
    openPrimeFlow()
  })

  const createPasskey = () => run(async () => {
    if (!passkeyEnrollment) return
    const token = passkeyEnrollment.access_token
    const data = await postSignIn<{ challenge_id: string; options: PublicKeyCredentialCreationOptionsJSON }>(
      "passkey/register-options", {}, token,
    )
    const credential = await navigator.credentials.create({ publicKey: PublicKeyCredential.parseCreationOptionsFromJSON(data.options) })
    if (!(credential instanceof PublicKeyCredential)) throw new Error("No passkey was created")
    await postSignIn<void>("passkey/register", { challenge_id: data.challenge_id, credential: credential.toJSON() }, token)
    openPrimeFlow()
  })

  const restart = () => {
    setChallenge(null)
    setError(null)
    setCode("")
    setSetupCode("")
    setSetupKey("")
  }

  return (
    <div className="flex min-h-screen items-center justify-center px-4">
      <Card className="w-full max-w-md">
        <CardHeader>
          <CardTitle>PrimeFlow</CardTitle>
        </CardHeader>
        <CardContent>
          {passkeyEnrollment ? (
            <div className="space-y-4">
              <p className="text-sm">Set up a passkey to sign in with your device instead of typing your password and code.</p>
              {error && <div role="alert" className="text-sm text-destructive">{error}</div>}
              <Button className="w-full" disabled={submitting} onClick={() => void createPasskey()}>Set up passkey</Button>
              <Button className="w-full" variant="outline" disabled={submitting} onClick={openPrimeFlow}>Continue</Button>
            </div>
          ) : <form onSubmit={onSubmit} className="space-y-4">
            {!challenge ? <>
            <div className="space-y-2">
              <Label htmlFor="email">Email</Label>
              <Input
                id="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
              />
            </div>
            <div className="space-y-2">
              <Label htmlFor="password">Password</Label>
              <Input
                id="password"
                type="password"
                autoComplete="current-password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                required
              />
            </div>
            </> : challenge.next_step === "setup" && !setupKey ? (
              <div className="space-y-2">
                <Label htmlFor="setup-code">Authenticator setup code</Label>
                <p className="text-sm">Enter the one-time setup code provided by your administrator.</p>
                <Input id="setup-code" value={setupCode} onChange={(e) => setSetupCode(e.target.value)} autoComplete="off" required />
              </div>
            ) : (
              <div className="space-y-2">
                {setupKey && <>
                  <p className="text-sm">Add this key to your authenticator app as a time-based key for PrimeFlow.</p>
                  <Input aria-label="Authenticator setup key" value={setupKey} readOnly />
                </>}
                {challenge.next_step === "email" && <p className="text-sm">Check {email} for your six-digit sign-in code.</p>}
                <Label htmlFor="authenticator-code">{challenge.next_step === "email" ? "Email code" : "Authenticator code"}</Label>
                <Input id="authenticator-code" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}"
                       maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} required />
              </div>
            )}
            {error ? <div role="alert" className="text-sm text-destructive">{error}</div> : null}
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? "Please wait…" : challenge ? "Continue" : "Sign in"}
            </Button>
            {challenge && <Button type="button" variant="outline" className="w-full" onClick={restart} disabled={submitting}>Start again</Button>}
            {!challenge && passkeyEnabled && <Button type="button" variant="outline" className="w-full"
              onClick={() => void signInWithPasskey()} disabled={submitting || !email}>Sign in with passkey</Button>}
          </form>}
        </CardContent>
      </Card>
    </div>
  )
}



