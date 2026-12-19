const KEY = 'savemate_password';

export const getPassword = () => localStorage.getItem(KEY) ?? '';
export const setPassword = (value: string) =>
  value ? localStorage.setItem(KEY, value) : localStorage.removeItem(KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message);
  }
}

export async function api<T>(path: string, method = 'GET', password = getPassword()): Promise<T> {
  let res: Response;
  try {
    res = await fetch(`/api/${path}`, { method, headers: { Authorization: `Bearer ${password}` } });
  } catch {
    throw new ApiError(0, 'Cannot reach the server. Check your connection.');
  }
  const body = await res.json().catch(() => null);
  if (!res.ok || body === null) {
    throw new ApiError(res.status, body?.detail ?? `The server API failed (HTTP ${res.status}). Check the Vercel logs.`);
  }
  return body as T;
}
