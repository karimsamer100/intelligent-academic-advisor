import { describe, expect, it } from 'vitest';
import { ar } from '../i18n/ar';
import { en } from '../i18n/en';
import { fillMessage } from '../i18n/I18nProvider';
import { levelLabel } from '../lib/format';
import { hoursLine, knownHours, loadLines } from '../lib/planHours';
import { matchesCourse } from '../lib/courseSearch';
import { matchesStudent } from '../lib/studentSearch';
import { starterCourses } from '../lib/starters';
import { verdictChip } from '../lib/answer';
import type { MessageKey } from '../i18n/en';

const t = (key: MessageKey, vars?: Record<string, string | number>) => fillMessage('en', en[key], vars);
const tAr = (key: MessageKey, vars?: Record<string, string | number>) => fillMessage('ar', ar[key], vars);

describe('counting words', () => {
  it('English has one and many', () => {
    expect([0, 1, 2, '1,200'].map((n) => t('pl.courses', { n }))).toEqual(['0 courses', '1 course', '2 courses', '1,200 courses']);
  });
  it('Arabic has one, two, a few and many', () => {
    expect([1, 2, 3, 10, 11, 100, 103].map((n) => tAr('pl.hours', { n }))).toEqual(['ساعة واحدة', 'ساعتين', '3 ساعات', '10 ساعات', '11 ساعة', '100 ساعة', '103 ساعات']);
  });
  it('a missing value stays visible instead of becoming "undefined"', () => {
    expect(fillMessage('en', '{a} and {b}', { a: 1 })).toBe('1 and {b}');
  });
});

describe('plan hours', () => {
  const fmt = String;
  it('adds only the hours that are known', () => {
    const load = knownHours([{ credit_hours: 3 }, { credit_hours: null }]);
    expect(load).toEqual({ hours: 3, unknown: 1 });
    expect(hoursLine(t, fmt, load)).toBe('At least 3 hours');
  });
  it('says each case of the limit', () => {
    expect(loadLines(t, fmt, { total: 21, maxHours: 18, maxCourses: 7, overLimit: true })).toEqual(['21 hours of 18 allowed']);
    expect(loadLines(t, fmt, { total: 20, maxHours: 18, maxCourses: null, overLimit: false })).toHaveLength(2);
    expect(loadLines(t, fmt, { total: 1, maxHours: null, overLimit: false })[0]).toMatch(/^1 hour\./);
  });
});

it('searches forgive spaces, letters written differently and case', () => {
  expect(matchesCourse({ code: 'CSE246', name: 'Operating Systems' }, 'cse-246')).toBe(true);
  expect(matchesCourse({ code: 'CSE246', name: 'Operating Systems' }, 'operating s')).toBe(true);
  expect(matchesCourse({ code: 'CSE246', name: null }, 'networks')).toBe(false);
  expect(matchesStudent({ display_name: 'X', display_name_ar: 'إسراء فاطمة', university_id: '99p0001' }, 'اسراء فاطمه')).toBe(true);
  expect(matchesStudent({ display_name: 'X', university_id: '99p0001' }, '99P')).toBe(true);
});

it('starter questions follow the regulation and skip finished courses', () => {
  expect(starterCourses('R23', ['CSE246'], 'en')[0]).toBe('Data Structures');
  expect(starterCourses('R18', ['CSE335'], 'ar')).not.toContain('نظم التشغيل');
  expect(starterCourses('R23', [], 'ar')[0]).toBe('نظم التشغيل');
});

it('a finished or current course is not a refusal', () => {
  expect(verdictChip({ kind: 'INELIGIBLE', academic_status: 'ALREADY_COMPLETED' }).key).toBe('kind.PASSED');
  expect(verdictChip({ kind: 'INELIGIBLE', academic_status: 'CURRENTLY_REGISTERED' }).key).toBe('kind.TAKING');
  expect(verdictChip({ kind: 'INELIGIBLE' }).key).toBe('kind.INELIGIBLE');
  expect(verdictChip({ kind: 'HOUR_LIMIT' }).tone).toBe('neutral');
});

it('SIS level names are translated in Arabic', () => {
  expect(levelLabel('Freshmen', 'ar')).toMatch(/الأول/);
  expect(levelLabel('Freshmen', 'en')).toBe('Freshmen');
});
