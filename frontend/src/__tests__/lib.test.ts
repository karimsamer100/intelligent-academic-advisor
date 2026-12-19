import { describe, expect, it } from 'vitest';
import { splitGovernance, uniqueCitations } from '../lib/answer';
import { caseLabel, DASH, latinDigits, num, regulationYear, repliesOf } from '../lib/format';
import { trainingCaption } from '../lib/training';

const t = (key: string, v?: Record<string, string | number>) => `${key}${v ? JSON.stringify(v) : ''}`;

describe('format', () => {
  it('shows a dash for missing numbers, never 0', () => {
    expect(num(null)).toBe(DASH);
    expect(num(undefined)).toBe(DASH);
    expect(num(0)).toBe('0');
  });

  it('reads regulations and case ids', () => {
    expect(regulationYear('R23')).toBe('2023');
    expect(regulationYear(null)).toBe(DASH);
    expect(caseLabel('bdd5f5a6-a71a-4991-9bee-ee7ea3764157')).toBe('BDD5F5A6');
    expect(latinDigits('٢٠٢٣')).toBe('2023');
  });

  it('keeps the advisor reply thread in order, with a fallback to the single reply', () => {
    const a = { text: 'one', sent_at: '2026-12-19T10:00:00Z', advisor_name: 'Dr. A' };
    const b = { ...a, text: 'two' };
    expect(repliesOf({ advisor_reply: b, advisor_replies: [a, b] }).map((r) => r.text)).toEqual(['one', 'two']);
    expect(repliesOf({ advisor_reply: a })).toEqual([a]);
    expect(repliesOf({ advisor_reply: null })).toEqual([]);
  });
});

describe('answers', () => {
  it('splits governance lines without changing the text', () => {
    const text = 'Body line.\n\nNot an official decision.\nConfirm with your advisor.';
    const { body, governance } = splitGovernance(text);
    expect(`${body}\n\n${governance.join('\n')}`).toBe(text);
    expect(governance).toHaveLength(2);
  });

  it('lists each source page once', () => {
    const c = { source_id: 'SRC', page: 3 };
    expect(uniqueCitations([c, c, { source_id: 'SRC', page: 4 }])).toHaveLength(2);
  });
});

describe('field training caption', () => {
  it('uses approved weeks when the status is unknown', () => {
    const caption = trainingCaption(t as never, String, { status: null, opens_at_credits: null, weeks_completed: 0, weeks_required: 8 }, 39);
    expect(caption).toBe('progress.trainingProgress{"done":"0","total":"8"}');
  });

  it('says "not available" only when nothing is known', () => {
    expect(trainingCaption(t as never, String, undefined, null)).toBe('common.unavailable');
  });
});
