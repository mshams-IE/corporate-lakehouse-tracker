import {describe, expect, it} from 'vitest';
import {sourceRoute, splitCitations} from './citations';

describe('citations', () => {
  it('splits text around both citation styles', () => {
    const parts = splitCitations('CRM is late {use_cases/abc-1} and see [[dependencies/d9]] for why.');
    expect(parts.map((p) => p.type)).toEqual(['text', 'link', 'text', 'link', 'text']);
    expect(parts[1]).toMatchObject({kind: 'use_cases', id: 'abc-1'});
    expect(parts[3]).toMatchObject({kind: 'dependencies', id: 'd9'});
  });

  it('returns plain text unchanged', () => {
    expect(splitCitations('nothing here')).toEqual([{type: 'text', text: 'nothing here'}]);
  });

  it('routes sources to pages', () => {
    expect(sourceRoute('use_cases/x1')).toBe('/use-cases/x1');
    expect(sourceRoute('effort/e1')).toBe('/team');
    expect(sourceRoute('unknown/1')).toBeNull();
  });
});
