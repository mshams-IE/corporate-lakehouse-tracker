import type {MantineTheme, NavLinkProps} from '@mantine/core';
import type {MantineThemeComponents} from '@mantine/core';

export const themeComponents: MantineThemeComponents = {
  NavLink: {
    styles: (_theme: MantineTheme, props: NavLinkProps) => ({
      root: {
        borderRadius: _theme.radius.sm,
        position: 'relative',
        '&[data-active]': {
          backgroundColor: 'var(--cc-nav-active-bg)',
          fontWeight: 600,
        },
        '&[data-active]::before': {
          content: '""',
          position: 'absolute',
          left: 0,
          top: '20%',
          bottom: '20%',
          width: 3,
          borderRadius: 2,
          background: 'var(--brand-primary)',
          transition: 'transform 150ms ease',
        },
        '&:hover [data-nav-icon]': {
          transform: props.active ? undefined : 'scale(1.06)',
        },
      },
    }),
  },
  Badge: {
    styles: {
      root: {
        '&[data-ai-badge]': {
          backgroundColor: 'rgba(var(--brand-accent-rgb), 0.12)',
          color: 'var(--brand-accent-text)',
        },
      },
    },
  },
  Drawer: {
    styles: {
      content: {
        '&[data-copilot-drawer]': {
          borderLeft: '2px solid var(--brand-accent)',
        },
      },
    },
  },
};