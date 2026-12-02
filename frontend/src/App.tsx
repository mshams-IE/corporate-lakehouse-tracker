import {AppShell, Burger, Group, NavLink, Text, Title} from '@mantine/core';
import {useDisclosure} from '@mantine/hooks';
import {Spotlight} from '@mantine/spotlight';
import {Route, Routes, useLocation, useNavigate} from 'react-router-dom';
import {PortfolioPage} from './pages/PortfolioPage';
import {ReportsPage} from './pages/ReportsPage';
import {SettingsPage} from './pages/SettingsPage';
import {TeamPage} from './pages/TeamPage';
import {TodayPage} from './pages/TodayPage';
import {UseCasePage} from './pages/UseCasePage';
import {CopilotDrawer} from './components/CopilotDrawer';
import {useState} from 'react';

const nav = [
  {to: '/', label: 'Today'},
  {to: '/portfolio', label: 'Portfolio'},
  {to: '/team', label: 'Team & capacity'},
  {to: '/reports', label: 'Reports'},
  {to: '/settings', label: 'Settings'},
];

export function App() {
  const [opened, {toggle}] = useDisclosure();
  const navigate = useNavigate();
  const location = useLocation();
  const [copilotOpen, setCopilotOpen] = useState(false);

  return (
    <>
      <Spotlight
        actions={[
          {id: 'portfolio', label: 'Open portfolio', onClick: () => navigate('/portfolio')},
          {id: 'reports', label: 'Open reports', onClick: () => navigate('/reports')},
          {id: 'copilot', label: 'Ask Copilot', onClick: () => setCopilotOpen(true)},
        ]}
        searchProps={{placeholder: 'Search workspace…'}}
        shortcut={['mod', 'K']}
        highlightQuery
        nothingFound="No actions"
      />
      <AppShell
        header={{height: 60}}
        navbar={{width: 240, breakpoint: 'sm', collapsed: {mobile: !opened}}}
        padding="md"
      >
        <AppShell.Header>
          <Group h="100%" px="md" justify="space-between">
            <Group>
              <Burger opened={opened} onClick={toggle} hiddenFrom="sm" size="sm" />
              <Title order={4}>Corporate Lakehouse</Title>
              <Text c="dimmed" size="sm">
                Aramco COE
              </Text>
            </Group>
            <Text size="sm" c="teal">
              Powered by Cloudera
            </Text>
          </Group>
        </AppShell.Header>
        <AppShell.Navbar p="md">
          {nav.map((item) => (
            <NavLink
              key={item.to}
              label={item.label}
              active={location.pathname === item.to || (item.to !== '/' && location.pathname.startsWith(item.to))}
              onClick={() => navigate(item.to)}
            />
          ))}
          <NavLink label="Copilot" onClick={() => setCopilotOpen(true)} mt="auto" />
        </AppShell.Navbar>
        <AppShell.Main>
          <Routes>
            <Route path="/" element={<TodayPage />} />
            <Route path="/portfolio" element={<PortfolioPage />} />
            <Route path="/use-cases/:id" element={<UseCasePage />} />
            <Route path="/team" element={<TeamPage />} />
            <Route path="/reports" element={<ReportsPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Routes>
        </AppShell.Main>
      </AppShell>
      <CopilotDrawer opened={copilotOpen} onClose={() => setCopilotOpen(false)} />
    </>
  );
}

// tabler icons optional - use simple text if @tabler/icons-react not installed