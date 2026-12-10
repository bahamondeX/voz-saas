import { navigateTo } from '#imports';
export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

export async function apiResponse(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<Response> {
  const csrf = document.cookie.split('; ').find(v => v.startsWith('voz_csrf='))?.slice(9) || '';
  const multipart = options.body instanceof FormData;
  const response = await fetch('/api/v1/' + path, {
    method: options.method || (options.body === undefined ? 'GET' : 'POST'),
    credentials: 'same-origin',
    signal: options.signal,
    headers: { ...(options.body === undefined || multipart ? {} : { 'Content-Type': 'application/json' }), 'X-CSRF-Token': decodeURIComponent(csrf), 'X-VOZ-Request': '1' },
    body: multipart ? options.body as FormData : JSON.stringify(options.body),
  });
  if (!response.ok) {
    const data = await response.json().catch(() => ({ detail: 'El servicio no está disponible. Inténtalo en unos minutos.' }));
    if (response.status === 401 && !path.startsWith('auth/')) {
      await navigateTo('/acceder');
    }
    throw new ApiError(typeof data?.detail === 'string' ? data.detail : 'Revisa los datos del formulario.', response.status);
  }
  return response;
}

export async function api<T = any>(path: string, options: { method?: string; body?: unknown; signal?: AbortSignal } = {}): Promise<T> {
  const response = await apiResponse(path, options);
  return response.json().catch(() => ({ detail: 'El servicio no está disponible. Inténtalo en unos minutos.' }));
}
