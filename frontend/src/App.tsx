import {ActionIcon, AppShell, Badge, Burger, Group, ScrollArea, Text, Tooltip, UnstyledButton} from '@mantine/core';
import {useQuery} from '@tanstack/react-query';
import {useDisclosure} from '@mantine/hooks';
import {Spotlight, spotlight, type SpotlightActionData} from '@mantine/spotlight';
import {IconActivityHeartbeat, IconBulb, IconFileAnalytics, IconLayoutKanban, IconPresentation, IconSearch, IconSettings, IconStack2, IconSunHigh, IconUsers} from '@tabler/icons-react';
import {Link, Route, Routes, useLocation, useNavigate} from 'react-router-dom';
import {get} from './api';
import {PersonAvatar} from './components/Revamp';
import {BrandLogo, PoweredBy} from './components/BrandMark';
import {BrandPreviewBar} from './components/BrandSetup';
import {useBrand} from './lib/brand';
import type {TodayData} from './types';
import {ColorSchemeToggle} from './components/ColorSchemeToggle';
import {CopilotDrawer} from './components/CopilotDrawer';
import {ErrorBox, Loading} from './components/ui';
import {useCopilot} from './lib/copilot';
import {useAppState, usePortfolio} from './lib/hooks';
import {InsightsPage} from './pages/InsightsPage';
import {PortfolioPage} from './pages/PortfolioPage';
import {ReportsPage} from './pages/ReportsPage';
import {SettingsPage} from './pages/SettingsPage';
import {PlatformPage} from './pages/PlatformPage';
import {SteercoPage} from './pages/SteercoPage';
import {TeamPage} from './pages/TeamPage';
import {TodayPage} from './pages/TodayPage';
import {UseCasePage} from './pages/UseCasePage';
import {LiveBell} from './live/LiveBell';
import {LiveClusterPage, LivePipelinePage} from './live/LiveCluster';
import {useLiveStatus} from './live/live';

const sections = [
  {
    label: 'Overview',
    items: [
      {to: '/', label: 'Today', icon: IconSunHigh},
      {to: '/portfolio', label: 'Portfolio', icon: IconLayoutKanban},
      {to: '/platform', label: 'Platform', icon: IconStack2},
      {to: '/insights', label: 'Insights', icon: IconBulb},
    ],
  },
  {
    label: 'Delivery',
    items: [
      {to: '/team', label: 'Team & capacity', icon: IconUsers},
      {to: '/reports', label: 'Reports', icon: IconFileAnalytics},
      {to: '/steerco', label: 'SteerCo mode', icon: IconPresentation},
    ],
  },
];
const nav = [...sections.flatMap((s) => s.items), {to: '/settings', label: 'Settings', icon: IconSettings}];
// Live monitoring add-on: one extra item at the end of Overview, only while it is switched on.
const liveItem = {to: '/live', label: 'Live cluster', icon: IconActivityHeartbeat};
const liveSections = sections.map((s, i) => (i === 0 ? {...s, items: [...s.items, liveItem]} : s));

export function App() {
  const [opened, {toggle, close}] = useDisclosure();
  const navigate = useNavigate();
  const location = useLocation();
  const copilot = useCopilot();
  const state = useAppState();
  const portfolio = usePortfolio();
  const {theme: brand, previewing} = useBrand();
  const liveStatus = useLiveStatus();
  const live = !!liveStatus.data?.enabled;
  const liveWaiting = liveStatus.isLoading;
  const shownSections = live ? liveSections : sections;

  const actions: SpotlightActionData[] = [
    ...nav.map((n) => ({id: `nav-${n.to}`, label: `Go to ${n.label}`, onClick: () => navigate(n.to)})),
    ...(live ? [{id: 'nav-/live', label: 'Go to Live cluster', onClick: () => navigate('/live')}] : []),
    {id: 'monjez', label: 'Ask منجز Monjez', description: 'Questions, changes and meeting notes', onClick: () => copilot.open('ask')},
    {id: 'notes', label: 'Update from meeting notes', onClick: () => copilot.open('notes')},
    ...(portfolio.data?.rows ?? []).map((r) => ({id: `uc-${r.id}`, label: r.name, description: `${r.stage} · ${r.health}`, onClick: () => navigate(`/use-cases/${r.id}`)})),
  ];

  const info = state.data;
  const today = useQuery({queryKey: ['today'], queryFn: () => get<TodayData>('/api/today'), enabled: !!info?.has_data});
  const urgent = today.data?.alerts.filter((a) => a.severity === 'high').length ?? 0;
  const activeCount = (portfolio.data?.rows ?? []).filter((r) => r.state === 'Active').length;
  const badges: Record<string, {text: string; tone: 'alert' | 'count' | 'new'} | undefined> = {
    '/': urgent ? {text: String(urgent), tone: 'alert'} : undefined,
    '/portfolio': activeCount ? {text: String(activeCount), tone: 'count'} : undefined,
    '/platform': {text: 'New', tone: 'new'},
    '/steerco': {text: 'New', tone: 'new'},
  };
  return (
    <>
      <Spotlight actions={actions} searchProps={{placeholder: 'Search use cases and actions…', leftSection: <IconSearch size={16} />}} shortcut={['mod + K']} highlightQuery nothingFound="Nothing found" />
      <AppShell header={{height: 64}} navbar={{width: 248, breakpoint: 'sm', collapsed: {mobile: !opened}}} padding="md">
        <AppShell.Header className="app-shell-header">
          <Group h="100%" px="md" justify="space-between" wrap="nowrap">
            <Group gap="sm" wrap="nowrap">
              <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
              <BrandLogo theme={brand} />
              <div className="app-title">
                <Text fw={650} lh={1.1}>
                  {brand.app_title}
                </Text>
                {brand.subtitle && (
                  <Text size="xs" c="dimmed" lh={1.1} visibleFrom="sm">
                    {brand.subtitle}
                  </Text>
                )}
              </div>
            </Group>
            <Group gap="xs" wrap="nowrap">
              {previewing && (
                <Badge color="accent" variant="filled" visibleFrom="sm">
                  Previewing brand
                </Badge>
              )}
              <PoweredBy theme={brand} />
              <LiveBell />
              <ColorSchemeToggle />
              <Tooltip label="Search (Ctrl/Cmd + K)">
                <ActionIcon variant="default" aria-label="Search" onClick={() => spotlight.open()}>
                  <IconSearch size={16} />
                </ActionIcon>
              </Tooltip>
              {info && (
                <Tooltip label={info.ai.configured ? `Model: ${info.ai.model}` : 'Set CAII_BASE_URL and CAII_MODEL to enable AI'}>
                  <Badge data-ai-badge={info.ai.configured || undefined} color={info.ai.configured ? 'accent' : 'gray'} variant="light" visibleFrom="sm">
                    {info.ai.configured ? 'AI connected' : 'AI off'}
                  </Badge>
                </Tooltip>
              )}
              {info && (
                <Tooltip label={`Signed in as ${info.user}`}>
                  <Badge variant="outline" color="dark" visibleFrom="sm">
                    {info.role}
                  </Badge>
                </Tooltip>
              )}
            </Group>
          </Group>
        </AppShell.Header>
        <AppShell.Navbar className="rv-nav" aria-label="Main">
          <ScrollArea className="rv-nav-scroll" type="never">
            {shownSections.map((section) => (
              <div key={section.label} className="rv-nav-section">
                <Text className="rv-nav-label">{section.label}</Text>
                {section.items.map((item) => {
                  const active = item.to === '/' ? location.pathname === '/' : location.pathname.startsWith(item.to);
                  return (
                    <UnstyledButton
                      key={item.to}
                      component={Link}
                      to={item.to}
                      className="rv-nav-item"
                      data-active={active || undefined}
                      aria-current={active ? 'page' : undefined}
                      onClick={close}
                    >
                      <span className="rv-nav-icon">
                        <item.icon size={18} stroke={1.8} />
                      </span>
                      <span className="rv-nav-text">{item.label}</span>
                      {badges[item.to] && <span className={`rv-nav-badge rv-nav-badge--${badges[item.to]!.tone}`}>{badges[item.to]!.text}</span>}
                    </UnstyledButton>
                  );
                })}
              </div>
            ))}
          </ScrollArea>
          <div className="rv-nav-footer">
            {info && (
              <div className="rv-nav-user">
                <PersonAvatar name={info.user} size={34} />
                <div style={{minWidth: 0, flex: 1}}>
                  <Text size="sm" fw={600} truncate>
                    {info.user}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {info.role}
                  </Text>
                </div>
                <Tooltip label="Settings">
                  <ActionIcon component={Link} to="/settings" variant="subtle" color="gray" aria-label="Settings" onClick={close} data-active={location.pathname.startsWith('/settings') || undefined} className="rv-nav-settings">
                    <IconSettings size={18} />
                  </ActionIcon>
                </Tooltip>
              </div>
            )}
          </div>
        </AppShell.Navbar>
        <AppShell.Main>
          {state.error && <ErrorBox error={state.error} title="Cannot open the workspace" />}
          <Routes>
            <Route path="/" element={<TodayPage />} />
            <Route path="/portfolio" element={<PortfolioPage />} />
            <Route path="/use-cases/:id" element={<UseCasePage />} />
            <Route path="/team" element={<TeamPage />} />
            <Route path="/platform" element={<PlatformPage />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/steerco" element={<SteercoPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            {(live || liveWaiting) && <Route path="/live" element={live ? <LiveClusterPage /> : <Loading />} />}
            {(live || liveWaiting) && <Route path="/live/pipeline" element={live ? <LivePipelinePage /> : <Loading />} />}
            <Route path="*" element={<ErrorBox error={new Error('Page not found')} title="Not found" />} />
          </Routes>
        </AppShell.Main>
      </AppShell>
      <CopilotDrawer />
      <BrandPreviewBar />
    </>
  );
}