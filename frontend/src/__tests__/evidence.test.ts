import { describe, expect, it } from 'vitest';
import { looseCitations, uniqueCitations } from '../lib/answer';
import { newId } from '../lib/newId';

describe('citations', () => {
  it('shows one source per page but keeps every rule and chunk cited there', () => {
    const list = uniqueCitations([
      { source_id: 'S', page: 3, rule_id: 'R1' },
      { source_id: 'S', page: 3, rule_id: 'R2' },
      { source_id: 'S', page: 3, rule_id: 'R1' },
      { source_id: 'S', page: 4, chunk_id: 'c1' },
    ]);
    expect(list.map((c) => [c.page, c.refs])).toEqual([
      [3, [{ rule_id: 'R1' }, { rule_id: 'R2' }]],
      [4, [{ chunk_id: 'c1' }]],
    ]);
  });
  it('keeps the rule id of citations stored in old turns', () => {
    expect(looseCitations([{ source_id: 'S', page: 1, rule_id: 'R1' }, { page: 2 }])).toEqual([
      { source_id: 'S', page: 1, rule_id: 'R1', chunk_id: null },
    ]);
  });
});

describe('newId', () => {
  it('makes a v4 UUID without crypto.randomUUID (plain-http address)', () => {
    const original = crypto.randomUUID;
    Object.defineProperty(crypto, 'randomUUID', { value: undefined, configurable: true });
    try {
      expect(newId()).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
    } finally {
      Object.defineProperty(crypto, 'randomUUID', { value: original, configurable: true });
    }
  });
});
