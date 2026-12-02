import {ActionIcon, AppShell, Badge, Burger, Group, Image, NavLink, Text, Tooltip} from '@mantine/core';
import {useDisclosure} from '@mantine/hooks';
import {Spotlight, spotlight, type SpotlightActionData} from '@mantine/spotlight';
import {IconBulb, IconFileAnalytics, IconLayoutKanban, IconSearch, IconSettings, IconSunHigh, IconUsers} from '@tabler/icons-react';
import {Route, Routes, useLocation, useNavigate} from 'react-router-dom';
import {ColorSchemeToggle} from './components/ColorSchemeToggle';
import {CopilotAvatar} from './components/CopilotAvatar';
import {CopilotDrawer} from './components/CopilotDrawer';
import {ErrorBox} from './components/ui';
import {useCopilot} from './lib/copilot';
import {useAppState, usePortfolio} from './lib/hooks';
import {InsightsPage} from './pages/InsightsPage';
import {PortfolioPage} from './pages/PortfolioPage';
import {ReportsPage} from './pages/ReportsPage';
import {SettingsPage} from './pages/SettingsPage';
import {TeamPage} from './pages/TeamPage';
import {TodayPage} from './pages/TodayPage';
import {UseCasePage} from './pages/UseCasePage';

const nav = [
  {to: '/', label: 'Today', icon: IconSunHigh},
  {to: '/portfolio', label: 'Portfolio', icon: IconLayoutKanban},
  {to: '/team', label: 'Team & capacity', icon: IconUsers},
  {to: '/insights', label: 'Insights', icon: IconBulb},
  {to: '/reports', label: 'Reports', icon: IconFileAnalytics},
  {to: '/settings', label: 'Settings', icon: IconSettings},
];

export function App() {
  const [opened, {toggle, close}] = useDisclosure();
  const navigate = useNavigate();
  const location = useLocation();
  const copilot = useCopilot();
  const state = useAppState();
  const portfolio = usePortfolio();

  const actions: SpotlightActionData[] = [
    ...nav.map((n) => ({id: `nav-${n.to}`, label: `Go to ${n.label}`, onClick: () => navigate(n.to)})),
    {id: 'monjez', label: 'Ask منجز Monjez', description: 'Questions, changes and meeting notes', onClick: () => copilot.open('ask')},
    {id: 'notes', label: 'Update from meeting notes', onClick: () => copilot.open('notes')},
    ...(portfolio.data?.rows ?? []).map((r) => ({id: `uc-${r.id}`, label: r.name, description: `${r.stage} · ${r.health}`, onClick: () => navigate(`/use-cases/${r.id}`)})),
  ];

  const info = state.data;
  return (
    <>
      <Spotlight actions={actions} searchProps={{placeholder: 'Search use cases and actions…', leftSection: <IconSearch size={16} />}} shortcut={['mod + K']} highlightQuery nothingFound="Nothing found" />
      <AppShell header={{height: 64}} navbar={{width: 230, breakpoint: 'sm', collapsed: {mobile: !opened}}} padding="md">
        <AppShell.Header className="app-shell-header">
          <Group h="100%" px="md" justify="space-between" wrap="nowrap">
            <Group gap="sm" wrap="nowrap">
              <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
              <Image src="/aramco-logo.webp" h={28} w="auto" alt="Aramco" />
              <div>
                <Text fw={650} lh={1.1}>
                  Use Case Command Center
                </Text>
                <Text size="xs" c="dimmed" lh={1.1}>
                  Aramco COE · Corporate Lakehouse
                </Text>
              </div>
            </Group>
            <Group gap="xs" wrap="nowrap">
              <div className="powered-by-cloudera" title="Powered by Cloudera">
                <Text span visibleFrom="md">
                  Powered by
                </Text>
                <Image src="/cloudera-mark.svg" h={16} w="auto" alt="Cloudera" />
              </div>
              <ColorSchemeToggle />
              <Tooltip label="Search (Ctrl/Cmd + K)">
                <ActionIcon variant="default" aria-label="Search" onClick={() => spotlight.open()}>
                  <IconSearch size={16} />
                </ActionIcon>
              </Tooltip>
              {info && (
                <Tooltip label={info.ai.configured ? `Model: ${info.ai.model}` : 'Set CAII_BASE_URL and CAII_MODEL to enable AI'}>
                  <Badge data-ai-badge={info.ai.configured || undefined} color={info.ai.configured ? 'orange' : 'gray'} variant="light">
                    {info.ai.configured ? 'AI connected' : 'AI off'}
                  </Badge>
                </Tooltip>
              )}
              {info && (
                <Tooltip label={`Signed in as ${info.user}`}>
                  <Badge variant="outline" color="dark">
                    {info.role}
                  </Badge>
                </Tooltip>
              )}
            </Group>
          </Group>
        </AppShell.Header>
        <AppShell.Navbar p="sm">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              label={item.label}
              leftSection={
                <span data-nav-icon>
                  <item.icon size={18} />
                </span>
              }
              active={item.to === '/' ? location.pathname === '/' : location.pathname.startsWith(item.to)}
              onClick={() => {
                navigate(item.to);
                close();
              }}
            />
          ))}
          <NavLink
            className="nav-monjez"
            label="منجز"
            description="Monjez · portfolio copilot"
            leftSection={<CopilotAvatar phase={copilot.phase} size={22} />}
            mt="auto"
            onClick={() => copilot.open('ask')}
          />
        </AppShell.Navbar>
        <AppShell.Main>
          {state.error && <ErrorBox error={state.error} title="Cannot open the workspace" />}
          <Routes>
            <Route path="/" element={<TodayPage />} />
            <Route path="/portfolio" element={<PortfolioPage />} />
            <Route path="/use-cases/:id" element={<UseCasePage />} />
            <Route path="/team" element={<TeamPage />} />
            <Route path="/insights" element={<InsightsPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
            <Route path="*" element={<ErrorBox error={new Error('Page not found')} title="Not found" />} />
          </Routes>
        </AppShell.Main>
      </AppShell>
      <CopilotDrawer />
    </>
  );
}