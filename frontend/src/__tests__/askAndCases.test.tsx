// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { here, kase, normalServer, open, reply, signInAs, STUDENT } from './support/app';
import { fail, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
beforeEach(() => {
  window.sessionStorage.clear();
  server = normalServer();
  signInAs(server, STUDENT);
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const box = () => screen.findByLabelText('Your question') as Promise<HTMLTextAreaElement>;
const type = async (text: string) => fireEvent.change(await box(), { target: { value: text } });
const sendButton = () => screen.getByRole('button', { name: /Send to my advisor/ }) as HTMLButtonElement;

describe('asking the advisor directly', () => {
  it('sends the plan the student saw, and shows the newer one when it changed', async () => {
    server.on('GET /student/plan', ok({ course_codes: ['CSE246'] }));
    server.on('POST /cases/question', () => {
      server.on('GET /student/plan', ok({ course_codes: ['CSE271'] }));
      return fail(409, 'PLAN_CHANGED');
    });
    open('/cases/ask?plan=1');
    await screen.findByText('CSE246');
    await type('is this fine?');
    fireEvent.click(sendButton());
    expect((await screen.findByRole('alert')).textContent).toMatch(/plan changed on another device/i);
    await screen.findByText('CSE271');
    expect(server.sent('POST /cases/question')[0].body).toMatchObject({ question: 'is this fine?', include_plan: true, plan_course_codes: ['CSE246'] });
  });

  it('a retry after a lost answer is the same request, even after a refresh', async () => {
    server.on('POST /cases/question', 'offline');
    const page = open('/cases/ask');
    await type('one question');
    fireEvent.click(sendButton());
    expect((await screen.findByRole('alert')).textContent).toMatch(/may have been sent/i);
    page.unmount();
    server.on('POST /cases/question', ok(kase('Q1')));
    open('/cases/ask');
    expect((await box()).value).toBe('one question');
    fireEvent.click(sendButton());
    await screen.findByText(/Sent to/);
    const [first, second] = server.sent('POST /cases/question').map((c) => c.body.request_id);
    expect(first).toMatch(/^[0-9a-f-]{36}$/);
    expect(second).toBe(first);
  });

  it('a different question is a different request', async () => {
    server.on('POST /cases/question', 'offline');
    open('/cases/ask');
    await type('first');
    fireEvent.click(sendButton());
    await screen.findByRole('alert');
    await type('second');
    fireEvent.click(sendButton());
    await waitFor(() => expect(server.sent('POST /cases/question')).toHaveLength(2));
    const [a, b] = server.sent('POST /cases/question').map((c) => c.body.request_id);
    expect(a).not.toBe(b);
  });

  it('never sends without the plan just because the plan did not load', async () => {
    server.on('GET /student/plan', fail(503, 'DATABASE_UNAVAILABLE'));
    open('/cases/ask?plan=1');
    await type('is this fine?');
    await screen.findByText(/couldn’t load your saved plan/i);
    expect(sendButton().disabled).toBe(true);
    fireEvent.click(screen.getByRole('button', { name: 'Send without the plan' }));
    expect(sendButton().disabled).toBe(false);
  });

  it('keeps a long question whole and says it is too long', async () => {
    open('/cases/ask');
    await type('x'.repeat(1005));
    expect((await box()).value).toHaveLength(1005);
    expect(screen.getByText(/1,005 of 1,000/)).toBeTruthy();
    expect(sendButton().disabled).toBe(true);
  });

  it('says there is no advisor before the student writes', async () => {
    server.on('GET /student/advisor', fail(404, 'ADVISOR_NOT_ASSIGNED'));
    open('/cases/ask');
    await screen.findByText(/don’t have an assigned advisor yet/);
    expect(sendButton().disabled).toBe(true);
  });
});

describe('my cases', () => {
  beforeEach(() => {
    server.on('GET /cases/mine', ok([kase('A', 1, { advisor_reply: reply('line one\nline two'), advisor_replies: [reply('line one\nline two')] }), kase('B', 1)]));
  });

  it('an unknown case says so instead of showing another one', async () => {
    open('/cases/NOPE');
    await screen.findByText(/couldn’t find that case/);
    expect(screen.queryByRole('heading', { name: 'Question A' })).toBeNull();
    expect(screen.getByText('Question B')).toBeTruthy();
  });

  it('keeps the line breaks of a reply', async () => {
    open('/cases/A');
    const text = await screen.findByText(/line one/);
    expect(text.className).toMatch(/whitespace-pre-wrap/);
  });

  it('shows a new reply when the student comes back to the page', async () => {
    open('/cases/B');
    await screen.findByText(/^Waiting for Demo/);
    server.on('GET /cases/mine', ok([kase('B', 1, { advisor_reply: reply('here it is'), advisor_replies: [reply('here it is')] })]));
    await act(async () => void window.dispatchEvent(new Event('focus')));
    await screen.findByText('here it is');
  });

  it('the reply on the home page opens its own case', async () => {
    open('/');
    fireEvent.click(await screen.findByRole('link', { name: /Demo Advisor replied/ }));
    await waitFor(() => expect(here.path).toBe('/cases/A'));
  });
});
