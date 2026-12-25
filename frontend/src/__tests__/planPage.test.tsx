// @vitest-environment jsdom
import { act, cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { course, here, normalServer, open, signInAs, STUDENT } from './support/app';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

let server: FakeServer;
beforeEach(() => {
  window.sessionStorage.clear();
  server = normalServer();
  signInAs(server, STUDENT);
  server.on('PUT /student/plan', (c) => ok({ course_codes: c.body.course_codes }));
});
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
const plan = (...codes: string[]) => ok({ course_codes: codes });
const add = async (slot: number, code: string) => {
  fireEvent.click(await screen.findByRole('button', { name: `Add a course to slot ${slot}` }));
  fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: new RegExp(code) }));
};
const board = () => screen.getByRole('list', { name: 'Next term' });
const checkResult = (over: Record<string, unknown> = {}, load: Record<string, unknown> = {}) =>
  ok({ status: 'VALID', authoritative: false, requires_human_review: false, load: { status: 'WITHIN_LIMIT', total_credit_hours: 6, course_count: 2, max_credit_hours: 18, max_course_count: 7, ...load }, courses: [], reasons: [], notice: '', ...over });

describe('the saved plan is never overwritten by mistake', () => {
  it('does not let the student edit a plan that did not load', async () => {
    server.on('GET /student/plan', fail(503, 'DATABASE_UNAVAILABLE'));
    open('/plan');
    await screen.findByText(/couldn’t load your saved plan/i);
    expect(screen.queryByRole('button', { name: /Add a course to slot/ })).toBeNull();
    server.on('GET /student/plan', plan('CSE246'));
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }));
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    expect(server.sent('PUT /student/plan')).toHaveLength(0);
  });

  it('sends the plan it started from, and asks when another device changed it', async () => {
    server.on('GET /student/plan', plan('CSE246'));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    server.on('PUT /student/plan', (c) => (c.body.base_course_codes.join() === 'CSE271' ? ok({ course_codes: c.body.course_codes }) : fail(409, 'PLAN_CHANGED')));
    server.on('GET /student/plan', plan('CSE271'));
    await add(2, 'CSE281');
    await screen.findByText(/changed on another device/i, undefined, { timeout: 3000 });
    expect(server.sent('PUT /student/plan')[0].body).toEqual({ course_codes: ['CSE246', 'CSE281'], base_course_codes: ['CSE246'] });
    fireEvent.click(screen.getByRole('button', { name: 'Keep this one' }));
    await screen.findByText('Plan saved');
    expect(server.sent('PUT /student/plan').at(-1)!.body.course_codes).toEqual(['CSE246', 'CSE281']);
  });

  it('can take the newer plan instead', async () => {
    server.on('GET /student/plan', plan('CSE246'));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    server.on('PUT /student/plan', fail(409, 'PLAN_CHANGED'));
    server.on('GET /student/plan', plan('CSE271'));
    await add(2, 'CSE281');
    fireEvent.click(await screen.findByRole('button', { name: 'Load the newer one' }, { timeout: 3000 }));
    await waitFor(() => expect(within(board()).getByText('CSE271')).toBeTruthy());
    expect(within(board()).queryByText('CSE281')).toBeNull();
  });

  it('a refresh right after a pick does not lose it', async () => {
    const page = open('/plan');
    await add(1, 'CSE246');
    // The tab closes before the save could be answered.
    server.on('PUT /student/plan', () => held().promise);
    await act(async () => void window.dispatchEvent(new Event('pagehide')));
    expect(server.sent('PUT /student/plan').at(-1)?.keepalive).toBe(true);
    page.unmount();
    await act(async () => {});
    // The request never arrived: the next load still has the pick and saves it.
    server.on('PUT /student/plan', (c) => ok({ course_codes: c.body.course_codes }));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    await screen.findByText('Plan saved', undefined, { timeout: 3000 });
  });
});

describe('plan numbers', () => {
  it('an unknown total is not shown as 0', async () => {
    server.on('GET /student/plan', plan('CSE246'));
    server.on('POST /student/plan/check', checkResult({ status: 'HUMAN_REVIEW_REQUIRED' }, { total_credit_hours: null }));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    fireEvent.click(screen.getAllByRole('button', { name: 'Check this plan' })[0]);
    await waitFor(() => expect(screen.getAllByText(/don’t know the hours/).length).toBeGreaterThan(0));
    expect(screen.queryByText(/^0 hours/)).toBeNull();
  });

  it('says at least when one course has no known hours', async () => {
    server.on('GET /student/plan', plan('CSE246', 'CSE999'));
    server.on('GET /student/plan/options', ok({ regulation: 'R23', program: 'CAIE', max_courses: 8, authoritative: false, notice: '', courses: [course('CSE246'), course('CSE999', { credit_hours: null })] }));
    open('/plan');
    await waitFor(() => expect(screen.getAllByText(/At least 3 hours/).length).toBeGreaterThan(0));
  });

  it('explains hours over the limit that the number of courses allows', async () => {
    server.on('GET /student/plan', plan('CSE246'));
    server.on('POST /student/plan/check', checkResult({}, { total_credit_hours: 20, course_count: 7 }));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    fireEvent.click(screen.getAllByRole('button', { name: 'Check this plan' })[0]);
    await waitFor(() => expect(screen.getAllByText(/over 18 hours.*up to 7 courses/i).length).toBeGreaterThan(0));
  });
});

describe('plan over the limit', () => {
  it('says that one course less is enough when the number of courses decides', async () => {
    server.on('GET /student/plan', plan('CSE246'));
    server.on('POST /student/plan/check', checkResult({ status: 'INVALID', reasons: ['LOAD_LIMIT_EXCEEDED'] }, { status: 'OVER_LIMIT', total_credit_hours: 18, course_count: 6, max_credit_hours: 14, max_course_count: 5 }));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE246')).toBeTruthy());
    fireEvent.click(screen.getAllByRole('button', { name: 'Check this plan' })[0]);
    await waitFor(() => expect(screen.getAllByText('Take out 1 course, or at least 4 credit hours.').length).toBeGreaterThan(0));
  });
});

describe('plan details', () => {
  it('asks before Reset clears the plan', async () => {
    const confirm = vi.spyOn(window, 'confirm').mockReturnValue(false);
    server.on('GET /student/plan', plan('CSE246'));
    open('/plan');
    fireEvent.click(await screen.findByRole('button', { name: 'Reset' }));
    expect(confirm).toHaveBeenCalled();
    expect(within(board()).getByText('CSE246')).toBeTruthy();
  });

  it('finds "CSE 246" and puts the focus on the course after a pick', async () => {
    open('/plan');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a course to slot 1' }));
    const dialog = screen.getByRole('dialog');
    expect(document.activeElement).toBe(within(dialog).getByRole('searchbox'));
    fireEvent.change(within(dialog).getByRole('searchbox'), { target: { value: 'CSE 246' } });
    fireEvent.click(within(dialog).getByRole('button', { name: /CSE246/ }));
    await waitFor(() => expect(document.activeElement?.getAttribute('aria-label')).toBe('Remove Course CSE246'));
  });

  it('a change of current courses updates the numbers on the home page', async () => {
    server.on('PUT /student/current-courses', (c) => ok({ courses: c.body.course_codes.map((code: string) => ({ code, name: code, credits: 3 })) }));
    open('/plan');
    const before = server.sent('GET /student/summary').length;
    fireEvent.click(await screen.findByRole('button', { name: 'Add a course' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /CSE246/ }));
    await waitFor(() => expect(server.sent('GET /student/summary').length).toBeGreaterThan(before));
    expect(server.sent('PUT /student/current-courses')[0].body).toEqual({ course_codes: ['CSE246'], base_course_codes: [] });
  });

  it('tells the student when the current list changed elsewhere', async () => {
    server.on('PUT /student/current-courses', () => {
      server.on('GET /student/current-courses', ok({ courses: [{ code: 'CSE341', name: 'Newer', credits: 3 }] }));
      return fail(409, 'CURRENT_COURSES_CHANGED');
    });
    open('/plan');
    fireEvent.click(await screen.findByRole('button', { name: 'Add a course' }));
    fireEvent.click(within(screen.getByRole('dialog')).getByRole('button', { name: /CSE246/ }));
    await screen.findByText(/list changed on another device/i);
    await screen.findByText('Newer');
    expect(here.path).toBe('/plan');
  });
});

describe('the hours a course needs', () => {
  const project = (over: Record<string, unknown>) => {
    server.on('GET /student/plan/options', ok({ regulation: 'R23', program: 'CAIE', max_courses: 8, authoritative: false, notice: '', courses: [course('CSE246'), course('CSE392', { status: 'NOT_ELIGIBLE', needs_hours: 101, has_hours: 60, ...over })] }));
  };
  const picker = async () => {
    fireEvent.click(await screen.findByRole('button', { name: 'Add a course to slot 1' }));
    return within(screen.getByRole('dialog'));
  };

  it('shows how many hours are needed and how many are passed', async () => {
    project({});
    open('/plan');
    const option = (await picker()).getByRole('button', { name: /CSE392/ }) as HTMLButtonElement;
    expect(option.textContent).toContain('Needs 101 passed hours (60 so far)');
    expect(option.disabled).toBe(true);
  });

  it('shows the missing course and the missing hours together', async () => {
    project({ missing: ['CSE141'] });
    open('/plan');
    expect((await picker()).getByRole('button', { name: /CSE392/ }).textContent).toContain('Needs CSE141 · Needs 101 passed hours (60 so far)');
  });

  it('says when this term’s courses would be enough', async () => {
    project({ status: 'CONDITIONAL', has_hours: 95 });
    open('/plan');
    const option = (await picker()).getByRole('button', { name: /CSE392/ }) as HTMLButtonElement;
    expect(option.textContent).toContain('If you pass this term’s courses (needs 101 passed hours)');
    expect(option.disabled).toBe(false);
  });

  it('tells the student to take the course out when the plan is checked', async () => {
    server.on('GET /student/plan', plan('CSE392'));
    project({});
    server.on('POST /student/plan/check', checkResult({ status: 'INVALID', courses: [course('CSE392', { status: 'NOT_ELIGIBLE', missing: [], needs_hours: 101, has_hours: 60 })] }));
    open('/plan');
    await waitFor(() => expect(within(board()).getByText('CSE392')).toBeTruthy());
    fireEvent.click(screen.getAllByRole('button', { name: 'Check this plan' })[0]);
    expect((await screen.findAllByText('Take out CSE392 for now. It opens after 101 passed hours.')).length).toBeGreaterThan(0);
  });
});
