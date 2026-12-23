// @vitest-environment jsdom
import { cleanup, fireEvent, screen, waitFor, within } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { here, normalServer, open, PROFILE, PROGRESS, signInAs, STUDENT, SUMMARY } from './support/app';
import { fail, held, ok, type FakeServer } from './support/fakeServer';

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
const group = (id: string, required: number, earned: number, over: Record<string, unknown> = {}) => ({
  id, unit: 'courses', required, earned, in_progress: 0, requires_review: false, courses: [], ...over,
});
const credits = (completed: number, remaining: number) => ok({ ...SUMMARY, credits: { completed, required: 144, remaining } });
const training = (done: number) => ok({ ...PROFILE, field_training: { ...PROFILE.field_training, weeks_completed: done } });

describe('a student with no record yet', () => {
  beforeEach(() => {
    for (const path of ['/student/summary', '/student/profile', '/student/course-history', '/student/degree-progress', '/student/plan', '/student/current-courses', '/student/plan/options'])
      server.on(`GET ${path}`, fail(404, 'STUDENT_NOT_FOUND'));
  });
  it.each(['/', '/progress', '/record', '/plan'])('%s offers the import, not an error', async (path) => {
    open(path);
    expect((await screen.findByRole('link', { name: 'Import my record' })).getAttribute('href')).toBe('/import');
    expect(screen.queryByRole('alert')).toBeNull();
  });
});

describe('a profile that did not load', () => {
  it.each(['/', '/record'])('%s says so and can try again', async (path) => {
    server.on('GET /student/profile', fail(503, 'DATABASE_UNAVAILABLE'));
    server.on('GET /student/course-history', ok([{ term_id: 'fall-2022', label_en: 'Fall 2022', label_ar: 'خريف 2022', term_gpa: 3, courses: [{ code: 'CSE221', name_en: 'Logic Design', name_ar: '', credits: 4, grade: 'A', status: 'PASSED' }] }]));
    open(path);
    const note = await screen.findByText(/couldn’t load your GPA/i);
    server.on('GET /student/profile', ok(PROFILE));
    fireEvent.click(within(note.closest('[role="alert"]') as HTMLElement).getByRole('button', { name: 'Try again' }));
    await screen.findByText('3.10');
    expect(screen.queryByText(/couldn’t load your GPA/i)).toBeNull();
  });
});

describe('grades in Arabic', () => {
  const passed = { code: 'CSE221', name_en: 'Logic Design', name_ar: '', credits: 4, grade: 'B+', status: 'PASSED' };

  it('the sign stays after the letter in the record', async () => {
    server.on('GET /student/course-history', ok([{ term_id: 'fall-2022', label_en: 'Fall 2022', label_ar: 'خريف 2022', term_gpa: 2.45, courses: [passed] }]));
    open('/record', 'ar');
    expect((await screen.findByText('B+')).getAttribute('dir')).toBe('ltr');
  });

  it('the sign stays after the letter in the degree progress', async () => {
    server.on('GET /student/degree-progress', ok({ ...PROGRESS, groups: [group('technical_electives', 7, 1, { courses: [{ code: 'CSE221', name: 'Logic Design', status: 'passed', grade: 'B+' }] })] }));
    open('/progress', 'ar');
    // Isolated left to right inside the Arabic sentence.
    await screen.findByText(/\u2066B\+\u2069/);
  });
});

describe('graduation numbers', () => {
  it('explains earned hours that do not count', async () => {
    server.on('GET /student/summary', credits(153, 6));
    open('/');
    await screen.findByText(/138 of your 153 earned hours count toward the 144/);
  });

  it('hours left on Degree progress match the home page', async () => {
    server.on('GET /student/summary', credits(153, 6));
    server.on('GET /student/profile', ok({ ...PROFILE, credits_in_progress: 3 }));
    open('/progress');
    await screen.findByText('3 not started');
  });

  it('no hours left does not mean finished', async () => {
    server.on('GET /student/summary', credits(144, 0));
    server.on('GET /student/degree-progress', ok({ ...PROGRESS, groups: [group('technical_electives', 7, 5)] }));
    open('/');
    const note = await screen.findByText(/Your hours are done/);
    expect(note.textContent).toMatch(/Technical electives/);
    expect(note.textContent).toMatch(/Field training/);
  });

  it('says so when everything is done', async () => {
    server.on('GET /student/summary', credits(144, 0));
    server.on('GET /student/profile', training(8));
    server.on('GET /student/degree-progress', ok({ ...PROGRESS, groups: [group('technical_electives', 7, 7), group('required', 100, 100, { unit: 'credits' })] }));
    open('/progress');
    expect((await screen.findAllByText(/Everything we can check is done/)).length).toBeGreaterThan(0);
    expect(screen.queryByText(/0 technical electives left/)).toBeNull();
    expect(screen.getAllByText('Technical electives done').length).toBeGreaterThan(0);
  });

  it('offers another try when the requirements do not load', async () => {
    server.on('GET /student/degree-progress', fail(503, 'ACADEMIC_DATA_UNAVAILABLE'));
    open('/progress');
    await screen.findByText(/course data is unavailable/);
    server.on('GET /student/degree-progress', ok({ ...PROGRESS, groups: [group('technical_electives', 7, 5)] }));
    fireEvent.click(screen.getByRole('button', { name: /Try again/ }));
    await waitFor(() => expect(screen.getAllByText('Technical electives').length).toBeGreaterThan(0));
  });

  it('shows the difference from the SIS total', async () => {
    server.on('GET /student/profile', ok({ ...PROFILE, credits_check: { sis_hours: 63, counted_hours: 60, matches: false } }));
    open('/progress');
    await screen.findByText(/SIS says 63 hours/);
  });
});

describe('the record', () => {
  it.each(['/', '/progress', '/record'])('%s says when part of it could not be read', async (path) => {
    server.on('GET /student/profile', ok({ ...PROFILE, history_coverage: 'PARTIAL' }));
    server.on('GET /student/course-history', ok([{ term_id: 't', label_en: 'Fall 2024', label_ar: 'خريف 2024', term_gpa: null, courses: [{ code: 'CSE131', name_en: 'P', name_ar: null, credits: 3, grade: null, status: 'PASSED' }] }]));
    open(path);
    await screen.findByText(/Some rows of your record couldn’t be read/);
  });

  it('a pass with no grade shows a dash', async () => {
    server.on('GET /student/course-history', ok([{ term_id: 't', label_en: 'Fall 2024', label_ar: 'خريف 2024', term_gpa: 3, courses: [{ code: 'CSE131', name_en: 'Prog', name_ar: null, credits: 1, grade: null, status: 'PASSED' }] }]));
    open('/record');
    await screen.findByText('Prog');
    expect(screen.getByText('—')).toBeTruthy();
    expect(screen.getByText(/1 course · 1 hour · Term GPA 3.00/)).toBeTruthy();
  });
});

describe('home page', () => {
  it('suggests courses the student has not passed', async () => {
    server.on('GET /student/summary', ok({ ...SUMMARY, passed_courses: ['CSE246', 'CSE243'] }));
    open('/');
    await screen.findByText('Can I register Algorithms next term?');
    expect(screen.queryByText(/Operating Systems|Data Structures/)).toBeNull();
  });

  it('Talk to my advisor writes to the advisor, not the assistant', async () => {
    server.on('GET /student/profile', ok({ ...PROFILE, gpa: 1.8, academic_standing: 'WARNING', standing_reason: { term: 'Fall 2024', cumulative_gpa: 1.8, threshold: 2 } }));
    open('/');
    fireEvent.click(await screen.findByText('Talk to my advisor'));
    await waitFor(() => expect(here.path).toBe('/cases/ask'));
    expect(((await screen.findByLabelText('Your question')) as HTMLTextAreaElement).value).toMatch(/GPA/);
    expect(server.sent('POST /chat')).toHaveLength(0);
  });

  it('shows the note about the numbers in the language of the page', async () => {
    open('/', 'ar');
    await screen.findByText('محسوب من سجلك للتخطيط، ومش مراجعة رسمية.');
    expect(screen.queryByText(SUMMARY.notice)).toBeNull();
    expect(screen.getAllByText(/التالت \(Junior\)/).length).toBeGreaterThan(0);
  });
});

describe('sources', () => {
  const citation = (rule: string) => ({ source_id: 'SRC-BYLAW', page: 5, rule_id: rule });
  const openSource = async () => {
    server.on('GET /chat/sessions/A', ok({ session_id: 'A', title: 'T', created_at: '', updated_at: '', turns: [{ turn_index: 0, user_message: 'q', assistant_answer: 'a', created_at: '2026-12-01T10:00:00Z', grounding_status: 'GROUNDED', requires_human_review: false, citations: [], language: 'ENGLISH', receipt: null, verdicts: [{ call_id: '1', kind: 'COURSE_INFORMATION', headline: 'h', course_code: null, course_name: null, citations: [citation('R1'), citation('R2')], uncertainty: [], requires_human_review: false, source_basis: 'PLANNING', courses_to_pass: [] }] }] }));
    open('/c/A');
    fireEvent.click(await screen.findByRole('button', { name: /p\. 5/ }));
  };
  it('one text that fails does not hide the others', async () => {
    server.on('GET /sources/text', (c) => (c.path.includes('R1') ? fail(503, 'X') : ok({ text: 'the second rule', title: null, kind: 'RULE', is_summary: false })));
    await openSource();
    await screen.findByText('the second rule');
    expect(screen.getByRole('alert').textContent).toMatch(/may not be all of it/);
  });
  it('a summary is not presented as a quote', async () => {
    server.on('GET /sources/text', (c) => ok({ text: `about ${c.path}`, title: null, kind: 'RULE', is_summary: true }));
    await openSource();
    expect((await screen.findAllByText(/Summary of the rule, not its exact words/)).length).toBeGreaterThan(0);
  });
});

it('an unavailable service is not called the conversation history', async () => {
  server.on('GET /student/course-history', () => held().promise);
  server.on('GET /cases/mine', fail(503, 'DATABASE_UNAVAILABLE'));
  open('/cases');
  await screen.findByText(/This service is unavailable right now/);
});
