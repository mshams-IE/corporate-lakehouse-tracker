import {Badge, Button, Card, Grid, Group, Stack, Text, Title} from '@mantine/core';
import {useQuery, useMutation, useQueryClient} from '@tanstack/react-query';
import {api} from '../api';

export function TodayPage() {
  const qc = useQueryClient();
  const {data, isLoading} = useQuery({
    queryKey: ['today'],
    queryFn: () => api<{alerts: {key: string; title: string; severity: string; action: string; use_case_id?: string}[]; kpis: Record<string, unknown>; brief: {headline: string; lines: {text: string; source: string}[]}}>('/api/today'),
  });
  const briefMut = useMutation({
    mutationFn: () => api('/api/today/brief/generate', {method: 'POST'}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['today']}),
  });
  const snooze = useMutation({
    mutationFn: (key: string) => api('/api/alerts/snooze', {method: 'POST', body: JSON.stringify({alert_key: key, days: 7})}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['today']}),
  });

  if (isLoading || !data) return <Text>Loading Today…</Text>;
  const effort = data.kpis.effort as {balance: number; used: number; budget: number};

  return (
    <Stack gap="md">
      <Group justify="space-between">
        <Title order={2}>Today</Title>
        <Button onClick={() => briefMut.mutate()} loading={briefMut.isPending}>
          Refresh AI brief
        </Button>
      </Group>
      <Card withBorder>
        <Title order={4}>{data.brief.headline}</Title>
        {data.brief.lines.map((l) => (
          <Text key={l.source} size="sm">
            {l.text} <Badge size="xs">{l.source}</Badge>
          </Text>
        ))}
      </Card>
      <Grid>
        <Grid.Col span={{base: 12, md: 4}}>
          <Card withBorder>
            <Text c="dimmed">Person-days remaining</Text>
            <Title>{effort.balance.toFixed(0)}</Title>
          </Card>
        </Grid.Col>
        <Grid.Col span={{base: 12, md: 4}}>
          <Card withBorder>
            <Text c="dimmed">Active use cases</Text>
            <Title>{String(data.kpis.active)}</Title>
          </Card>
        </Grid.Col>
        <Grid.Col span={{base: 12, md: 4}}>
          <Card withBorder>
            <Text c="dimmed">At risk / blocked</Text>
            <Title>{String(data.kpis.at_risk)}</Title>
          </Card>
        </Grid.Col>
      </Grid>
      <Title order={3}>Attention inbox</Title>
      {data.alerts.length === 0 ? (
        <Text c="dimmed">Nothing needs action right now.</Text>
      ) : (
        data.alerts.map((a) => (
          <Card key={a.key} withBorder>
            <Group justify="space-between">
              <div>
                <Badge color={a.severity === 'high' ? 'red' : a.severity === 'medium' ? 'yellow' : 'gray'}>{a.severity}</Badge>
                <Text fw={600}>{a.title}</Text>
              </div>
              <Button size="xs" variant="light" onClick={() => snooze.mutate(a.key)}>
                Snooze 7d
              </Button>
            </Group>
          </Card>
        ))
      )}
    </Stack>
  );
}