/** In-memory state shared by the mock backend and the mock extensions. */
import type { AdvisorCaseDetail, AuthAccount } from '../extensions';
import type { ChatResponse, SessionDetailResponse } from '../types';
import { MOCK_ADVISOR, MOCK_STUDENTS, seedCases, seedSessions, type MockStudent } from './data';

const AUTH_KEY = 'aa.auth.v1';

function loadAccount(): AuthAccount | null {
  try {
    const raw = window.localStorage.getItem(AUTH_KEY);
    return raw ? (JSON.parse(raw) as AuthAccount) : null;
  } catch {
    return null;
  }
}

export const mockState = {
  account: loadAccount(),
  /** Chat sessions per university id. Only Youssef starts with history. */
  sessions: new Map<string, SessionDetailResponse[]>([['2025-10473', seedSessions()]]),
  /** Sessions with a request in flight (to reproduce CHAT_SESSION_BUSY). */
  busy: new Set<string>(),
  cases: seedCases() as AdvisorCaseDetail[],
  /** Live answers by `session_id:turn_index`, so a flagged case can copy its verdicts. */
  responses: new Map<string, ChatResponse>(),
  nextCaseNumber: 142,
};

export function setAccount(account: AuthAccount | null): void {
  mockState.account = account;
  try {
    if (account) window.localStorage.setItem(AUTH_KEY, JSON.stringify(account));
    else window.localStorage.removeItem(AUTH_KEY);
  } catch {
    /* storage can be unavailable (private mode); the session then lasts until reload */
  }
}

/** The student the mock backend "binds", like DEV_STUDENT_ID does on the real one. */
export function currentMockStudent(): MockStudent {
  const id = mockState.account?.role === 'student' ? mockState.account.account_id : '2025-10473';
  return MOCK_STUDENTS[id] ?? MOCK_STUDENTS['2025-10473'];
}

export function sessionsOfCurrentStudent(): SessionDetailResponse[] {
  const id = currentMockStudent().account.account_id;
  let list = mockState.sessions.get(id);
  if (!list) {
    list = [];
    mockState.sessions.set(id, list);
  }
  return list;
}

export { MOCK_ADVISOR };

export function delay(ms: number, signal?: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const timer = window.setTimeout(resolve, ms);
    signal?.addEventListener('abort', () => {
      window.clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    });
  });
}
