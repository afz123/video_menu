// Lightweight native fetch client with error handling & auth token injection
const BASE_URL = '/api/v1';

/** Ошибка проверки полей приходит списком: показываем, что исправить, а не JSON. */
const describeFields = (detail) => {
  const fields = (Array.isArray(detail) ? detail : []).map((e) => e?.loc?.[e.loc.length - 1]).filter(Boolean);
  return fields.length ? `Проверьте значения: ${[...new Set(fields)].join(', ')}` : 'Проверьте введённые данные';
};

async function send(endpoint, options = {}) {
  const url = `${BASE_URL}${endpoint}`;
  const headers = { ...options.headers };

  if (!(options.body instanceof FormData)) {
    headers['Content-Type'] = 'application/json';
  }

  // Automatically attach Admin Bearer Token if logged in
  const token = typeof window !== 'undefined'
    ? (sessionStorage.getItem('admin_session_token') || localStorage.getItem('admin_session_token'))
    : null;

  if (token && !headers['Authorization']) {
    headers['Authorization'] = `Bearer ${token}`;
  }

  const response = await fetch(url, {
    ...options,
    headers
  });

  if (!response.ok) {
    let errorDetail = `Request failed: ${response.status} ${response.statusText}`;
    try {
      const errorJson = await response.json();
      if (errorJson.detail) {
        errorDetail = typeof errorJson.detail === 'string'
          ? errorJson.detail
          : describeFields(errorJson.detail);
      }
    } catch (_) {}
    const error = new Error(errorDetail);
    error.status = response.status;
    throw error;
  }

  return response;
}

async function request(endpoint, options) {
  const response = await send(endpoint, options);
  return response.status === 204 ? null : response.json();
}

export const api = {
  get: (endpoint) => request(endpoint, { method: 'GET' }),
  file: async (endpoint) => (await send(endpoint, { method: 'GET' })).blob(),
  post: (endpoint, body) => request(endpoint, {
    method: 'POST',
    body: body instanceof FormData ? body : JSON.stringify(body)
  }),
  put: (endpoint, body) => request(endpoint, {
    method: 'PUT',
    body: JSON.stringify(body)
  }),
  patch: (endpoint, body) => request(endpoint, {
    method: 'PATCH',
    body: body ? JSON.stringify(body) : undefined
  }),
  delete: (endpoint) => request(endpoint, { method: 'DELETE' })
};
