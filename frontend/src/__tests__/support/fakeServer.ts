import { vi } from 'vitest';

export interface Call {
  method: string;
  path: string;
  body: any;
  headers: Record<string, string>;
  keepalive: boolean;
}
type Reply = { status?: number; body?: unknown } | 'offline';
type Handler = (call: Call) => Reply | Promise<Reply>;

// A page that saves while it closes can outlive its test: it must never reach a real server.
globalThis.fetch = async () => {
  throw new TypeError('Failed to fetch');
};

/** A reply the test releases when it wants to. */
export function held(): { promise: Promise<Reply>; release: (reply: Reply) => void } {
  let release!: (reply: Reply) => void;
  const promise = new Promise<Reply>((resolve) => (release = resolve));
  return { promise, release };
}

export const ok = (body: unknown = {}): Reply => ({ status: 200, body });
export const fail = (status: number, code: string): Reply => ({ status, body: { error: { code, message: code } } });

/** Replaces fetch. Routes are "METHOD /path"; the most recent `on` wins. */
export function fakeServer() {
  const routes = new Map<string, Handler>();
  const calls: Call[] = [];
  vi.stubGlobal('fetch', async (url: string, init: RequestInit = {}) => {
    const path = String(url).replace(/^.*\/api\/v1/, '');
    const call: Call = {
      method: init.method ?? 'GET',
      path,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
      keepalive: init.keepalive === true,
    };
    calls.push(call);
    const handler = routes.get(`${call.method} ${path}`) ?? routes.get(`${call.method} ${path.split('?')[0]}`);
    const reply = handler ? await handler(call) : fail(404, 'NOT_FOUND');
    if (reply === 'offline') throw new TypeError('Failed to fetch');
    const { status = 200, body } = reply;
    return new Response(status === 204 ? null : JSON.stringify(body ?? {}), { status });
  });
  return {
    calls,
    on(route: string, handler: Handler | Reply) {
      routes.set(route, typeof handler === 'function' ? handler : () => handler);
    },
    sent: (route: string) => calls.filter((c) => `${c.method} ${c.path.split('?')[0]}` === route),
  };
}
export type FakeServer = ReturnType<typeof fakeServer>;
