/**
 * Production API base support.
 *
 * In development the Vite proxy handles /api. On a static host, set
 * VITE_API_BASE_URL to the API origin. The /api prefix is stripped because
 * the FastAPI routes live at the root.
 */
const configuredBase = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '')

export const apiUrl = (path: string) => {
  if (!configuredBase) return path
  return `${configuredBase}${path.replace(/^\/api/, '')}`
}

if (configuredBase) {
  const nativeFetch = window.fetch.bind(window)
  window.fetch = ((input: RequestInfo | URL, init?: RequestInit) => {
    if (typeof input === 'string' && input.startsWith('/api/')) {
      const target = apiUrl(input)
      return nativeFetch(target, {
        ...init,
        credentials: init?.credentials || 'include'
      })
    }
    return nativeFetch(input, init)
  }) as typeof window.fetch
}
