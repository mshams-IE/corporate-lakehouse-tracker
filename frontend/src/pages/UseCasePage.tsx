import {Badge, Button, Card, Group, Stack, Tabs, Text, Textarea, Title} from '@mantine/core';
import {useMutation, useQuery, useQueryClient} from '@tanstack/react-query';
import {useState} from 'react';
import {useParams} from 'react-router-dom';
import {api} from '../api';

export function UseCasePage() {
  const {id} = useParams();
  const qc = useQueryClient();
  const {data} = useQuery({
    queryKey: ['use-case', id],
    queryFn: () => api<{use_case: Record<string, unknown>; checklist: {title: string; status: string; stage: string}[]; gate_errors: string[]; health_suggested: string}>(`/api/use-cases/${id}`),
    enabled: !!id,
  });
  const advance = useMutation({
    mutationFn: (override?: string) =>
      api(`/api/use-cases/${id}/advance`, {method: 'POST', body: JSON.stringify({override_reason: override || null})}),
    onSuccess: () => qc.invalidateQueries({queryKey: ['use-case', id]}),
  });
  const [log, setLog] = useState('');
  const review = useMutation({
    mutationFn: () => api('/api/review', {method: 'POST', body: JSON.stringify({text: log, local: true, title: 'Log update'})}),
  });

  if (!data) return <Text>Loading…</Text>;
  const uc = data.use_case;
  return (
    <Stack>
      <Group>
        <Title order={2}>{String(uc.name)}</Title>
        <Badge>{String(uc.stage)}</Badge>
        <Badge color="teal">{String(uc.health)}</Badge>
        {data.health_suggested !== uc.health && <Badge color="orange">Suggested: {data.health_suggested}</Badge>}
      </Group>
      <Tabs defaultValue="checklist">
        <Tabs.List>
          <Tabs.Tab value="checklist">Checklist</Tabs.Tab>
          <Tabs.Tab value="scope">Scope</Tabs.Tab>
          <Tabs.Tab value="update">Log update</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="checklist" pt="md">
          {data.gate_errors.length > 0 && (
            <Card withBorder mb="md" bg="yellow.0">
              <Text fw={600}>Gate</Text>
              {data.gate_errors.map((e) => (
                <Text key={e} size="sm">
                  {e}
                </Text>
              ))}
              <Button mt="sm" onClick={() => advance.mutate('Manager override')}>
                Advance anyway
              </Button>
            </Card>
          )}
          {data.gate_errors.length === 0 && (
            <Button mb="md" onClick={() => advance.mutate(undefined)}>
              Advance stage
            </Button>
          )}
          {data.checklist
            .filter((c) => c.stage === uc.stage)
            .map((c) => (
              <Group key={c.title} justify="space-between">
                <Text>{c.title}</Text>
                <Badge>{c.status}</Badge>
              </Group>
            ))}
        </Tabs.Panel>
        <Tabs.Panel value="scope" pt="md">
          <Text>{String(uc.summary)}</Text>
          <Text mt="xs" size="sm">
            Agreed: {String(uc.agreed)}
          </Text>
        </Tabs.Panel>
        <Tabs.Panel value="update" pt="md">
          <Textarea label="Free-text update" minRows={4} value={log} onChange={(e) => setLog(e.target.value)} />
          <Button mt="sm" onClick={() => review.mutate()} loading={review.isPending}>
            Parse with local rules
          </Button>
        </Tabs.Panel>
      </Tabs>
    </Stack>
  );
}
