// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { ADVISOR, course, here, kase, normalServer, open, reply, signInAs, snapshot } from './support/app';
import { remembered } from '../lib/remembered';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
beforeEach(() => {
  window.sessionStorage.clear();
  server = normalServer();
  signInAs(server, ADVISOR);
  server.on('GET /advisor/cases', ok([kase('A', 1), kase('B', 3)]));
  server.on('GET /advisor/cases/A', ok(kase('A', 1)));
  server.on('GET /advisor/cases/B', ok(kase('B', 3)));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

const replyBox = () => screen.findByLabelText(/^Reply to/);
const noteBox = () => screen.findByLabelText(/Private note/);
const go = (path: string) => act(async () => void here.go(path));

it('advisor: the attached plan says how many hours a course needs', async () => {
  const courses = [course('CSE392', { status: 'NOT_ELIGIBLE', needs_hours: 101, has_hours: 60 })];
  server.on('GET /advisor/cases/A', ok(kase('A', 1, { plan: { checked_at: '2026-12-01T10:00:00Z', status: 'INVALID', total_credit_hours: 1, max_credit_hours: 18, max_course_count: 7, courses } })));
  open('/advisor/cases/A');
  expect(await screen.findByText('Needs 101 passed hours (60 so far)')).toBeTruthy();
});

describe('advisor: two cases one after the other', () => {
  it('a slow note save of case A never changes case B, and the reply goes to B', async () => {
    const slow = held();
    server.on('PUT /advisor/cases/A/note', () => slow.promise);
    server.on('POST /advisor/cases/B/reply', (c) => ok(kase('B', 3, { advisor_reply: reply(c.body.text), advisor_replies: [reply(c.body.text)] })));
    open('/advisor/cases/A');
    const note = await noteBox();
    fireEvent.change(note, { target: { value: 'about A' } });
    fireEvent.blur(note);
    await go('/advisor/cases/B');
    await screen.findByRole('heading', { name: 'Question B' });
    await act(async () => slow.release({ status: 204 }));
    expect(screen.getByRole('heading', { level: 1 }).textContent).toBe('Question B');
    expect(((await noteBox()) as HTMLTextAreaElement).value).toBe('');
    fireEvent.change(await replyBox(), { target: { value: 'for student 3' } });
    fireEvent.click(screen.getByRole('button', { name: /Send reply/ }));
    await waitFor(() => expect(server.sent('POST /advisor/cases/B/reply')).toHaveLength(1));
    expect(server.sent('POST /advisor/cases/A/reply')).toHaveLength(0);
  });

  it('a reply stays on screen when an older note save finishes after it', async () => {
    const slow = held();
    server.on('PUT /advisor/cases/A/note', () => slow.promise);
    server.on('POST /advisor/cases/A/reply', ok(kase('A', 1, { advisor_reply: reply('the answer'), advisor_replies: [reply('the answer')] })));
    open('/advisor/cases/A');
    const note = await noteBox();
    fireEvent.change(note, { target: { value: 'n' } });
    fireEvent.blur(note);
    fireEvent.change(await replyBox(), { target: { value: 'the answer' } });
    fireEvent.click(screen.getByRole('button', { name: /Send reply/ }));
    await screen.findByText('the answer', { selector: 'div' });
    await act(async () => slow.release({ status: 204 }));
    expect(screen.getByText('the answer', { selector: 'div' })).toBeTruthy();
    expect(((await noteBox()) as HTMLTextAreaElement).value).toBe('n');
  });

  it('does not say Saved for text typed after the save started', async () => {
    const slow = held();
    server.on('PUT /advisor/cases/A/note', () => slow.promise);
    open('/advisor/cases/A');
    const note = await noteBox();
    fireEvent.change(note, { target: { value: 'first' } });
    fireEvent.blur(note);
    fireEvent.change(note, { target: { value: 'first and more' } });
    await act(async () => slow.release({ status: 204 }));
    expect(screen.queryByText('Saved')).toBeNull();
  });

  it('keeps an unfinished reply per case, and drops it once sent', async () => {
    server.on('POST /advisor/cases/A/reply', ok(kase('A', 1, { advisor_reply: reply('x'), advisor_replies: [reply('x')] })));
    open('/advisor/cases/A');
    fireEvent.change(await replyBox(), { target: { value: 'half written' } });
    await go('/advisor/cases/B');
    await screen.findByRole('heading', { name: 'Question B' });
    expect(((await replyBox()) as HTMLTextAreaElement).value).toBe('');
    await go('/advisor/cases/A');
    await screen.findByRole('heading', { name: 'Question A' });
    expect(((await replyBox()) as HTMLTextAreaElement).value).toBe('half written');
    fireEvent.click(screen.getByRole('button', { name: /Send reply/ }));
    await waitFor(async () => expect(((await replyBox()) as HTMLTextAreaElement).value).toBe(''));
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain('half written');
  });

  it('an unfinished reply is gone after sign-out', async () => {
    open('/advisor/cases/A');
    fireEvent.change(await replyBox(), { target: { value: 'half written' } });
    fireEvent.click(screen.getAllByRole('button', { name: 'Sign out' })[0]);
    await screen.findByRole('heading', { name: 'Sign in' });
    expect(JSON.stringify({ ...window.sessionStorage })).not.toContain('half written');
  });
});

describe('advisor: sending a reply', () => {
  it('says the limit instead of failing when the reply is too long', async () => {
    open('/advisor/cases/A');
    fireEvent.change(await replyBox(), { target: { value: 'x'.repeat(4001) } });
    expect((screen.getByRole('button', { name: /Send reply/ }) as HTMLButtonElement).disabled).toBe(true);
    expect(screen.getByText(/4,001 of 4,000/)).toBeTruthy();
  });

  it('checks whether a reply arrived when the answer to it was lost', async () => {
    server.on('POST /advisor/cases/A/reply', () => {
      server.on('GET /advisor/cases/A', ok(kase('A', 1, { advisor_reply: reply('hello'), advisor_replies: [reply('hello')] })));
      return 'offline';
    });
    open('/advisor/cases/A');
    fireEvent.change(await replyBox(), { target: { value: 'hello' } });
    fireEvent.click(screen.getByRole('button', { name: /Send reply/ }));
    await screen.findByText('hello', { selector: 'div' });
    expect(((await replyBox()) as HTMLTextAreaElement).value).toBe('');
    expect(screen.queryByRole('alert')).toBeNull();
  });

  it('names the reason when the case is full', async () => {
    server.on('POST /advisor/cases/A/reply', fail(409, 'REVIEW_CASE_REPLY_LIMIT'));
    open('/advisor/cases/A');
    fireEvent.change(await replyBox(), { target: { value: 'hello' } });
    fireEvent.click(screen.getByRole('button', { name: /Send reply/ }));
    expect((await screen.findByRole('alert')).textContent).toMatch(/maximum number of replies/);
  });

  it('stops saying Waiting once there is a reply', async () => {
    const replied = kase('A', 1, { advisor_reply: reply('done'), advisor_replies: [reply('done')] });
    server.on('GET /advisor/cases/A', ok(replied));
    server.on('GET /advisor/cases', ok([replied]));
    open('/advisor/cases/A');
    await screen.findByRole('heading', { name: 'Question A' });
    expect(screen.queryByText(/^Waiting/)).toBeNull();
    expect(screen.queryByLabelText(/cases? waiting/)).toBeNull();
  });
});

describe('advisor: lists', () => {
  it('shows a new case without a reload when the advisor comes back to the page', async () => {
    open('/advisor');
    await screen.findByText('Question A');
    server.on('GET /advisor/cases', ok([kase('A', 1), kase('NEW', 2)]));
    await act(async () => void window.dispatchEvent(new Event('focus')));
    await screen.findByText('Question NEW');
  });

  it('finds a student by the Arabic name', async () => {
    const named = kase('A', 1);
    server.on('GET /advisor/cases', ok([{ ...named, student: { ...named.student, display_name_ar: 'أحمد تجربة' } }, kase('B', 3)]));
    open('/advisor');
    await screen.findByText('Question B');
    fireEvent.change(screen.getByLabelText('Search cases'), { target: { value: 'احمد' } });
    expect(screen.queryByText('Question B')).toBeNull();
    expect(screen.getByText('Question A')).toBeTruthy();
  });

  it('shows the academic warning on the page of the student', async () => {
    const student = { ...snapshot(1), gpa: 1.85, academic_standing: 'WARNING', standing_reason: { rule_id: 'R23-035', cumulative_gpa: 1.85, threshold: 2, term: 'Spring 2025' } };
    server.on('GET /advisor/students/S-1', ok({ student, cases: [], courses: null }));
    open('/advisor/students/S-1');
    await screen.findByText('Under the warning line');
  });

  it('keeps the search after opening a student and going back, until sign-out', async () => {
    server.on('GET /advisor/students', ok([{ ...snapshot(1), open_cases: 0 }, { ...snapshot(2), open_cases: 0 }]));
    server.on('GET /advisor/students/S-1', ok({ student: snapshot(1), cases: [], courses: null }));
    open('/advisor/students');
    fireEvent.change(await screen.findByRole('searchbox'), { target: { value: '99P0001' } });
    fireEvent.click(await screen.findByRole('link', { name: /Student 1/ }));
    await screen.findByRole('heading', { level: 1 });
    await act(async () => void here.go(-1));
    expect(((await screen.findByRole('searchbox')) as HTMLInputElement).value).toBe('99P0001');
    fireEvent.click(screen.getAllByRole('button', { name: 'Sign out' })[0]);
    await screen.findByRole('heading', { name: 'Sign in' });
    expect(remembered.size).toBe(0);
  });

  it('explains a student who is not on the advisor list', async () => {
    server.on('GET /advisor/students/S-9', fail(404, 'STUDENT_NOT_FOUND'));
    open('/advisor/students/S-9');
    await screen.findByText(/isn’t on your list/);
  });
});
