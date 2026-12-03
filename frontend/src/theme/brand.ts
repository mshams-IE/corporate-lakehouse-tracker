import type {MantineColorsTuple} from '@mantine/core';

/** A reusable brand: one per customer or project. Built-ins come from the server too. */
export interface BrandColors {
  primary: string;
  accent: string;
  neutral: string;
}

export interface BrandTheme {
  id: string;
  name: string;
  app_title: string;
  subtitle: string;
  logo: string | null;
  logo_dark: string | null;
  powered_by: {name: string; logo: string | null} | null;
  colors: BrandColors;
  website?: string | null;
  builtin?: boolean;
}

export interface BrandState {
  active_id: string;
  default_id: string;
  themes: BrandTheme[];
}

/** Same as the server's default, used before the first response and if the server cannot be reached. */
export const CLOUDERA_THEME: BrandTheme = {
  id: 'cloudera',
  name: 'Cloudera',
  app_title: 'Use Case Command Center',
  subtitle: 'AI use case portfolio',
  logo: '/brand/cloudera-logo.png',
  logo_dark: null,
  powered_by: null,
  colors: {primary: '#5555F9', accent: '#FF550D', neutral: '#120046'},
  website: 'https://www.cloudera.com',
  builtin: true,
};

// ------------------------------------------------------------------ colour math

type RGB = [number, number, number];

export function isHex(v: string): boolean {
  return /^#[0-9a-f]{6}$/i.test(v.trim());
}

export function hexToRgb(hex: string): RGB {
  let h = hex.trim().replace('#', '');
  if (h.length === 3) h = h.replace(/./g, (c) => c + c);
  const n = parseInt(h.slice(0, 6), 16);
  return Number.isNaN(n) ? [0, 0, 0] : [(n >> 16) & 255, (n >> 8) & 255, n & 255];
}

export function rgbToHex([r, g, b]: RGB): string {
  return '#' + [r, g, b].map((v) => Math.round(Math.max(0, Math.min(255, v))).toString(16).padStart(2, '0')).join('').toUpperCase();
}

export function rgbToHsl([r, g, b]: RGB): [number, number, number] {
  r /= 255;
  g /= 255;
  b /= 255;
  const max = Math.max(r, g, b);
  const min = Math.min(r, g, b);
  const l = (max + min) / 2;
  if (max === min) return [0, 0, l];
  const d = max - min;
  const s = l > 0.5 ? d / (2 - max - min) : d / (max + min);
  let h = max === r ? (g - b) / d + (g < b ? 6 : 0) : max === g ? (b - r) / d + 2 : (r - g) / d + 4;
  h *= 60;
  return [h, s, l];
}

export function hslToRgb(h: number, s: number, l: number): RGB {
  h = ((h % 360) + 360) % 360;
  const c = (1 - Math.abs(2 * l - 1)) * s;
  const x = c * (1 - Math.abs(((h / 60) % 2) - 1));
  const m = l - c / 2;
  const [r, g, b] = h < 60 ? [c, x, 0] : h < 120 ? [x, c, 0] : h < 180 ? [0, c, x] : h < 240 ? [0, x, c] : h < 300 ? [x, 0, c] : [c, 0, x];
  return [(r + m) * 255, (g + m) * 255, (b + m) * 255];
}

export const hsl = (hex: string) => rgbToHsl(hexToRgb(hex));

/** Mix `a` toward `b` by t (0 = a, 1 = b). */
export function mix(a: string, b: string, t: number): string {
  const x = hexToRgb(a);
  const y = hexToRgb(b);
  return rgbToHex([x[0] + (y[0] - x[0]) * t, x[1] + (y[1] - x[1]) * t, x[2] + (y[2] - x[2]) * t]);
}

export function luminance(hex: string): number {
  const [r, g, b] = hexToRgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

export function contrast(a: string, b: string): number {
  const la = luminance(a);
  const lb = luminance(b);
  return (Math.max(la, lb) + 0.05) / (Math.min(la, lb) + 0.05);
}

/** White or near-black, whichever reads better on `bg`. */
export function textOn(bg: string): string {
  return contrast('#FFFFFF', bg) >= contrast('#101418', bg) ? '#FFFFFF' : '#101418';
}

/** Nudge `fg` lighter or darker until it reaches `min` contrast on `bg`. Returns `fg` when it already does. */
export function ensureContrast(fg: string, bg: string, min = 4.5): string {
  if (contrast(fg, bg) >= min) return fg;
  const target = luminance(bg) > 0.4 ? '#000000' : '#FFFFFF';
  for (let t = 0.04; t <= 1; t += 0.04) {
    const c = mix(fg, target, t);
    if (contrast(c, bg) >= min) return c;
  }
  return target;
}

export const rgbList = (hex: string) => hexToRgb(hex).join(', ');

export function hueDistance(a: string, b: string): number {
  const d = Math.abs(hsl(a)[0] - hsl(b)[0]) % 360;
  return d > 180 ? 360 - d : d;
}

/** Ten Mantine shades with the brand colour exactly at shade 6. */
export function colorScale(base: string): MantineColorsTuple {
  const tints = [0.9, 0.78, 0.62, 0.45, 0.28, 0.12].map((t) => mix(base, '#FFFFFF', t));
  const shades = [0.18, 0.34, 0.5].map((t) => mix(base, '#000000', t));
  return [...tints, base, ...shades] as unknown as MantineColorsTuple;
}

// ------------------------------------------------------------------ derived design tokens

export interface BrandTokens {
  light: Record<string, string>;
  dark: Record<string, string>;
  /** Values also needed in JavaScript (charts, the lakehouse frame). */
  js: {primary: string; deep: string; accent: string; primaryDark: string; accentText: string};
  checks: ContrastCheck[];
}

export interface ContrastCheck {
  label: string;
  fg: string;
  bg: string;
  ratio: number;
  min: number;
  /** Colour the app uses instead when the brand colour is too faint. */
  adjusted?: string;
}

export function darkSurfaces(colors: BrandColors) {
  const [h, s] = hsl(colors.neutral);
  const sat = Math.min(Math.max(s, 0.12), 0.42);
  return {surface: rgbToHex(hslToRgb(h, sat, 0.07)), elevated: rgbToHex(hslToRgb(h, sat * 0.9, 0.105))};
}

export function brandTokens(colors: BrandColors): BrandTokens {
  const {primary, accent, neutral} = colors;
  const white = '#FFFFFF';
  const dark = darkSurfaces(colors);
  const scale = colorScale(primary);
  const deep = scale[8];
  const primaryText = ensureContrast(primary, white, 4.5);
  const primaryDark = ensureContrast(primary, dark.elevated, 4.5);
  const accentText = ensureContrast(accent, white, 4.5);
  const accentDark = ensureContrast(accent, dark.elevated, 4.5);
  const heroMid = ensureContrast(primary, white, 4.5);
  const heroStart = luminance(neutral) < luminance(heroMid) ? neutral : mix(heroMid, '#000000', 0.45);
  const heroEnd = ensureContrast(mix(primary, white, 0.14), white, 3.2);

  const light: Record<string, string> = {
    '--brand-primary': primary,
    '--brand-primary-rgb': rgbList(primary),
    '--brand-text': primaryText,
    '--brand-deep': deep,
    '--brand-accent': accent,
    '--brand-accent-rgb': rgbList(accent),
    '--brand-accent-text': accentText,
    '--brand-neutral': neutral,
    '--brand-on-primary': textOn(primary),
    '--brand-accent-light': mix(accent, white, 0.5),
    '--brand-accent-pale': mix(accent, white, 0.72),
    '--cloudera-orange': accent,
    '--cc-surface': mix(primary, white, 0.965),
    '--cc-surface-elevated': white,
    '--cc-border-subtle': `rgba(${rgbList(primary)}, 0.12)`,
    '--cc-shell-accent': `linear-gradient(90deg, ${primary} 0%, ${deep} 55%, transparent 100%)`,
    '--cc-nav-active-bg': `rgba(${rgbList(primary)}, 0.1)`,
    '--cc-board-column': mix(primary, white, 0.91),
    '--cc-board-over': mix(primary, white, 0.84),
    '--rv-brand': primaryText,
    '--rv-tint': mix(primary, white, 0.9),
    '--rv-hero': `linear-gradient(135deg, ${heroStart} 0%, ${heroMid} 60%, ${heroEnd} 100%)`,
    '--monjez-brand': primary,
    '--monjez-ai': accent,
    '--monjez-ai-soft': `rgba(${rgbList(accent)}, 0.1)`,
    '--monjez-ai-glow': `rgba(${rgbList(accent)}, 0.35)`,
    '--monjez-eye': mix(primary, white, 0.45),
    '--monjez-eye-busy': mix(accent, white, 0.5),
    '--monjez-visor': dark.surface,
  };
  const darkVars: Record<string, string> = {
    ...light,
    '--brand-text': primaryDark,
    '--brand-accent-text': accentDark,
    '--cc-surface': dark.surface,
    '--cc-surface-elevated': dark.elevated,
    '--cc-border-subtle': `rgba(${rgbList(primaryDark)}, 0.16)`,
    '--cc-nav-active-bg': `rgba(${rgbList(primary)}, 0.24)`,
    '--cc-board-column': mix(primary, dark.surface, 0.88),
    '--cc-board-over': mix(primary, dark.surface, 0.78),
    '--rv-brand': primaryDark,
    '--rv-tint': mix(primary, dark.elevated, 0.86),
    '--rv-hero': `linear-gradient(135deg, ${mix(primary, dark.surface, 0.84)} 0%, ${mix(primary, dark.surface, 0.72)} 60%, ${mix(primary, dark.surface, 0.62)} 100%)`,
    '--monjez-brand': primaryDark,
    '--monjez-ai': accentDark,
    '--monjez-ai-soft': `rgba(${rgbList(accentDark)}, 0.14)`,
  };

  const checks: ContrastCheck[] = [
    {label: 'Button text on the brand colour', fg: textOn(primary), bg: primary, ratio: contrast(textOn(primary), primary), min: 4.5},
    {label: 'Brand colour as text, light mode', fg: primary, bg: white, ratio: contrast(primary, white), min: 4.5, adjusted: primaryText !== primary ? primaryText : undefined},
    {label: 'Brand colour as text, dark mode', fg: primary, bg: dark.elevated, ratio: contrast(primary, dark.elevated), min: 4.5, adjusted: primaryDark !== primary ? primaryDark : undefined},
    {label: 'Accent (AI) as text, light mode', fg: accent, bg: white, ratio: contrast(accent, white), min: 4.5, adjusted: accentText !== accent ? accentText : undefined},
    {label: 'Accent (AI) as text, dark mode', fg: accent, bg: dark.elevated, ratio: contrast(accent, dark.elevated), min: 4.5, adjusted: accentDark !== accent ? accentDark : undefined},
    {label: 'White headline on the banner', fg: white, bg: heroMid, ratio: contrast(white, heroMid), min: 4.5, adjusted: heroMid !== primary ? heroMid : undefined},
  ];

  return {light, dark: darkVars, js: {primary, deep, accent, primaryDark, accentText}, checks};
}

export function brandCss(colors: BrandColors): string {
  const t = brandTokens(colors);
  const block = (vars: Record<string, string>) => Object.entries(vars).map(([k, v]) => `  ${k}: ${v};`).join('\n');
  // Doubled :root outranks the static fallbacks in the stylesheets.
  return `:root:root {\n${block(t.light)}\n}\n:root:root[data-mantine-color-scheme='dark'] {\n${block(t.dark)}\n}\n`;
}

/** Mutable values read by charts and the lakehouse frame at render time. */
export const brandRuntime = {primary: CLOUDERA_THEME.colors.primary, deep: colorScale(CLOUDERA_THEME.colors.primary)[8], accent: CLOUDERA_THEME.colors.accent, accentText: '#C24100'};

export function faviconSvg(primary: string): string {
  const c = primary.replace('#', '%23');
  return `data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 32 32'%3E%3Cpolygon points='16,2 28,9 28,23 16,30 4,23 4,9' fill='none' stroke='${c}' stroke-width='2'/%3E%3Cpath d='M10 16h12M16 10v12' stroke='${c}' stroke-width='1.5' stroke-linecap='round'/%3E%3Ccircle cx='16' cy='16' r='3' fill='${c}'/%3E%3C/svg%3E`;
}

/** Apply a theme to the page: CSS variables, favicon, tab title and the JS palette. */
export function applyBrandToDocument(theme: BrandTheme): void {
  if (typeof document === 'undefined') return;
  let style = document.getElementById('brand-vars') as HTMLStyleElement | null;
  if (!style) {
    style = document.createElement('style');
    style.id = 'brand-vars';
    document.head.appendChild(style);
  }
  style.textContent = brandCss(theme.colors);
  const t = brandTokens(theme.colors);
  Object.assign(brandRuntime, {primary: t.js.primary, deep: t.js.deep, accent: t.js.accent, accentText: t.js.accentText});
  let icon = document.querySelector<HTMLLinkElement>('link[rel="icon"]');
  if (!icon) {
    icon = document.createElement('link');
    icon.rel = 'icon';
    document.head.appendChild(icon);
  }
  icon.type = 'image/svg+xml';
  icon.href = faviconSvg(theme.colors.primary);
  document.title = theme.name ? `${theme.app_title} · ${theme.name}` : theme.app_title;
}

export function initials(name: string): string {
  return (
    name
      .split(/\s+/)
      .filter(Boolean)
      .slice(0, 2)
      .map((w) => w[0]!.toUpperCase())
      .join('') || '•'
  );
}

// ------------------------------------------------------------------ colour detection

export interface DetectedColor {
  hex: string;
  weight: number;
  sources: string[];
}

export interface PaletteSuggestion {
  label: string;
  colors: BrandColors;
}

/** Most common colours in an image (logo upload). Works offline, in the browser. */
export async function colorsFromImage(src: string, maxSide = 160): Promise<DetectedColor[]> {
  const img = new Image();
  img.decoding = 'async';
  await new Promise<void>((resolve, reject) => {
    img.onload = () => resolve();
    img.onerror = () => reject(new Error('This image could not be read.'));
    img.src = src;
  });
  const w0 = img.naturalWidth || 300;
  const h0 = img.naturalHeight || 100;
  const k = Math.min(1, maxSide / Math.max(w0, h0));
  const w = Math.max(1, Math.round(w0 * k));
  const h = Math.max(1, Math.round(h0 * k));
  const canvas = document.createElement('canvas');
  canvas.width = w;
  canvas.height = h;
  const ctx = canvas.getContext('2d', {willReadFrequently: true});
  if (!ctx) return [];
  ctx.drawImage(img, 0, 0, w, h);
  const data = ctx.getImageData(0, 0, w, h).data;
  return quantize(data);
}

export function quantize(data: Uint8ClampedArray | number[]): DetectedColor[] {
  const buckets = new Map<number, {r: number; g: number; b: number; n: number}>();
  let counted = 0;
  for (let i = 0; i < data.length; i += 4) {
    const a = data[i + 3]!;
    if (a < 200) continue;
    const r = data[i]!;
    const g = data[i + 1]!;
    const b = data[i + 2]!;
    if (r > 240 && g > 240 && b > 240) continue; // background white
    const key = ((r >> 4) << 8) | ((g >> 4) << 4) | (b >> 4);
    const cur = buckets.get(key) ?? {r: 0, g: 0, b: 0, n: 0};
    cur.r += r;
    cur.g += g;
    cur.b += b;
    cur.n += 1;
    buckets.set(key, cur);
    counted++;
  }
  const raw = [...buckets.values()].map((v) => ({rgb: [v.r / v.n, v.g / v.n, v.b / v.n] as RGB, n: v.n})).sort((a, b) => b.n - a.n);
  const merged: {rgb: RGB; n: number}[] = [];
  for (const c of raw) {
    const near = merged.find((m) => Math.hypot(m.rgb[0] - c.rgb[0], m.rgb[1] - c.rgb[1], m.rgb[2] - c.rgb[2]) < 40);
    if (near) near.n += c.n;
    else merged.push({...c});
  }
  return merged
    .filter((m) => m.n / Math.max(counted, 1) >= 0.01)
    .slice(0, 12)
    .map((m) => ({hex: rgbToHex(m.rgb), weight: Math.round((m.n / Math.max(counted, 1)) * 1000) / 10, sources: ['logo']}));
}

const isChromatic = (hex: string) => {
  const [, s, l] = hsl(hex);
  return s >= 0.25 && l >= 0.18 && l <= 0.82;
};
const isDark = (hex: string) => hsl(hex)[2] < 0.24;

/** Combine logo and website colours into one ranked list (logo counts a little more). */
export function mergeDetected(logo: DetectedColor[], site: DetectedColor[]): DetectedColor[] {
  const total = site.reduce((s, c) => s + c.weight, 0) || 1;
  const all = [...logo.map((c) => ({...c, weight: c.weight * 1.2})), ...site.map((c) => ({...c, weight: (c.weight / total) * 100}))];
  const out: DetectedColor[] = [];
  for (const c of all.sort((a, b) => b.weight - a.weight)) {
    const near = out.find((o) => Math.hypot(...(hexToRgb(o.hex).map((v, i) => v - hexToRgb(c.hex)[i]!) as RGB)) < 30);
    if (near) {
      near.weight += c.weight;
      near.sources = [...new Set([...near.sources, ...c.sources])];
    } else out.push({...c, sources: [...c.sources]});
  }
  return out.sort((a, b) => b.weight - a.weight);
}

/** Up to three primary / accent / neutral palettes from the detected colours. */
export function suggestPalettes(detected: DetectedColor[]): PaletteSuggestion[] {
  const chroma = detected.filter((c) => isChromatic(c.hex));
  const darks = detected.filter((c) => isDark(c.hex) && c.hex !== '#000000');
  if (!chroma.length) {
    if (!darks.length) return [];
    const base = darks[0]!.hex;
    return [{label: 'From your colours', colors: {primary: ensureContrast(mix(base, '#3366CC', 0.5), '#FFFFFF', 4.5), accent: '#E8590C', neutral: base}}];
  }
  const neutralFor = (p: string) => {
    const d = darks.find((c) => c.hex !== p);
    if (d) return d.hex;
    const [h, s] = hsl(p);
    return rgbToHex(hslToRgb(h, Math.min(s, 0.6), 0.14));
  };
  const accentFor = (p: string, skip: string[] = []) => {
    const a = chroma.find((c) => c.hex !== p && !skip.includes(c.hex) && hueDistance(c.hex, p) >= 35);
    if (a) return a.hex;
    const [h, s, l] = hsl(p);
    return rgbToHex(hslToRgb(h + 150, Math.max(s, 0.65), Math.min(Math.max(l, 0.45), 0.55)));
  };
  const out: PaletteSuggestion[] = [];
  const push = (label: string, colors: BrandColors) => {
    if (!out.some((o) => o.colors.primary === colors.primary && o.colors.accent === colors.accent)) out.push({label, colors});
  };
  const p1 = chroma[0]!.hex;
  const a1 = accentFor(p1);
  push('Best match', {primary: p1, accent: a1, neutral: neutralFor(p1)});
  if (chroma.some((c) => c.hex === a1)) push('Swapped', {primary: a1, accent: p1, neutral: neutralFor(a1)});
  const p3 = chroma.find((c) => c.hex !== p1 && c.hex !== a1)?.hex;
  if (p3) push('Alternative', {primary: p3, accent: accentFor(p3, [p3]) === p3 ? a1 : accentFor(p3, [p3]), neutral: neutralFor(p3)});
  return out.slice(0, 3);
}

/** A file as a data URL, after checking it is an image of a sensible size. */
export function readImageFile(file: File, maxBytes = 600_000): Promise<string> {
  if (!/^image\/(png|jpeg|webp|gif|svg\+xml)$/.test(file.type)) return Promise.reject(new Error('Use a PNG, JPG, WebP, GIF or SVG image.'));
  if (file.size > maxBytes) return Promise.reject(new Error('That image is over 600 KB. Use a smaller logo file.'));
  return new Promise((resolve, reject) => {
    const r = new FileReader();
    r.onload = () => resolve(String(r.result));
    r.onerror = () => reject(new Error('The file could not be read.'));
    r.readAsDataURL(file);
  });
}
