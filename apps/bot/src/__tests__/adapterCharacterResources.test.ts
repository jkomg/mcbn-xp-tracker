import { afterEach, expect, it, vi } from 'vitest';
import { WebAppAdapter } from '../services/adapter';

afterEach(() => vi.unstubAllGlobals());

it('sends fresh replay headers while keeping the durable operation key on retries', async () => {
  const seen: Array<{ headers: Headers; body: Record<string, unknown> }> = [];
  const fetchMock = vi.fn(async (_url: string, init: RequestInit) => {
    const headers = new Headers(init.headers);
    seen.push({ headers, body: JSON.parse(String(init.body)) as Record<string, unknown> });
    const ok = Boolean(headers.get('X-Request-Timestamp') && headers.get('X-Request-Nonce'));
    return { ok, status: ok ? 200 : 400, json: async () => ok
      ? { resources: { revision: 2 }, outcome: { passed: true, dice: [6] } }
      : { error: 'Missing replay protection headers' } };
  });
  vi.stubGlobal('fetch', fetchMock);
  const adapter = new WebAppAdapter('https://example.test', undefined, { writeToken: 'test-write' });
  const payload = { operationId: 'same-operation', requesterDiscordId: '111111111111111111', revision: 1, kind: 'rouse' };
  await adapter.resourceOperation('Éva', payload);
  await adapter.resourceOperation('Éva', payload);
  expect(seen).toHaveLength(2);
  for (const request of seen) {
    expect(request.headers.get('Authorization')).toBe('Bearer test-write');
    expect(Number(request.headers.get('X-Request-Timestamp'))).toBeGreaterThan(Math.floor(Date.now() / 1000) - 5);
    expect(request.headers.get('X-Request-Nonce')).toMatch(/^[0-9a-f-]{36}$/);
    expect(request.body).toEqual(payload);
  }
  expect(seen[0].headers.get('X-Request-Nonce')).not.toBe(seen[1].headers.get('X-Request-Nonce'));
});
