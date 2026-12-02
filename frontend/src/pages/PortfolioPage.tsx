import {Button, Group, SegmentedControl, Stack, Title} from '@mantine/core';
import {useMutation, useQuery} from '@tanstack/react-query';
import {AgGridReact} from 'ag-grid-react';
import 'ag-grid-community/styles/ag-grid.css';
import 'ag-grid-community/styles/ag-theme-quartz.css';
import {useMemo, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {api} from '../api';

export function PortfolioPage() {
  const navigate = useNavigate();
  const [view, setView] = useState('grid');
  const {data, refetch} = useQuery({
    queryKey: ['portfolio'],
    queryFn: () => api<{rows: Record<string, unknown>[]} >('/api/portfolio'),
  });
  const analysis = useMutation({
    mutationFn: () => api('/api/advisory/analysis', {method: 'POST'}),
  });
  const colDefs = useMemo(
    () => [
      {field: 'name', flex: 2, editable: false},
      {field: 'stage', flex: 1},
      {field: 'state', flex: 1},
      {field: 'priority', flex: 1},
      {field: 'health', flex: 1},
      {field: 'owner_name', headerName: 'Lead', flex: 1},
      {field: 'target_date', headerName: 'Target', flex: 1},
    ],
    [],
  );

  return (
    <Stack>
      <Group justify="space-between">
        <Title order={2}>Portfolio</Title>
        <Group>
          <SegmentedControl value={view} onChange={setView} data={[{label: 'Grid', value: 'grid'}, {label: 'Board', value: 'board'}]} />
          <Button component="a" href="/api/export/excel" variant="light">
            Export Excel
          </Button>
          <Button onClick={() => analysis.mutate()} loading={analysis.isPending} variant="light">
            AI analysis
          </Button>
          <Button onClick={() => navigate('/settings')}>Import / Smart intake</Button>
        </Group>
      </Group>
      {view === 'grid' && data && (
        <div className="ag-theme-quartz" style={{height: 520, width: '100%'}}>
          <AgGridReact
            rowData={data.rows}
            columnDefs={colDefs}
            onRowClicked={(e) => e.data?.id && navigate(`/use-cases/${e.data.id}`)}
          />
        </div>
      )}
      {view === 'board' && data && (
        <Group align="flex-start" gap="sm" wrap="wrap">
          {['Intake', 'Qualify', 'Scope', 'Discover', 'Design', 'Build', 'Deploy', 'Live'].map((stage) => (
            <Stack key={stage} style={{minWidth: 200, background: '#eaf1ef', padding: 12, borderRadius: 8}}>
              <Title order={5}>
                {stage}{' '}
                <small>({data.rows.filter((r) => r.stage === stage).length})</small>
              </Title>
              {data.rows
                .filter((r) => r.stage === stage)
                .map((r) => (
                  <Button key={String(r.id)} variant="white" onClick={() => navigate(`/use-cases/${r.id}`)}>
                    {String(r.name)}
                  </Button>
                ))}
            </Stack>
          ))}
        </Group>
      )}
      <Button variant="subtle" onClick={() => refetch()}>
        Refresh
      </Button>
    </Stack>
  );
}