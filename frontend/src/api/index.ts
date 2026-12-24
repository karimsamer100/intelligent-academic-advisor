/**
 * The only module components import for data.
 *
 * `api.*` (chat, sessions, summary, health) and `ext.*` (auth, import, profile,
 * history, cases) are served by the network, or by the mock when VITE_USE_MOCK=true.
 * Components never know which mode is on.
 */
import { realBackend, type BackendApi } from './backend';
import { ApiError, USE_MOCK } from './client';
import { mockBackend } from './mock/backend';
import { SAMPLE_ACCOUNTS } from './mock/data';
import * as mockExtensions from './mock/extensions';
import { realExtensions } from './realExtensions';

export const api: BackendApi = USE_MOCK ? mockBackend : realBackend;

/**
 * Demo accounts listed on the sign-in screen (fake, AUTH_MODE=demo). A production build
 * leaves them out unless it is built with VITE_SHOW_DEMO_ACCOUNTS=true (a demo server).
 */
const DEMO_ACCOUNTS = import.meta.env.PROD && import.meta.env.VITE_SHOW_DEMO_ACCOUNTS !== 'true' ? [] : [
  { role: 'student' as const, account_id: '99P0002', label: 'Demo student · near graduation', password: 'Demo-Student-2!' },
  { role: 'student' as const, account_id: '99P0003', label: 'Demo student · GPA under 2.00', password: 'Demo-Student-3!' },
  { role: 'student' as const, account_id: '99P0004', label: 'Demo student · first sign-in', password: 'Demo-Student-4!' },
  { role: 'advisor' as const, account_id: 'ST-0217', label: 'Demo advisor · students 001, 002', password: 'Demo-Advisor-1!' },
  { role: 'advisor' as const, account_id: 'ST-0342', label: 'Demo advisor · students 003, 004', password: 'Demo-Advisor-2!' },
];

/** Both modes implement the same surface as the real backend. */
const mockExt: typeof realExtensions = {
  ...mockExtensions,
  async fetchCurrentAccount() {
    const account = mockExtensions.getCurrentAccount();
    if (!account) throw new ApiError(401, 'UNAUTHORIZED', 'Sign in first');
    return account;
  },
  forgetAccount: () => void mockExtensions.signOut(),
};

/**
 * Auth, SIS import, profile, history and review cases. Real mode calls the backend
 * with the bearer token; mock mode (VITE_USE_MOCK=true) serves the same shapes locally.
 */
export const ext = {
  ...(USE_MOCK ? mockExt : realExtensions),
  /** Test accounts listed on the sign-in screen. Remove with university sign-in. */
  sampleAccounts: USE_MOCK ? SAMPLE_ACCOUNTS.map((a) => ({ ...a, password: 'demo' })) : DEMO_ACCOUNTS,
};

export { ApiError, AUTH_EXPIRED_EVENT, getToken, isApiError, SIGNING_OUT_EVENT } from './client';
export type * from './types';
export type * from './extensions';
