import {createTheme} from '@mantine/core';
import {themeComponents} from './components';
import {lakehouse} from './tokens';

export {COLOR_SCHEME_KEY, clouderaOrange, lakehouse, semanticTokens} from './tokens';

export const appTheme = createTheme({
  primaryColor: 'lakehouse',
  primaryShade: 6,
  colors: {lakehouse},
  fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif',
  fontFamilyMonospace: '"IBM Plex Mono", ui-monospace, SFMono-Regular, Menlo, Consolas, monospace',
  headings: {fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif', fontWeight: '650'},
  defaultRadius: 'md',
  components: themeComponents,
  other: {
    clouderaOrange: '#FF5500',
  },
});