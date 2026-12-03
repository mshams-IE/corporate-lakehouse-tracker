import '@mantine/core/styles.css';
import '@mantine/notifications/styles.css';
import '@mantine/spotlight/styles.css';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-quartz.css';
import '@xyflow/react/dist/style.css';
import './app.css';
import {Notifications} from '@mantine/notifications';
import {QueryClient, QueryClientProvider} from '@tanstack/react-query';
import {StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {BrowserRouter} from 'react-router-dom';
import {App} from './App';
import {BrandProvider} from './lib/brand';
import {CopilotProvider} from './lib/copilot';

const queryClient = new QueryClient({defaultOptions: {queries: {refetchOnWindowFocus: false, retry: 1, staleTime: 10_000}}});

createRoot(document.getElementById('root')!).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <BrandProvider>
        <Notifications position="bottom-right" />
        <BrowserRouter>
          <CopilotProvider>
            <App />
          </CopilotProvider>
        </BrowserRouter>
      </BrandProvider>
    </QueryClientProvider>
  </StrictMode>,
);
