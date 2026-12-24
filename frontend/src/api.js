export const API_BASE = (import.meta.env.VITE_API_BASE || 'http://localhost:8000').replace(/\/$/, '');

export async function apiFetch(path, { token, method = 'GET', body } = {}) {
  const headers = {};
  if (token) headers.Authorization = `Bearer ${token}`;
  if (body !== undefined) headers['Content-Type'] = 'application/json';

  const res = await fetch(`${API_BASE}${path}`, {
    method,
    headers,
    body: body !== undefined ? JSON.stringify(body) : undefined,
  });

  const text = await res.text();
  let data = null;
  try {
    data = text ? JSON.parse(text) : null;
  } catch {
    data = text;
  }
  if (!res.ok) {
    const detail = data && typeof data === 'object' ? data.detail || JSON.stringify(data) : data;
    throw new Error(typeof detail === 'string' ? detail : `Request failed (${res.status})`);
  }
  return data;
}

export const createEvalToken = (profile) =>
  apiFetch('/api/eval/token', { method: 'POST', body: profile });

export const signup = (payload) =>
  apiFetch('/api/auth/signup', { method: 'POST', body: payload });

export const login = (email, password) =>
  apiFetch('/api/auth/login', { method: 'POST', body: { email, password } });

export const getMe = (token) => apiFetch('/api/me', { token });

export const updateProfile = (token, patch) =>
  apiFetch('/api/me', { token, method: 'PATCH', body: patch });

export const getCart = (token) => apiFetch('/api/cart', { token });

export const clearCart = (token) => apiFetch('/api/cart', { token, method: 'DELETE' });

export const previewOrder = (token) => apiFetch('/api/orders/preview', { token, method: 'POST' });

export const placeOrder = (token, confirmationId, budgetConfirmed = false) =>
  apiFetch('/api/orders/place', {
    token,
    method: 'POST',
    body: { confirmation_id: confirmationId, budget_confirmed: budgetConfirmed },
  });

export const getOrder = (token, orderId) => apiFetch(`/api/orders/${orderId}`, { token });

export const listOrders = (token, limit = 10) =>
  apiFetch(`/api/orders?limit=${limit}`, { token });

export const cancelOrder = (token, orderId) =>
  apiFetch(`/api/orders/${orderId}/cancel`, { token, method: 'POST' });

/**
 * G3: Stream GET /api/orders/{orderId}/stream (SSE) for live order status updates.
 * Returns an AbortController to stop tracking.
 */
export function streamOrderStatus({ token, orderId, onEvent, onError }) {
  const controller = new AbortController();
  (async () => {
    try {
      const res = await fetch(`${API_BASE}/api/orders/${encodeURIComponent(orderId)}/stream`, {
        headers: {
          Authorization: `Bearer ${token}`,
          Accept: 'text/event-stream',
        },
        signal: controller.signal,
      });
      if (!res.ok) {
        const text = await res.text();
        throw new Error(`Order tracking failed (${res.status}): ${text}`);
      }
      if (!res.body) throw new Error('Streaming response body unavailable');

      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      let buffer = '';
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buffer += decoder.decode(value, { stream: true });
        let splitIndex;
        while ((splitIndex = buffer.indexOf('\n\n')) !== -1) {
          const block = buffer.slice(0, splitIndex);
          buffer = buffer.slice(splitIndex + 2);
          for (const line of block.split(/\r?\n/)) {
            if (line.startsWith('data:')) {
              const payload = line.slice(5).trim();
              if (payload) {
                try {
                  onEvent(JSON.parse(payload));
                } catch {
                  onEvent({ type: 'error', message: `Malformed SSE event: ${payload}` });
                }
              }
            }
          }
        }
      }
    } catch (e) {
      if (e.name !== 'AbortError' && onError) onError(e);
    }
  })();
  return controller;
}

export const getPreferences = (token) => apiFetch('/api/preferences', { token });

export const setPreference = (token, key, value) =>
  apiFetch('/api/preferences', { token, method: 'POST', body: { key, value } });

export const deletePreference = (token, key) =>
  apiFetch(`/api/preferences/${encodeURIComponent(key)}`, { token, method: 'DELETE' });

/**
 * Stream POST /api/agent/chat (SSE) and invoke onEvent for each parsed data event.
 * Uses fetch + ReadableStream because browser EventSource only supports GET.
 */
export async function streamAgentChat({ token, messages, onEvent, signal }) {
  const res = await fetch(`${API_BASE}/api/agent/chat`, {
    method: 'POST',
    headers: {
      Authorization: `Bearer ${token}`,
      'Content-Type': 'application/json',
      Accept: 'text/event-stream',
    },
    body: JSON.stringify({ messages }),
    signal,
  });

  if (!res.ok) {
    const text = await res.text();
    let detail = text;
    try {
      const j = JSON.parse(text);
      detail = j.detail || text;
    } catch {
      /* keep raw text */
    }
    throw new Error(typeof detail === 'string' ? detail : `Chat failed (${res.status})`);
  }
  if (!res.body) throw new Error('Streaming response body unavailable');

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = '';

  while (true) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // SSE events are separated by a blank line.
    let splitIndex;
    while ((splitIndex = buffer.indexOf('\n\n')) !== -1) {
      const block = buffer.slice(0, splitIndex);
      buffer = buffer.slice(splitIndex + 2);
      for (const line of block.split(/\r?\n/)) {
        if (line.startsWith('data:')) {
          const payload = line.slice(5).trim();
          if (payload) {
            try {
              onEvent(JSON.parse(payload));
            } catch {
              onEvent({ type: 'error', message: `Malformed SSE event: ${payload}` });
            }
          }
        }
      }
    }
  }
}
