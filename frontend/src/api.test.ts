import {afterEach, describe, expect, it, vi} from 'vitest';
import {ApiError, get, parseErrorDetail, patch} from './api';

afterEach(() => vi.restoreAllMocks());

function mockFetch(status: number, body: unknown) {
  return vi.spyOn(globalThis, 'fetch').mockResolvedValue(new Response(JSON.stringify(body), {status, headers: {'Content-Type': 'application/json'}}));
}

describe('api client', () => {
  it('sends the write header and JSON on mutations', async () => {
    const spy = mockFetch(200, {version: 2});
    await patch('/api/use-cases/1', {version: 1, fields: {name: 'x'}});
    const [, init] = spy.mock.calls[0];
    expect((init!.headers as Record<string, string>)['X-Tracker-Write']).toBe('1');
    expect(init!.method).toBe('PATCH');
    expect(JSON.parse(init!.body as string)).toEqual({version: 1, fields: {name: 'x'}});
  });

  it('turns gate errors into an ApiError that needs a reason', async () => {
    mockFetch(409, {detail: {message: 'Exit criteria not met', gate_errors: ['Sponsor is required']}});
    await expect(get('/api/x')).rejects.toMatchObject({status: 409, gateErrors: ['Sponsor is required']});
    mockFetch(400, {detail: 'A reason is required to skip a stage'});
    const err = (await get('/api/x').catch((e: unknown) => e)) as ApiError;
    expect(err.needsReason).toBe(true);
  });

  it('explains 401 and 403 in plain words', async () => {
    mockFetch(401, {});
    await expect(get('/api/x')).rejects.toThrow(/not signed in/i);
    mockFetch(403, {});
    await expect(get('/api/x')).rejects.toThrow(/permission/i);
  });

  it('flattens validation error lists', () => {
    expect(parseErrorDetail({detail: [{msg: 'Field required'}, {msg: 'Bad date'}]}, 'x').message).toBe('Field required; Bad date');
    expect(parseErrorDetail(null, 'fallback').message).toBe('fallback');
  });

  it('reports network failures', async () => {
    vi.spyOn(globalThis, 'fetch').mockRejectedValue(new TypeError('down'));
    await expect(get('/api/x')).rejects.toThrow(/Cannot reach the server/);
  });
});
