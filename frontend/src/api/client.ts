import type { ErrorCode, ErrorResponse } from './types';

/** Base URL of the backend, including the /api/v1 prefix. */
export const API_BASE_URL: string = (
  import.meta.env.VITE_API_BASE_URL || 'http://localhost:8000/api/v1'
).replace(/\/+$/, '');

/**
 * Mock or real backend.  VITE_USE_MOCK=true / false decides when it is set.
 * When it is not set, `npm run dev` uses the mock (no backend needed) but a
 * production build (`npm run build`) talks to the real backend: a build never
 * shows sample data unless someone asked for it explicitly.
 */
export function resolveUseMock(flag: string | undefined, isProductionBuild: boolean): boolean {
  const value = (flag ?? '').trim().toLowerCase();
  if (value === 'true') return true;
  if (value === 'false') return false;
  return !isProductionBuild;
}

/** true: every call is served by ./mock instead of the network. */
export const USE_MOCK: boolean = resolveUseMock(import.meta.env.VITE_USE_MOCK, import.meta.env.PROD);

/** Chat turns can take up to ~10 s; the handoff asks for a ~60 s cap. */
export const CHAT_TIMEOUT_MS = 60_000;
const DEFAULT_TIMEOUT_MS = 15_000;

/** Every failed call throws this, whether the error came from the backend or the client. */
export class ApiError extends Error {
  readonly status: number;
  readonly code: ErrorCode;
  readonly details: unknown;

  constructor(status: number, code: ErrorCode, message: string, details?: unknown) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
    this.code = code;
    this.details = details;
  }
}

export function isApiError(value: unknown): value is ApiError {
  return value instanceof ApiError;
}

function isErrorResponse(value: unknown): value is ErrorResponse {
  return (
    typeof value === 'object' &&
    value !== null &&
    'error' in value &&
    typeof (value as ErrorResponse).error?.code === 'string'
  );
}

// ------------------------------------------------------------- bearer token
// The token from POST /auth/sign-in lives in sessionStorage (cleared when the tab
// closes) and goes on every request. A 401 drops it and tells the app to sign in again.

const TOKEN_KEY = 'aa.token.v1';
/** Fired on window when the backend answers 401 to a signed-in request. */
export const AUTH_EXPIRED_EVENT = 'aa:auth-expired';
/** Fired on window just before the user signs out: the last moment to save as this user. */
export const SIGNING_OUT_EVENT = 'aa:signing-out';

let memoryToken: string | null = null;

export function getToken(): string | null {
  try {
    return window.sessionStorage.getItem(TOKEN_KEY) ?? memoryToken;
  } catch {
    return memoryToken;
  }
}

export function setToken(token: string | null): void {
  memoryToken = token;
  try {
    if (token) window.sessionStorage.setItem(TOKEN_KEY, token);
    else window.sessionStorage.removeItem(TOKEN_KEY);
  } catch {
    /* storage unavailable (private mode): the in-memory copy lasts until reload */
  }
}

interface RequestOptions {
  method?: 'GET' | 'POST' | 'PUT' | 'DELETE';
  body?: unknown;
  timeoutMs?: number;
  signal?: AbortSignal;
  /** Send with this token instead of the stored one (sign-out drops the stored one first). */
  token?: string | null;
  /** Let the browser finish the request after the page closes. */
  keepalive?: boolean;
}

/** Thin fetch wrapper: JSON in/out, one error shape, a hard timeout. */
export async function request<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, timeoutMs = DEFAULT_TIMEOUT_MS, signal, keepalive = false } = options;
  const controller = new AbortController();
  let timedOut = false;
  const timer = window.setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, timeoutMs);
  const onOuterAbort = () => controller.abort();
  signal?.addEventListener('abort', onOuterAbort);

  const token = options.token === undefined ? getToken() : options.token;
  const headers: Record<string, string> = { Accept: 'application/json' };
  if (body !== undefined) headers['Content-Type'] = 'application/json';
  if (token) headers.Authorization = `Bearer ${token}`;

  let response: Response;
  let text = '';
  try {
    response = await fetch(`${API_BASE_URL}${path}`, {
      method,
      headers,
      body: body === undefined ? undefined : JSON.stringify(body),
      signal: controller.signal,
      ...(keepalive ? { keepalive: true } : {}),
    });
    // The time limit covers the body too: a reply that stops halfway must not hang the page.
    if (response.status !== 204) text = await response.text();
  } catch (cause) {
    if (timedOut) throw new ApiError(0, 'TIMEOUT', `No response after ${Math.round(timeoutMs / 1000)} s`);
    if (signal?.aborted) throw cause;
    throw new ApiError(0, 'NETWORK_ERROR', 'Could not reach the server');
  } finally {
    window.clearTimeout(timer);
    signal?.removeEventListener('abort', onOuterAbort);
  }

  if (response.status === 204) return undefined as T;

  let payload: unknown = null;
  if (text) {
    try {
      payload = JSON.parse(text);
    } catch {
      payload = null;
    }
  }

  if (response.status === 401 && token && token === getToken()) {
    // The token expired or was refused: forget it and send the user back to sign in.
    // A late 401 for an older token says nothing about whoever is signed in now.
    setToken(null);
    window.dispatchEvent(new Event(AUTH_EXPIRED_EVENT));
  }

  if (!response.ok) {
    if (isErrorResponse(payload)) {
      throw new ApiError(response.status, payload.error.code, payload.error.message, payload.error.details);
    }
    throw new ApiError(response.status, `HTTP_${response.status}`, response.statusText || 'Request failed');
  }
  if (payload === null) throw new ApiError(response.status, 'BAD_RESPONSE', 'Empty or invalid JSON response');
  return payload as T;
}
