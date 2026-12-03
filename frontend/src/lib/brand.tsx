import {localStorageColorSchemeManager, MantineProvider} from '@mantine/core';
import {useQuery} from '@tanstack/react-query';
import {createContext, useContext, useLayoutEffect, useMemo, useState, type ReactNode} from 'react';
import {get} from '../api';
import {COLOR_SCHEME_KEY, buildAppTheme} from '../theme';
import {applyBrandToDocument, CLOUDERA_THEME, type BrandState, type BrandTheme} from '../theme/brand';

const CACHE_KEY = 'brand-theme-cache';
const colorSchemeManager = localStorageColorSchemeManager({key: COLOR_SCHEME_KEY});

interface BrandContextValue {
  /** The theme on screen: a preview while one is being tried, otherwise the saved active theme. */
  theme: BrandTheme;
  /** The saved active theme. */
  saved: BrandTheme;
  state: BrandState | undefined;
  previewing: boolean;
  setPreview: (theme: BrandTheme | null) => void;
}

const BrandContext = createContext<BrandContextValue>({
  theme: CLOUDERA_THEME,
  saved: CLOUDERA_THEME,
  state: undefined,
  previewing: false,
  setPreview: () => undefined,
});

function readCache(): BrandTheme | null {
  try {
    const raw = localStorage.getItem(CACHE_KEY);
    const t = raw ? (JSON.parse(raw) as BrandTheme) : null;
    return t && t.colors && t.app_title ? t : null;
  } catch {
    return null;
  }
}

function writeCache(theme: BrandTheme) {
  try {
    // Keep the cache small: large uploaded logos are not cached, only the colours and names.
    const slim = {...theme, logo: theme.logo && theme.logo.length < 60_000 ? theme.logo : null, logo_dark: null};
    localStorage.setItem(CACHE_KEY, JSON.stringify(slim));
  } catch {
    /* storage can be unavailable */
  }
}

export function BrandProvider({children}: {children: ReactNode}) {
  const query = useQuery({queryKey: ['branding'], queryFn: () => get<BrandState>('/api/branding'), staleTime: 60_000, retry: 1});
  const [preview, setPreview] = useState<BrandTheme | null>(null);
  const [cached] = useState(readCache);
  const state = query.data;
  const saved = useMemo(() => {
    if (!state) return cached ?? CLOUDERA_THEME;
    return state.themes.find((t) => t.id === state.active_id) ?? state.themes.find((t) => t.id === state.default_id) ?? CLOUDERA_THEME;
  }, [state, cached]);
  const theme = preview ?? saved;

  useLayoutEffect(() => {
    applyBrandToDocument(theme);
  }, [theme]);
  useLayoutEffect(() => {
    if (state) writeCache(saved);
  }, [state, saved]);

  const {primary, accent, neutral} = theme.colors;
  const mantineTheme = useMemo(() => buildAppTheme({primary, accent, neutral}), [primary, accent, neutral]);
  const value = useMemo(() => ({theme, saved, state, previewing: !!preview, setPreview}), [theme, saved, state, preview]);

  return (
    <BrandContext.Provider value={value}>
      <MantineProvider theme={mantineTheme} defaultColorScheme="light" colorSchemeManager={colorSchemeManager}>
        {children}
      </MantineProvider>
    </BrandContext.Provider>
  );
}

export const useBrand = () => useContext(BrandContext);
