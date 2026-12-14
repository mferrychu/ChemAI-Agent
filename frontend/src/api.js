const SESSION_KEY = 'chemai.session';

function restore() {
  try {
    const value = JSON.parse(localStorage.getItem(SESSION_KEY));
    return value?.user?.role && value.access_token && value.refresh_token ? value : null;
  } catch {
    return null;
  }
}

let session = restore();
let pendingRenewal;
const listeners = new Set();

export function getSession() {
  return session;
}

export function subscribe(listener) {
  listeners.add(listener);
  return () => listeners.delete(listener);
}

function setSession(value) {
  session = value;
  if (value) localStorage.setItem(SESSION_KEY, JSON.stringify(value));
  else localStorage.removeItem(SESSION_KEY);
  for (const listener of listeners) listener();
}

export function logout() {
  setSession(null);
}

async function send(path, options, token, stream) {
  const headers = new Headers(options.headers);
  if (options.body) headers.set('Content-Type', 'application/json');
  if (token) headers.set('Authorization', 'Bearer ' + token);
  let response;
  try {
    response = await fetch(path, { ...options, headers });
  } catch {
    throw new Error('连接失败，请检查服务后重试');
  }
  if (stream && response.ok && response.headers.get('content-type')?.startsWith('text/event-stream')) return response;
  const result = await response.json().catch(() => null);
  if (!response.ok || !result?.success) {
    throw Object.assign(new Error(result?.error?.message ?? '请求失败，请重试'), {
      status: response.status,
      code: result?.error?.code,
    });
  }
  return result.data;
}

export async function login(credentials) {
  setSession(await send('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(credentials),
  }));
}

async function renew(previous) {
  const sameSession = () => session?.refresh_token === previous.refresh_token;
  if (!sameSession()) throw new Error('登录已结束，请重新登录');
  if (session.access_token !== previous.access_token) return session.access_token;

  if (pendingRenewal?.refreshToken !== previous.refresh_token) {
    const renewal = {
      refreshToken: previous.refresh_token,
      promise: send('/api/auth/refresh', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: previous.refresh_token }),
      }).then(({ access_token }) => {
        if (!sameSession()) throw new Error('登录已结束，请重新登录');
        setSession({ ...session, access_token });
        return access_token;
      }).catch((error) => {
        if (sameSession()) logout();
        throw error;
      }).finally(() => {
        if (pendingRenewal === renewal) pendingRenewal = undefined;
      }),
    };
    pendingRenewal = renewal;
  }
  return pendingRenewal.promise;
}

function isExpiredAccess(error) {
  return error.status === 401 && error.code === 'ACCESS_TOKEN_EXPIRED';
}

export async function request(path, options = {}, { stream = false } = {}) {
  const previous = session;
  try {
    return await send(path, options, previous?.access_token, stream);
  } catch (error) {
    if (!previous || !isExpiredAccess(error)) throw error;
  }
  const token = await renew(previous);
  try {
    return await send(path, options, token, stream);
  } catch (error) {
    if (isExpiredAccess(error) && session?.refresh_token === previous.refresh_token && session.access_token === token) {
      logout();
    }
    throw error;
  }
}
