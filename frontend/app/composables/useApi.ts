import { navigateTo } from '#imports';
export async function api<T = any>(path: string, options: { method?: string; body?: unknown } = {}): Promise<T> {
  const csrf = document.cookie.split('; ').find(v => v.startsWith('voz_csrf='))?.slice(9) || '';
  const response = await fetch('/api/v1/' + path, {
    method: options.method || (options.body === undefined ? 'GET' : 'POST'),
    credentials: 'same-origin',
    headers: { ...(options.body === undefined ? {} : { 'Content-Type': 'application/json' }), 'X-CSRF-Token': decodeURIComponent(csrf) },
    ...(options.body === undefined ? {} : { body: JSON.stringify(options.body) }),
  });
  const data: any = await response.json().catch(() => ({ detail: 'El servicio no está disponible. Inténtalo en unos minutos.' }));
  if (!response.ok) {
    if (response.status === 401 && path !== 'auth/login') {
      await navigateTo('/acceder');
    }
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Revisa los datos del formulario.');
  }
  return data as T;
}
