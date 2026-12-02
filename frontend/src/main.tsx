import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import '@mantine/spotlight/styles.css';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-quartz.css';
import '@xyflow/react/dist/style.css';
import './app.css';
import {localStorageColorSchemeManager, MantineProvider} from '@mantine/core';
import {Notifications} from '@mantine/notifications';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter} from 'react-router-dom';
import {App} from './App';
import {CopilotProvider} from './lib/copilot';
import {appTheme, COLOR_SCHEME_KEY} from './theme';

const colorSchemeManager = localStorageColorSchemeManager({key: COLOR_SCHEME_KEY});

const queryClient = new QueryClient({defaultOptions: {queries: {refetchOnWindowFocus: false, retry: 1, staleTime: 10_000}}});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <MantineProvider theme={appTheme} defaultColorScheme="light" colorSchemeManager={colorSchemeManager}>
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