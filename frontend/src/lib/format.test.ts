import {describe, expect, it} from 'vitest';
import {ago, describeValue, mondayOf, pct, signed, toCsvValue} from './format';

describe('format helpers', () => {
  it('finds the Monday of a week', () => {
    expect(mondayOf('2026-12-02')).toBe('2026-11-30');
    expect(mondayOf('2026-11-30')).toBe('2026-11-30');
    expect(mondayOf('2026-12-06')).toBe('2026-11-30');
  });

  it('formats signed deltas and ignores non-numbers', () => {
    expect(signed(2)).toBe('+2');
    expect(signed(-1.26)).toBe('-1.3');
    expect(signed(0)).toBe('0');
    expect(signed('x')).toBe('');
  });

  it('computes percentages safely', () => {
    expect(pct(1, 4)).toBe(25);
    expect(pct(0, 0)).toBe(0);
  });

  it('describes empty and object values', () => {
    expect(describeValue('')).toBe('empty');
    expect(describeValue(null)).toBe('empty');
    expect(describeValue({a: 1})).toBe('{"a":1}');
    expect(describeValue(3)).toBe('3');
  });

  it('quotes CSV values that need it', () => {
    expect(toCsvValue('a,b')).toBe('"a,b"');
    expect(toCsvValue('say "hi"')).toBe('"say ""hi"""');
    expect(toCsvValue(null)).toBe('');
  });

  it('describes relative days', () => {
    const now = new Date('2026-12-10T12:00:00Z');
    expect(ago('2026-12-10T08:00:00Z', now)).toBe('today');
    expect(ago('2026-12-09T08:00:00Z', now)).toBe('yesterday');
    expect(ago('2026-12-05T08:00:00Z', now)).toBe('5 days ago');
  });
});
