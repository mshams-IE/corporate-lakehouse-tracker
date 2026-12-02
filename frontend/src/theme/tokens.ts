import type {MantineColorsTuple} from '@mantine/core';

export const lakehouse: MantineColorsTuple = [
  '#e6f6f1',
  '#c5e9de',
  '#9fdac9',
  '#74c9b0',
  '#4bb897',
  '#2ba37f',
  '#087563',
  '#07574e',
  '#06453f',
  '#043530',
];

/** Cloudera brand orange — AI-only surfaces */
export const clouderaOrange = '#FF5500';
export const clouderaOrangeDim = '#E64D00';

export const semanticTokens = {
  surfaceLight: '#f4f8f6',
  surfaceElevatedLight: '#ffffff',
  borderSubtleLight: 'rgba(8, 117, 99, 0.12)',
  glowAi: 'rgba(255, 85, 0, 0.35)',
  glowRisk: 'rgba(220, 53, 69, 0.25)',
  surfaceDark: '#0b1419',
  surfaceElevatedDark: '#121c22',
  borderSubtleDark: 'rgba(116, 201, 176, 0.15)',
} as const;

export const COLOR_SCHEME_KEY = 'lakehouse-color-scheme';