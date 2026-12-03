import {Button, Group, Paper, Text} from '@mantine/core';
import {IconArrowRight} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useMemo} from 'react';
import {Link} from 'react-router-dom';
import {get} from '../api';
import {usePortfolio} from '../lib/hooks';
import type {PlatformData} from '../types';
import {LakehouseFrame} from './LakehouseFrame';

/** This use case's path through the Corporate Data Lakehouse, lit up from its architecture. */
export function CasePath({caseId}: {caseId: string}) {
  const platform = useQuery({queryKey: ['platform'], queryFn: () => get<PlatformData>('/api/platform')});
  const portfolio = usePortfolio();
  const rows = useMemo(() => new Map((portfolio.data?.rows ?? []).map((r) => [r.id, r])), [portfolio.data]);
  if (!platform.data) return null;
  const mine = platform.data.cases.find((c) => c.id === caseId);
  const count = mine?.blocks.length ?? 0;
  return (
    <Paper className="rv-card lh-card" p="md" mb="md">
      <Group justify="space-between" mb="sm" wrap="wrap">
        <div>
          <Text className="rv-eyebrow">Where it sits in the lakehouse</Text>
          <Text size="sm" c="dimmed">
            {count ? `Lit up from the ${count} platform blocks named in the architecture below.` : 'Add components below and this use case’s path through the platform lights up here.'}
          </Text>
        </div>
        <Button component={Link} to={`/platform${count ? `?trace=${caseId}` : ''}`} variant="light" size="compact-sm" rightSection={<IconArrowRight size={14} />}>
          Open Platform view
        </Button>
      </Group>
      <LakehouseFrame data={platform.data} rows={rows} mode="case" focus={caseId} title="This use case in the Corporate Data Lakehouse" />
    </Paper>
  );
}
