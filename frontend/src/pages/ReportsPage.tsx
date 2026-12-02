import {Button, Card, Stack, Text, Title} from '@mantine/core';
import {useQuery, useMutation, useQueryClient} from '@tanstack/react-query';
import {api} from '../api';

export function ReportsPage() {
  const qc = useQueryClient();
  const {data} = useQuery({
    queryKey: ['reports'],
    queryFn: () => api<{id: string; name: string; status: string; body: string}[]>('/api/reports'),
  });
  const draft = useMutation({
    mutationFn: () => {
      const end = new Date().toISOString().slice(0, 10);
      const start = new Date(Date.now() - 7 * 864e5).toISOString().slice(0, 10);
      return api('/api/reports/draft', {method: 'POST', body: JSON.stringify({start, end})});
    },
    onSuccess: () => qc.invalidateQueries({queryKey: ['reports']}),
  });
  const report = data?.[0];
  return (
    <Stack>
      <Title order={2}>Reports</Title>
      <Button onClick={() => draft.mutate()} loading={draft.isPending}>
        Draft weekly status
      </Button>
      {report && (
        <Card withBorder>
          <Text fw={600}>
            {report.name} · {report.status}
          </Text>
          <Text component="pre" style={{whiteSpace: 'pre-wrap'}}>
            {report.body.slice(0, 4000)}
          </Text>
          <Button component="a" href={`/api/reports/${report.id}/export/pptx`} variant="light" mt="sm">
            Export PowerPoint
          </Button>
        </Card>
      )}
    </Stack>
  );
}