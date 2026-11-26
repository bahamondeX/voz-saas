import { createServerAuth } from '@oscarbahamonde/auth/server';
import { createError, defineEventHandler, getMethod, getRouterParam } from 'h3';

export default defineEventHandler(async (event) => {
  const config = useRuntimeConfig(event);
  if (String(config.obAuthEnabled) !== 'true') {
    throw createError({ statusCode: 404, statusMessage: 'OB Auth is disabled' });
  }

  const operation = getRouterParam(event, 'operation');
  if (!['login', 'callback', 'session', 'logout'].includes(operation ?? '')) {
    throw createError({ statusCode: 404 });
  }
  if (getMethod(event) !== (operation === 'logout' ? 'POST' : 'GET')) {
    throw createError({ statusCode: 405 });
  }

  const options = config.obAuth;
  let auth: ReturnType<typeof createServerAuth>;
  try {
    auth = createServerAuth(options);
  } catch {
    throw createError({ statusCode: 503, statusMessage: 'OB Auth is not configured' });
  }
  switch (operation) {
    case 'login': return auth.login(event);
    case 'callback': return auth.callback(event);
    case 'session': return {
      issuer: options.domain,
      clientId: options.clientId,
      session: await auth.getSession(event),
    };
    case 'logout': return auth.logout(event);
  }
});
