export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const headers: Record<string, string> = {'X-Tracker-Write': '1', ...(init?.headers as Record<string, string> | undefined)};
  if (init?.body && !headers['Content-Type']) headers['Content-Type'] = 'application/json';
  const res = await fetch(path, {...init, headers});
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new Error(data.detail || data.error || 'Request failed');
  return data as T;
}