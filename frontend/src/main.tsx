import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import '@mantine/spotlight/styles.css';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-quartz.css';
import '@xyflow/react/dist/style.css';
import './app.css';
import {MantineProvider, createTheme, type MantineColorsTuple} from '@mantine/core';
import {Notifications} from '@mantine/notifications';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter} from 'react-router-dom';
import {App} from './App';
import {CopilotProvider} from './lib/copilot';

const lakehouse: MantineColorsTuple = ['#e6f6f1', '#c5e9de', '#9fdac9', '#74c9b0', '#4bb897', '#2ba37f', '#087563', '#07574e', '#06453f', '#043530'];

const theme = createTheme({
  primaryColor: 'lakehouse',
  primaryShade: 6,
  colors: {lakehouse},
  fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif',
  headings: {fontFamily: 'Inter, "Segoe UI", system-ui, Arial, sans-serif', fontWeight: '650'},
  defaultRadius: 'md',
});

const queryClient = new QueryClient({defaultOptions: {queries: {refetchOnWindowFocus: false, retry: 1, staleTime: 10_000}}});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={theme} defaultColorScheme="light">
      <Notifications position="bottom-right" />
      <QueryClientProvider client={queryClient}>
        <BrowserRouter>
          <CopilotProvider>
            <App />
          </CopilotProvider>
        </BrowserRouter>
      </QueryClientProvider>
    </MantineProvider>
  </StrictMode>,
);
