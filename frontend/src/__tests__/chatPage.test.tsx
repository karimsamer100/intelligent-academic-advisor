// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { clearChatCache } from '../lib/chatCache';
import { here, normalServer, open, signInAs, STUDENT } from './support/app';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
const turn = (i: number, q: string, a: string) => ({
  turn_index: i, user_message: q, assistant_answer: a, created_at: '2026-12-01T10:00:00Z', grounding_status: 'GROUNDED', requires_human_review: false, citations: [], verdicts: [], language: 'ENGLISH', receipt: null,
});
const detail = (id: string, turns: unknown[]) => ({ session_id: id, title: `Chat ${id}`, created_at: '2026-12-01T10:00:00Z', updated_at: '2026-12-01T10:00:00Z', turns });
const answer = (id: string, i: number, text: string, over: Record<string, unknown> = {}) => ({
  session_id: id, turn_index: i, answer: text, language: 'ENGLISH', turn_status: 'completed', requires_human_review: false, grounding_status: 'GROUNDED', verdicts: [], receipt: null, notice: '', ...over,
});

beforeEach(() => {
  window.sessionStorage.clear();
  clearChatCache();
  server = normalServer();
  signInAs(server, STUDENT);
  server.on('GET /chat/sessions/A', ok(detail('A', [turn(0, 'first in A', 'answer in A')])));
  server.on('GET /chat/sessions/B', ok(detail('B', [turn(0, 'first in B', 'answer in B')])));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const go = (path: string) => act(async () => void here.go(path));
const ask = (text: string) => {
  fireEvent.change(screen.getByRole('textbox'), { target: { value: text } });
  fireEvent.click(screen.getByRole('button', { name: 'Send' }));
};

describe('replies stay in their own conversation', () => {
  it('a slow reply of A does not appear in B, and is there when A is opened again', async () => {
    const slow = held();
    server.on('POST /chat', () => slow.promise);
    open('/c/A');
    await screen.findByText('answer in A');
    ask('slow question');
    await screen.findByText('slow question');
    await go('/c/B');
    await screen.findByText('answer in B');
    expect(screen.queryByText('slow question')).toBeNull();
    server.on('GET /chat/sessions/A', ok(detail('A', [turn(0, 'first in A', 'answer in A'), turn(1, 'slow question', 'late answer')])));
    await act(async () => slow.release(ok(answer('A', 1, 'late answer'))));
    expect(screen.queryByText('late answer')).toBeNull();
    await go('/c/A');
    await screen.findByText('late answer');
    expect(screen.getAllByText('late answer')).toHaveLength(1);
  });

  it('the student can ask in B while A is still answering', async () => {
    const slow = held();
    server.on('POST /chat', (c) => (c.body.session_id === 'A' ? slow.promise : ok(answer('B', 1, 'quick answer'))));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('slow question');
    await go('/c/B');
    await screen.findByText('answer in B');
    ask('quick question');
    await screen.findByText('quick answer');
  });

  it('a late reply to a question from the home page does not pull the student back', async () => {
    const slow = held();
    server.on('POST /chat', () => slow.promise);
    open('/');
    await screen.findByText('Good', { exact: false, selector: 'h1' });
    ask('from home');
    await waitFor(() => expect(server.sent('POST /chat')).toHaveLength(1));
    await go('/record');
    await act(async () => slow.release(ok(answer('N', 0, 'late'))));
    expect(here.path).toBe('/record');
  });

  it('a reply that lands in the moment the student clicks away does not pull them back', async () => {
    const slow = held();
    server.on('POST /chat', () => slow.promise);
    open('/');
    fireEvent.change(await screen.findByRole('textbox'), { target: { value: 'from home' } });
    fireEvent.click(screen.getByRole('button', { name: 'Send' }));
    await waitFor(() => expect(server.sent('POST /chat')).toHaveLength(1));
    // The browser has the new address already; the router has not drawn the new page yet.
    window.history.pushState({ key: 'clicked' }, '', '/record');
    await act(async () => slow.release(ok(answer('N', 0, 'late'))));
    expect(here.path).toBe('/');
    await go('/record');
    await act(() => new Promise((resolve) => setTimeout(resolve, 700)));
    expect(here.path).toBe('/record');
  });

  it('never leaves Loading on screen after moving between conversations', async () => {
    const slow = held();
    server.on('POST /chat', ok(answer('A', 1, 'cached answer')));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('one more');
    await screen.findByText('cached answer');
    server.on('GET /chat/sessions/B', () => slow.promise);
    await go('/c/B');
    await go('/c/A');
    await screen.findByText('cached answer');
    expect(screen.queryByText('Loading…')).toBeNull();
  });

  it('a new conversation keeps its first answer and moves to its own address', async () => {
    server.on('POST /chat', ok(answer('N', 0, 'fresh answer')));
    open('/');
    await screen.findByText('Good', { exact: false, selector: 'h1' });
    ask('from home');
    await screen.findByText('fresh answer');
    await waitFor(() => expect(here.path).toBe('/c/N'));
    expect(server.sent('GET /chat/sessions/N')).toHaveLength(0);
    await go('/');
    await screen.findByText('Good', { exact: false, selector: 'h1' });
    expect(screen.queryByText('fresh answer')).toBeNull();
  });
});

describe('chat messages', () => {
  it('a deleted conversation does not promise a message in the box', async () => {
    server.on('GET /chat/sessions/X', fail(404, 'CHAT_SESSION_NOT_FOUND'));
    open('/c/X');
    const note = await screen.findByText(/has expired or was deleted/);
    expect(note.textContent).not.toMatch(/still in the box/);
  });

  it('a failed turn gives one explanation', async () => {
    server.on('POST /chat', ok(answer('A', 1, 'The assistant is not answering right now.', { turn_status: 'failed' })));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('q');
    const alert = await screen.findByRole('alert');
    expect(alert.textContent).toMatch(/not answering right now/);
    expect(screen.getAllByText(/not answering right now/)).toHaveLength(1);
    expect(screen.queryByText(/Nothing was saved/)).toBeNull();
  });

  it('a course already passed is not shown as Not eligible', async () => {
    const v = (over: object) => ({ call_id: String(Math.random()), kind: 'INELIGIBLE', headline: 'h', course_code: 'CSE141', course_name: 'Programming', citations: [], uncertainty: [], requires_human_review: false, source_basis: 'PLANNING', courses_to_pass: [], ...over });
    server.on('POST /chat', ok(answer('A', 1, 'x', { verdicts: [v({ academic_status: 'ALREADY_COMPLETED' }), v({ academic_status: 'CURRENTLY_REGISTERED', headline: 'h2' }), v({ academic_status: null, headline: 'h3' })] })));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('q');
    await screen.findByText('Already passed');
    expect(screen.getByText('Taking now')).toBeTruthy();
    expect(screen.getAllByText('Not eligible')).toHaveLength(1);
  });
});

describe('conversation list', () => {
  const session = (i: number) => ({ session_id: `s${i}`, title: `Talk ${i}`, updated_at: '2026-12-01T10:00:00Z', created_at: '2026-12-01T10:00:00Z', turn_count: 1 });

  it('a failed delete says so and leaves the student where they are', async () => {
    vi.spyOn(window, 'confirm').mockReturnValue(true);
    server.on('GET /chat/sessions', ok({ sessions: [{ ...session(1), session_id: 'A', title: 'Talk A' }] }));
    server.on('DELETE /chat/sessions/A', fail(503, 'CHAT_STORAGE_UNAVAILABLE'));
    open('/c/A');
    fireEvent.click(await screen.findByRole('button', { name: /Delete conversation/ }));
    await screen.findByText(/couldn’t delete/i);
    expect(here.path).toBe('/c/A');
  });

  it('offers the older ones past the first twenty', async () => {
    server.on('GET /chat/sessions', (c) => ok({ sessions: Array.from({ length: 45 }, (_, i) => session(i)).slice(0, Number(c.path.split('=')[1])) }));
    open('/plan');
    await screen.findByText('Talk 19');
    expect(screen.queryByText('Talk 20')).toBeNull();
    fireEvent.click(screen.getByRole('button', { name: /older conversations/i }));
    await screen.findByText('Talk 39');
  });
});

describe('the message box', () => {
  it('counts an emoji as one character, like the server', async () => {
    open('/c/A');
    await screen.findByText('answer in A');
    fireEvent.change(screen.getByRole('textbox'), { target: { value: '🎓'.repeat(1500) } });
    expect((screen.getByRole('button', { name: 'Send' }) as HTMLButtonElement).disabled).toBe(false);
  });

  it('does not animate the scroll for a student who asked for less motion', async () => {
    Element.prototype.scrollIntoView ??= () => {};
    const scroll = vi.spyOn(Element.prototype, 'scrollIntoView');
    vi.stubGlobal('matchMedia', (query: string) => ({ matches: query.includes('reduced-motion') || query.includes('min-width'), media: query, addEventListener: vi.fn(), removeEventListener: vi.fn() }));
    open('/c/A');
    await screen.findByText('answer in A');
    await waitFor(() => expect(scroll).toHaveBeenCalled());
    expect(scroll.mock.calls.map(([o]) => (o as ScrollIntoViewOptions).behavior)).not.toContain('smooth');
    scroll.mockRestore();
  });
});

describe('an answer never blanks the page', () => {
  // What POST /chat sent on 24 December: empty lists were left out.
  const hours = {
    call_id: 'hour-limit', source_tool: 'get_hour_limit', kind: 'HOUR_LIMIT', headline: 'You can register up to 18 credit hours.',
    details: [], source_basis: 'PLANNING', source_label: 'Credit load rule', authoritative: false, requires_human_review: false, citations: [],
  };

  it('shows the hour limit without the lists that are empty', async () => {
    server.on('POST /chat', ok(answer('A', 1, 'Up to 18 credit hours.', { verdicts: [hours] })));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('How many hours can I take?');
    await screen.findByText('Up to 18 credit hours.');
    expect(screen.getByRole('textbox')).toBeTruthy();
  });

  it('keeps the menu and offers a way back when a page cannot be shown', async () => {
    const quiet = vi.spyOn(console, 'error').mockImplementation(() => {});
    server.on('POST /chat', ok(answer('A', 1, 'broken', { verdicts: [null] })));
    open('/c/A');
    await screen.findByText('answer in A');
    ask('anything');
    await screen.findByText('This page could not be shown.');
    expect(screen.getByRole('button', { name: 'Reload the page' })).toBeTruthy();
    expect(screen.getAllByRole('navigation').length).toBeGreaterThan(0);
    await go('/c/B');
    await screen.findByText('answer in B');
    quiet.mockRestore();
  });
});
