import { useEffect, useState } from 'react'

type Health = 'checking' | 'ready' | 'unavailable'

export function App() {
  const [health, setHealth] = useState<Health>('checking')

  useEffect(() => {
    const controller = new AbortController()

    async function checkHealth() {
      try {
        const response = await fetch('/api/v1/health', { signal: controller.signal })
        const result = response.ok ? await response.json() : null
        if (!controller.signal.aborted) {
          setHealth(result?.status === 'ok' && result?.database === 'reachable' ? 'ready' : 'unavailable')
        }
      } catch {
        if (!controller.signal.aborted) setHealth('unavailable')
      }
    }

    void checkHealth()
    return () => controller.abort()
  }, [])

  const status = {
    checking: 'Checking API and database…',
    ready: 'API and database connected',
    unavailable: 'API or database unavailable',
  }[health]

  return (
    <main className="grid min-h-screen place-items-center bg-paper px-6 py-16 text-ink">
      <section className="w-full max-w-xl border-y border-ink/20 py-10 sm:py-12">
        <h1 className="font-serif text-5xl tracking-tight sm:text-6xl">Lecturer Agent</h1>
        <p className="mt-4 text-base text-ink/80">Shared application foundation</p>
        <p aria-live="polite" className="mt-8 font-medium">{status}</p>
        <a className="mt-4 inline-block font-semibold text-accent underline underline-offset-4" href="/docs">
          Open API documentation
        </a>
      </section>
    </main>
  )
}
