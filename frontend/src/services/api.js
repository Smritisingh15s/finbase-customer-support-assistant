const BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

async function request(path, options) {
  let response
  try {
    response = await fetch(`${BASE}/api${path}`, options)
  } catch (error) {
    if (error.name === 'AbortError') throw error
    throw new Error("Can't reach FinBase Support. Check your connection and try again.")
  }
  if (response.status === 204) return null
  const body = await response.json().catch(() => null)
  if (!response.ok || !body) {
    throw new Error(
      typeof body?.detail === 'string' ? body.detail : "The server isn't responding. Try again in a minute.",
    )
  }
  return body
}

export const askQuestion = (question, conversationId, signal) =>
  request('/chat', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ question, conversation_id: conversationId }),
    signal,
  })

export const clearConversation = (id) => request(`/chat/${id}`, { method: 'DELETE' })

export const getHealth = () => request('/health')

export const documentUrl = (source) => `${BASE}${source.url}`
