import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { realBackend } from '../api/backend';
import { clearAskDraft, readAskDraft, writeAskDraft } from '../lib/askDraft';
import { blockedInPicker } from '../lib/planCourse';
import { matchesStudent } from '../lib/studentSearch';

function storage() {
  const values = new Map<string, string>();
  return {
    getItem: (k: string) => values.get(k) ?? null,
    setItem: (k: string, v: string) => void values.set(k, v),
    removeItem: (k: string) => void values.delete(k),
  };
}

beforeEach(() => {
  vi.stubGlobal('window', { sessionStorage: storage(), setTimeout, clearTimeout });
});
afterEach(() => vi.unstubAllGlobals());

describe('unsent question to the advisor', () => {
  it('is never shown to another student in the same tab', () => {
    writeAskDraft('99P0001', 'private question');
    expect(readAskDraft('99P0001')).toBe('private question');
    expect(readAskDraft('99P0002')).toBe('');
    expect(readAskDraft(undefined)).toBe('');
  });

  it('is gone after sign-out', () => {
    writeAskDraft('99P0001', 'private question');
    clearAskDraft();
    expect(readAskDraft('99P0001')).toBe('');
  });
});

describe('sending a question', () => {
  it('sends the request id, so a retry is not answered twice', async () => {
    const sent: unknown[] = [];
    vi.stubGlobal('fetch', async (_url: string, init: RequestInit) => {
      sent.push(JSON.parse(String(init.body)));
      return new Response('{}', { status: 200, headers: { 'Content-Type': 'application/json' } });
    });
    await realBackend.sendChat({ message: 'hi', request_id: 'r-1' });
    await realBackend.sendChat({ message: 'hi', session_id: 's-1', request_id: 'r-2' });
    await realBackend.sendChat({ message: 'hi' });
    expect(sent).toEqual([
      { message: 'hi', request_id: 'r-1' },
      { message: 'hi', session_id: 's-1', request_id: 'r-2' },
      { message: 'hi' },
    ]);
  });
});

describe('advisor search', () => {
  const student = { display_name: 'Test Student Alpha', university_id: '99P0001' };
  it.each(['99P0001', '99p0001', ' alpha ', ''])('finds the student by %j', (query) => {
    expect(matchesStudent(student, query)).toBe(true);
  });
  it('leaves out the others', () => expect(matchesStudent(student, '99P0002')).toBe(false));
});

describe('course that may be taken together with its prerequisite', () => {
  const cse493 = { status: 'NOT_ELIGIBLE', missing: ['CSE392'], with_same_term: ['CSE392'] };
  it('opens once the other course is in the plan', () => {
    expect(blockedInPicker(cse493, new Set())).toBe(true);
    expect(blockedInPicker(cse493, new Set(['CSE392']))).toBe(false);
  });
  it('stays blocked when something else is missing too', () => {
    expect(blockedInPicker({ ...cse493, missing: ['CSE392', 'CSE141'] }, new Set(['CSE392']))).toBe(true);
    expect(blockedInPicker({ status: 'NOT_ELIGIBLE', missing: ['CSE141'] }, new Set(['CSE141']))).toBe(true);
  });
  it('stays blocked while the student has too few passed hours', () => {
    expect(blockedInPicker({ ...cse493, needs_hours: 101 }, new Set(['CSE392']))).toBe(true);
    expect(blockedInPicker({ status: 'NOT_ELIGIBLE', missing: [], needs_hours: 101 }, new Set())).toBe(true);
    expect(blockedInPicker({ status: 'CONDITIONAL', missing: [], needs_hours: 101 }, new Set())).toBe(false);
  });
  it('never blocks courses that are open or need review', () => {
    expect(blockedInPicker({ status: 'ELIGIBLE', missing: [] }, new Set())).toBe(false);
    expect(blockedInPicker({ status: 'HUMAN_REVIEW_REQUIRED', missing: [] }, new Set())).toBe(false);
  });
});
