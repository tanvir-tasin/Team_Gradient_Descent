// One small fetch wrapper: adds the token, turns error bodies into readable messages.

const TOKEN_KEY = 'nrw.token'

export class ApiError extends Error {
  status: number
  code: string
  constructor(status: number, code: string, message: string) {
    super(message)
    this.status = status
    this.code = code
  }
}

export const tokenStore = {
  get: () => sessionStorage.getItem(TOKEN_KEY),
  set: (token: string) => sessionStorage.setItem(TOKEN_KEY, token),
  clear: () => sessionStorage.removeItem(TOKEN_KEY),
}

let onUnauthorized: () => void = () => {}
export function setUnauthorizedHandler(handler: () => void) {
  onUnauthorized = handler
}

async function parseError(reply: Response): Promise<ApiError> {
  let code = 'error'
  let message = `The server answered ${reply.status}. Try again.`
  try {
    const body = await reply.json()
    const detail = body?.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      code = detail.code ?? code
      message = detail.message ?? message
    } else if (Array.isArray(detail) && detail[0]?.msg) {
      message = detail[0].msg
    } else if (typeof body?.error === 'string') {
      message = body.error
    }
  } catch {
    // Not JSON: keep the generic message.
  }
  if (reply.status === 429) message = 'Too many sign-in attempts. Wait a minute and try again.'
  return new ApiError(reply.status, code, message)
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers)
  const token = tokenStore.get()
  if (token) headers.set('Authorization', `Bearer ${token}`)
  if (init.body && typeof init.body === 'string') headers.set('Content-Type', 'application/json')
  let reply: Response
  try {
    reply = await fetch(path, { ...init, headers })
  } catch {
    throw new ApiError(0, 'network', 'Cannot reach the server. Check the connection and try again.')
  }
  if (reply.status === 401 && token) {
    tokenStore.clear()
    onUnauthorized()
  }
  if (!reply.ok) throw await parseError(reply)
  return reply.status === 204 ? (undefined as T) : ((await reply.json()) as T)
}

export const get = <T>(path: string) => api<T>(path)
export const post = <T>(path: string, body: unknown = {}) =>
  api<T>(path, { method: 'POST', body: JSON.stringify(body) })

export async function signIn(username: string, password: string) {
  const reply = await fetch('/api/v1/auth/token', {
    method: 'POST',
    body: new URLSearchParams({ username, password }),
  }).catch(() => {
    throw new ApiError(0, 'network', 'Cannot reach the server. Check the connection and try again.')
  })
  if (!reply.ok) throw await parseError(reply)
  const body = await reply.json()
  tokenStore.set(body.access_token)
  return body.user
}

/** Download a file from an authenticated endpoint. */
export async function download(path: string, filename: string) {
  const reply = await fetch(path, { headers: { Authorization: `Bearer ${tokenStore.get()}` } })
  if (!reply.ok) throw await parseError(reply)
  const url = URL.createObjectURL(await reply.blob())
  const link = document.createElement('a')
  link.href = url
  link.download = filename
  link.click()
  URL.revokeObjectURL(url)
}

/** Upload one data file for an entity. The server validates every row and reports rejections. */
export function upload<T>(path: string, file: File) {
  const body = new FormData()
  body.append('file', file)
  return api<T>(path, { method: 'POST', body })
}
