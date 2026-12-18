import { describe, it, expect } from 'vitest';
import { toIsoUtcString } from '../../src/lib/utils';

describe('toIsoUtcString Timestamp Serialization', () => {
  it('serializes Date object to ISO 8601 UTC string', () => {
    const d = new Date('2026-12-13T17:02:39Z');
    const iso = toIsoUtcString(d);
    expect(iso).toBe('2026-12-13T17:02:39.000Z');
  });

  it('serializes valid ISO date string to ISO 8601 UTC string', () => {
    const raw = '2026-12-13T17:02:39+02:00';
    const iso = toIsoUtcString(raw);
    expect(iso).toContain('2026-12-13T');
  });

  it('serializes timestamp number to ISO 8601 UTC string', () => {
    const ts = Date.UTC(2026, 11, 13, 17, 2, 39);
    const iso = toIsoUtcString(ts);
    expect(iso).toBe('2026-12-13T17:02:39.000Z');
  });

  it('throws error on invalid date input', () => {
    expect(() => toIsoUtcString('not-a-date')).toThrow();
  });
});
