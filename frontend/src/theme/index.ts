import {createTheme, type MantineThemeOverride} from '@mantine/core';
import {colorScale, type BrandColors, CLOUDERA_THEME} from './brand';
import {themeComponents} from './components';

export {COLOR_SCHEME_KEY, semanticTokens} from './tokens';

/** The Mantine theme for one brand. `brand` drives buttons, links and focus; `accent` marks AI surfaces. */
export function buildAppTheme(colors: BrandColors): MantineThemeOverride {
  const brand = colorScale(colors.primary);
  const accent = colorScale(colors.accent);
  return createTheme({
    primaryColor: 'brand',
    primaryShade: 6,
    autoContrast: true,
    // `lakehouse` is kept as an alias so older references follow the active brand.
    colors: {brand, lakehouse: brand, accent},
    fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif',
    fontFamilyMonospace: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
    headings: {fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif', fontWeight: '650'},
    defaultRadius: 'md',
    components: themeComponents,
    other: {accent: colors.accent},
  });
}

export const appTheme = buildAppTheme(CLOUDERA_THEME.colors);
