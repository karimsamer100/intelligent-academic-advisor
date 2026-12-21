import { describe, expect, it } from 'vitest';
import { resolveUseMock } from '../api/client';
import { clearChatCache, readChatCache, writeChatCache } from '../lib/chatCache';
import { recentTermGpas, sparkPoints } from '../lib/gpa';

describe('mock switch (audit F09)', () => {
  it('follows an explicit VITE_USE_MOCK', () => {
    expect(resolveUseMock('true', true)).toBe(true);
    expect(resolveUseMock('FALSE', false)).toBe(false);
  });

  it('never defaults to mock data in a production build', () => {
    expect(resolveUseMock(undefined, true)).toBe(false);
    expect(resolveUseMock('', true)).toBe(false);
    expect(resolveUseMock(undefined, false)).toBe(true);
  });
});

describe('chat cache (audit F06)', () => {
  it('only returns a conversation to the account that created it', () => {
    clearChatCache();
    writeChatCache('99P0001', 's1', 'Can I take CSE221?', [1, 2]);
    expect(readChatCache('99P0001', 's1')).toEqual({ title: 'Can I take CSE221?', turns: [1, 2] });
    expect(readChatCache('99P0002', 's1')).toBeUndefined();
    expect(readChatCache(undefined, 's1')).toBeUndefined();
  });

  it('is empty after sign-out', () => {
    writeChatCache('99P0001', 's1', 't', [1]);
    clearChatCache();
    expect(readChatCache('99P0001', 's1')).toBeUndefined();
  });
});

describe('GPA trend (audit F30)', () => {
  it('uses the newest terms (history is newest first) and draws them oldest to newest', () => {
    const history = [3.6, 3.4, null, 3.0, 2.8, 2.6, 2.4].map((term_gpa) => ({ term_gpa }));
    expect(recentTermGpas(history)).toEqual([2.6, 2.8, 3.0, 3.4, 3.6]);
  });

  it('keeps every point inside the box, even far from the old 2.2-3.2 window', () => {
    for (const values of [[0.9, 1.4], [3.9, 4.0], [2.0, 2.0]]) {
      for (const point of sparkPoints(values, false).split(' ')) {
        const y = Number(point.split(',')[1]);
        expect(y).toBeGreaterThanOrEqual(2);
        expect(y).toBeLessThanOrEqual(28);
      }
    }
  });
});
