type FieldIssue = { loc: (string | number)[]; msg: string }

export class ApiError extends Error {
  constructor(public status: number, public detail: string | FieldIssue[]) {
    super(typeof detail === 'string' ? detail : 'Check the highlighted fields and try again.')
  }

  get fields() {
    if (typeof this.detail === 'string') return {}
    return Object.fromEntries(this.detail.map(item => [String(item.loc.at(-1)), item.msg]))
  }
}

export async function apiJson<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  if (init.body && !(init.body instanceof FormData) && !headers.has('Content-Type')) headers.set('Content-Type', 'application/json')
  const response = await fetch('/api/v1' + path, { ...init, headers, credentials: 'same-origin', cache: 'no-store' })
  if (!response.ok) {
    if (response.status === 401 && !path.startsWith('/auth/')) {
      window.dispatchEvent(new Event('lecturer-agent-session-expired'))
    }
    const data = await response.json().catch(() => null)
    throw new ApiError(response.status, data?.detail ?? `The server returned HTTP ${response.status}.`)
  }
  return response.status === 204 ? undefined as T : await response.json() as T
}

export function errorMessage(error: unknown) {
  return error instanceof ApiError ? error.message : 'The server could not be reached. Try again.'
}
