import { describe, expect, it } from 'vitest';
import { ar } from '../i18n/ar';
import { en } from '../i18n/en';

const vars = (s: string) => [...s.matchAll(/\{(\w+)\}/g)].map((m) => m[1]).sort();

describe('translations', () => {
  it('Arabic has every English key, and nothing empty', () => {
    for (const key of Object.keys(en) as Array<keyof typeof en>) {
      expect(ar[key], key).toBeTruthy();
    }
  });

  it('Arabic uses the same placeholders as English', () => {
    const wrong = (Object.keys(en) as Array<keyof typeof en>).filter(
      (k) => vars(en[k]).join(',') !== vars(ar[k]).join(','),
    );
    expect(wrong).toEqual([]);
  });
});
