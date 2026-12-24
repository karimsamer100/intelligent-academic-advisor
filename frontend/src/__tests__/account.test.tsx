// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { getToken, setToken } from '../api/client';
import { ADVISOR, here, normalServer, open, signInAs, STUDENT } from './support/app';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
beforeEach(() => {
  window.sessionStorage.clear();
  server = normalServer();
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const signIn = async (account: typeof STUDENT, token = `new-${account.account_id}`) => {
  server.on('POST /auth/sign-in', ok({ token, account }));
  server.on('GET /auth/me', ok(account));
  fireEvent.change(await screen.findByLabelText(/Student ID|Staff ID/), { target: { value: account.account_id } });
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'x' } });
  fireEvent.click(screen.getByRole('button', { name: 'Sign in' }));
  await waitFor(() => expect(here.path).not.toBe('/sign-in'));
};
const expire = () => {
  server.on('GET /student/plan', fail(401, 'NOT_AUTHENTICATED'));
  server.on('GET /student/course-history', fail(401, 'NOT_AUTHENTICATED'));
};

describe('signing out', () => {
  it('forgets the account at once, even when the server is slow, and still tells it', async () => {
    signInAs(server, STUDENT, 'old-token');
    server.on('POST /auth/sign-out', () => held().promise);
    open('/record');
    fireEvent.click((await screen.findAllByRole('button', { name: 'Sign out' }))[0]);
    await screen.findByRole('heading', { name: 'Sign in' });
    expect(getToken()).toBeNull();
    expect(window.sessionStorage.getItem('aa.account.v1')).toBeNull();
    expect(server.sent('POST /auth/sign-out')[0].headers.Authorization).toBe('Bearer old-token');
    expect(screen.queryByText(/session ended/i)).toBeNull();
  });

  it('saves a plan change made just before, for the student who made it', async () => {
    signInAs(server, STUDENT, 'old-token');
    server.on('PUT /student/plan', (c) => ok({ course_codes: c.body.course_codes }));
    open('/plan');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a course to slot 1' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /CSE246/ }));
    fireEvent.click(screen.getAllByRole('button', { name: 'Sign out' })[0]);
    await screen.findByRole('heading', { name: 'Sign in' });
    const sent = server.calls.filter((c) => c.method !== 'GET').map((c) => `${c.method} ${c.path} ${c.headers.Authorization}`);
    expect(sent).toEqual(['PUT /student/plan Bearer old-token', 'POST /auth/sign-out Bearer old-token']);
    expect(server.sent('PUT /student/plan')[0].body.course_codes).toEqual(['CSE246']);
  });

  it('never saves a waiting plan change into the next account', async () => {
    signInAs(server, STUDENT, 'old-token');
    const slow = held();
    server.on('PUT /student/plan', () => slow.promise);
    open('/plan');
    const add = async (slot: number, code: RegExp) => {
      fireEvent.click(await screen.findByRole('button', { name: `Add a course to slot ${slot}` }));
      fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: code }));
    };
    await add(1, /CSE246/);
    await waitFor(() => expect(server.sent('PUT /student/plan')).toHaveLength(1));
    await add(2, /CSE281/);
    fireEvent.click(screen.getAllByRole('button', { name: 'Sign out' })[0]);
    await signIn({ ...STUDENT, account_id: '99P0002', display_name: 'Test Beta', first_name: 'Beta' });
    server.on('PUT /student/plan', (c) => ok({ course_codes: c.body.course_codes }));
    await act(async () => slow.release(ok({ course_codes: ['CSE246'] })));
    expect(server.sent('PUT /student/plan').map((c) => c.headers.Authorization)).not.toContain('Bearer new-99P0002');
  });

  it('a late refusal for the earlier account does not sign out the next one', async () => {
    signInAs(server, STUDENT, 'old-token');
    const late = held();
    server.on('GET /student/course-history', (c) => (c.headers.Authorization === 'Bearer old-token' ? late.promise : ok([])));
    open('/record');
    fireEvent.click((await screen.findAllByRole('button', { name: 'Sign out' }))[0]);
    await signIn({ ...STUDENT, account_id: '99P0002', display_name: 'Test Beta', first_name: 'Beta' });
    await act(async () => late.release(fail(401, 'NOT_AUTHENTICATED')));
    expect(getToken()).toBe('new-99P0002');
    expect(here.path).toBe('/');
  });
});

describe('when the session ends by itself', () => {
  it('asks to sign in again when the tab kept the account but lost its token', async () => {
    signInAs(server, STUDENT);
    setToken(null); // what a reload finds when only the account entry is left
    server.on('GET /auth/me', fail(401, 'NOT_AUTHENTICATED'));
    open('/');
    await screen.findByText(/Your session ended/);
    expect(window.sessionStorage.getItem('aa.account.v1')).toBeNull();
  });

  it('says why and brings the same student back to the page', async () => {
    signInAs(server, STUDENT);
    expire();
    open('/plan');
    await screen.findByText(/Your session ended/);
    server.on('GET /student/plan', ok({ course_codes: [] }));
    server.on('GET /student/course-history', ok([]));
    await signIn(STUDENT);
    await waitFor(() => expect(here.path).toBe('/plan'));
  });

  it('takes someone else to their own home page', async () => {
    signInAs(server, STUDENT);
    expire();
    open('/plan');
    await screen.findByText(/Your session ended/);
    server.on('GET /student/plan', ok({ course_codes: [] }));
    server.on('GET /student/course-history', ok([]));
    await signIn({ ...STUDENT, account_id: '99P0002' });
    expect(here.path).toBe('/');
  });
});

describe('sign-in page', () => {
  it('opens the page of the link after signing in, when the role fits', async () => {
    open('/cases/ask?plan=1');
    await signIn(STUDENT);
    await waitFor(() => expect(here.path).toBe('/cases/ask?plan=1'));
  });

  it('an advisor who opened a student link goes to the advisor home', async () => {
    open('/plan');
    await signIn(ADVISOR);
    await waitFor(() => expect(here.path).toBe('/advisor'));
  });

  it('switching the role empties the ID and the password', async () => {
    open('/sign-in');
    fireEvent.change(await screen.findByLabelText('Student ID'), { target: { value: 'abc' } });
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'pw' } });
    fireEvent.click(screen.getByRole('button', { name: 'Advisor' }));
    expect((screen.getByLabelText('Staff ID') as HTMLInputElement).value).toBe('');
    expect((screen.getByLabelText('Password') as HTMLInputElement).value).toBe('');
  });

  it('names the page in the browser tab', async () => {
    signInAs(server, STUDENT);
    open('/plan');
    await waitFor(() => expect(document.title).toBe('Plan next term · Academic Advisor'));
    await act(async () => void here.go('/record'));
    await waitFor(() => expect(document.title).toBe('Record · Academic Advisor'));
  });
});
