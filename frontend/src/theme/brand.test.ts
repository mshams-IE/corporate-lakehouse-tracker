import {describe, expect, it} from 'vitest';
import {brandCss, brandTokens, colorScale, contrast, ensureContrast, mergeDetected, quantize, suggestPalettes, textOn} from './brand';

describe('brand colour math', () => {
  it('keeps the brand colour exactly at shade 6', () => {
    const scale = colorScale('#5555F9');
    expect(scale[6]).toBe('#5555F9');
    expect(scale).toHaveLength(10);
  });

  it('darkens a faint colour until text on white is readable', () => {
    const fixed = ensureContrast('#FFB000', '#FFFFFF', 4.5);
    expect(contrast(fixed, '#FFFFFF')).toBeGreaterThanOrEqual(4.5);
    expect(ensureContrast('#087563', '#FFFFFF')).toBe('#087563');
  });

  it('picks dark text on light brand colours', () => {
    expect(textOn('#FFD400')).toBe('#101418');
    expect(textOn('#120046')).toBe('#FFFFFF');
  });

  it('reports and auto-fixes contrast problems', () => {
    const t = brandTokens({primary: '#FFB000', accent: '#00C2FF', neutral: '#222222'});
    const light = t.checks.find((c) => c.label.includes('light mode') && c.label.startsWith('Brand'))!;
    expect(light.ratio).toBeLessThan(4.5);
    expect(light.adjusted).toBeDefined();
    expect(t.light['--rv-brand']).toBe(light.adjusted);
  });

  it('writes CSS for light and dark mode', () => {
    const css = brandCss({primary: '#5555F9', accent: '#FF550D', neutral: '#120046'});
    expect(css).toContain('--brand-primary: #5555F9');
    expect(css).toContain("[data-mantine-color-scheme='dark']");
    expect(css).toContain('--monjez-ai: #FF550D');
  });
});

describe('colour detection', () => {
  it('finds the main colours of an image and ignores white and transparent pixels', () => {
    const px: number[] = [];
    const add = (r: number, g: number, b: number, a: number, n: number) => {
      for (let i = 0; i < n; i++) px.push(r, g, b, a);
    };
    add(255, 85, 13, 255, 60);
    add(18, 0, 70, 255, 30);
    add(255, 255, 255, 255, 200);
    add(10, 200, 10, 0, 100);
    const found = quantize(px);
    expect(found[0]!.hex).toBe('#FF550D');
    expect(found[1]!.hex).toBe('#120046');
    expect(found).toHaveLength(2);
  });

  it('suggests primary, accent and neutral from detected colours', () => {
    const detected = mergeDetected(
      [{hex: '#FF550D', weight: 70, sources: ['logo']}],
      [
        {hex: '#5555F9', weight: 300, sources: ['stylesheet']},
        {hex: '#120046', weight: 200, sources: ['stylesheet']},
        {hex: '#413CC3', weight: 40, sources: ['stylesheet']},
      ],
    );
    const [best, ...rest] = suggestPalettes(detected);
    // The logo colour leads; the swapped palette offers the website's main colour as primary.
    expect(best!.colors).toEqual({primary: '#FF550D', accent: '#5555F9', neutral: '#120046'});
    expect(rest[0]!.colors.primary).toBe('#5555F9');
  });

  it('makes a palette from a single colour', () => {
    const [only] = suggestPalettes([{hex: '#0055A5', weight: 10, sources: ['logo']}]);
    expect(only!.colors.primary).toBe('#0055A5');
    expect(only!.colors.accent).not.toBe('#0055A5');
  });
});
