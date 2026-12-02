export class ApiError extends Error {
  status: number;
  gateErrors: string[];
  constructor(message: string, status: number, gateErrors: string[] = []) {
    super(message);
    this.status = status;
    this.gateErrors = gateErrors;
  }
  get needsReason(): boolean {
    return this.gateErrors.length > 0 || /reason/i.test(this.message);
  }
}

type Body = unknown;

export function parseErrorDetail(data: unknown, fallback: string): {message: string; gateErrors: string[]} {
  const detail = (data as {detail?: unknown} | null)?.detail;
  if (typeof detail === 'string') return {message: detail, gateErrors: []};
  if (Array.isArray(detail)) {
    const text = detail.map((d) => (typeof d === 'object' && d && 'msg' in d ? String((d as {msg: unknown}).msg) : String(d))).join('; ');
    return {message: text || fallback, gateErrors: []};
  }
  if (detail && typeof detail === 'object') {
    const obj = detail as {message?: string; gate_errors?: string[]};
    return {message: obj.message || fallback, gateErrors: obj.gate_errors || []};
  }
  return {message: fallback, gateErrors: []};
}

async function request(path: string, method: string, body?: Body, form?: FormData): Promise<Response> {
  const headers: Record<string, string> = {'X-Tracker-Write': '1'};
  let payload: BodyInit | undefined;
  if (form) payload = form;
  else if (body !== undefined) {
    headers['Content-Type'] = 'application/json';
    payload = JSON.stringify(body);
  }
  let res: Response;
  try {
    res = await fetch(path, {method, headers, body: payload});
  } catch {
    throw new ApiError('Cannot reach the server. Check your connection and try again.', 0);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    const {message, gateErrors} = parseErrorDetail(data, res.status === 401 ? 'You are not signed in to Workbench.' : res.status === 403 ? 'You do not have permission to do that.' : `Request failed (${res.status})`);
    throw new ApiError(message, res.status, gateErrors);
  }
  return res;
}

export async function api<T>(path: string, init: {method?: string; json?: Body; form?: FormData} = {}): Promise<T> {
  const res = await request(path, init.method || (init.json !== undefined || init.form ? 'POST' : 'GET'), init.json, init.form);
  return (await res.json()) as T;
}

export const get = <T,>(path: string) => api<T>(path);
export const post = <T,>(path: string, json?: Body) => api<T>(path, {method: 'POST', json: json ?? {}});
export const patch = <T,>(path: string, json: Body) => api<T>(path, {method: 'PATCH', json});
export const put = <T,>(path: string, json: Body) => api<T>(path, {method: 'PUT', json});
export const del = <T,>(path: string) => api<T>(path, {method: 'DELETE'});
export const upload = <T,>(path: string, file: File, extra: Record<string, string> = {}) => {
  const form = new FormData();
  form.append('file', file);
  Object.entries(extra).forEach(([k, v]) => form.append(k, v));
  return api<T>(path, {method: 'POST', form});
};

export async function download(path: string, opts: {method?: string; json?: Body; filename: string}): Promise<void> {
  const res = await request(path, opts.method || 'GET', opts.json);
  const blob = await res.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url;
  a.download = opts.filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

/** The stream is NDJSON: {"a": answer text}, {"r": reasoning text} or {"e": error}. */
export async function streamChat(
  body: {question: string; history: {role: string; content: string}[]},
  onChunk: (text: string) => void,
  signal?: AbortSignal,
  onReasoning?: (text: string) => void,
): Promise<void> {
  let res: Response;
  try {
    res = await fetch('/api/chat/stream', {method: 'POST', headers: {'X-Tracker-Write': '1', 'Content-Type': 'application/json'}, body: JSON.stringify(body), signal});
  } catch (e) {
    if ((e as Error).name === 'AbortError') return;
    throw new ApiError('Cannot reach the server.', 0);
  }
  if (!res.ok) {
    const data = await res.json().catch(() => null);
    throw new ApiError(parseErrorDetail(data, `Request failed (${res.status})`).message, res.status);
  }
  const reader = res.body?.getReader();
  if (!reader) return;
  const decoder = new TextDecoder();
  let buf = '';
  const handle = (raw: string) => {
    const line = raw.trim();
    if (!line) return;
    let msg: {a?: string; r?: string; e?: string};
    try {
      msg = JSON.parse(line);
    } catch {
      onChunk(raw);
      return;
    }
    if (typeof msg.a === 'string') onChunk(msg.a);
    if (typeof msg.r === 'string') onReasoning?.(msg.r);
    if (typeof msg.e === 'string') throw new ApiError(msg.e, 502);
  };
  for (;;) {
    const {done, value} = await reader.read();
    if (done) break;
    buf += decoder.decode(value, {stream: true});
    let nl = buf.indexOf('\n');
    while (nl >= 0) {
      handle(buf.slice(0, nl));
      buf = buf.slice(nl + 1);
      nl = buf.indexOf('\n');
    }
  }
  buf += decoder.decode();
  handle(buf);
}
