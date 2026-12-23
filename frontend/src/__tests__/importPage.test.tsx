// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { here, normalServer, open, signInAs, STUDENT } from './support/app';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
const preview = (over: Record<string, unknown> = {}) => ({
  terms_found: 1, issues_count: 0, history_coverage: 'COMPLETE', credits_check: null, missing_courses: [], profile: null,
  rows: [{ line: 1, code: 'CSE131', name: 'Programming', term: 'Fall 2024', grade: 'A', issue: null }], ...over,
});
beforeEach(() => {
  window.sessionStorage.clear();
  server = normalServer();
  signInAs(server, STUDENT);
  server.on('POST /student/record/confirm', { status: 204 });
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const read = async () => {
  fireEvent.change(await screen.findByLabelText('Your academic history'), { target: { value: 'pasted text' } });
  fireEvent.click(screen.getByRole('button', { name: 'Read my record' }));
};
const saveButton = () => screen.findByRole('button', { name: 'Save my record' }) as Promise<HTMLButtonElement>;

describe('a paste shorter than the saved record', () => {
  it('lists the courses that would go and saves only when the student agrees', async () => {
    server.on('POST /student/record/preview', ok(preview({ missing_courses: [{ code: 'CSE141', name: 'Data Things' }] })));
    open('/import');
    await read();
    expect((await saveButton()).disabled).toBe(true);
    expect(screen.getByText('CSE141')).toBeTruthy();
    fireEvent.click(screen.getByRole('checkbox'));
    fireEvent.click(await saveButton());
    await waitFor(() => expect(server.sent('POST /student/record/confirm')).toHaveLength(1));
    expect(server.sent('POST /student/record/confirm')[0].body).toEqual({ text: 'pasted text', accept_missing_courses: true });
  });

  it('does not ask for a complete paste', async () => {
    server.on('POST /student/record/preview', ok(preview()));
    open('/import');
    await read();
    expect((await saveButton()).disabled).toBe(false);
    fireEvent.click(await saveButton());
    await waitFor(() => expect(here.path).toBe('/'));
    expect(server.sent('POST /student/record/confirm')[0].body).toEqual({ text: 'pasted text' });
  });

  it('shows the list when the record changed after the check', async () => {
    server.on('POST /student/record/preview', ok(preview()));
    open('/import');
    await read();
    await saveButton();
    server.on('POST /student/record/preview', ok(preview({ missing_courses: [{ code: 'CSE141', name: 'Data Things' }] })));
    server.on('POST /student/record/confirm', fail(409, 'RECORD_WOULD_LOSE_COURSES'));
    fireEvent.click(await saveButton());
    await screen.findByText('CSE141');
    expect((await saveButton()).disabled).toBe(true);
  });
});

it('a save that ends after the student left does not pull them back', async () => {
  const slow = held();
  server.on('POST /student/record/preview', ok(preview()));
  server.on('POST /student/record/confirm', () => slow.promise);
  open('/import');
  await read();
  fireEvent.click(await saveButton());
  await act(async () => void here.go('/record'));
  await act(async () => slow.release({ status: 204 }));
  expect(here.path).toBe('/record');
});

it('a save that is refused says why', async () => {
  server.on('POST /student/record/preview', ok(preview()));
  server.on('POST /student/record/confirm', fail(422, 'SIS_IDENTITY_MISMATCH'));
  open('/import');
  await read();
  fireEvent.click(await saveButton());
  await screen.findByText(/another student|different student|not your/i);
});
