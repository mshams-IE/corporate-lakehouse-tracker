import {Button, Card, FileInput, Stack, Text, Textarea, Title} from '@mantine/core';
import {useMutation, useQuery} from '@tanstack/react-query';
import {useState} from 'react';
import {api} from '../api';

export function SettingsPage() {
  const {data} = useQuery({queryKey: ['settings'], queryFn: () => api<{ai: {configured: boolean; endpoint: string; model: string}}>('/api/settings')});
  const [notes, setNotes] = useState('');
  const [legacy, setLegacy] = useState('');
  const testAi = useMutation({mutationFn: () => api('/api/ai/test', {method: 'POST'})});
  const intake = useMutation({mutationFn: () => api('/api/intake/smart', {method: 'POST', body: JSON.stringify({notes})})});
  const imp = useMutation({
    mutationFn: () => api('/api/import/legacy', {method: 'POST', body: JSON.stringify({workspace: JSON.parse(legacy)})}),
  });
  return (
    <Stack>
      <Title order={2}>Settings</Title>
      <Card withBorder>
        <Text fw={600}>Cloudera AI Inference</Text>
        <Text size="sm">Endpoint: {data?.ai.endpoint || 'Not set'} · Model: {data?.ai.model || '—'}</Text>
        <Button mt="sm" onClick={() => testAi.mutate()} loading={testAi.isPending}>
          Test connection
        </Button>
        {testAi.isSuccess && testAi.data ? <Text c="teal">{(testAi.data as {text: string}).text}</Text> : null}
      </Card>
      <Card withBorder>
        <Title order={4}>Smart intake</Title>
        <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} minRows={4} placeholder="Paste email or workshop notes" />
        <Button mt="sm" onClick={() => intake.mutate()}>
          Draft use case
        </Button>
        {intake.isSuccess && intake.data ? <Text component="pre">{JSON.stringify(intake.data, null, 2)}</Text> : null}
      </Card>
      <Card withBorder>
        <Title order={4}>Import legacy workspace.json</Title>
        <Textarea value={legacy} onChange={(e) => setLegacy(e.target.value)} minRows={6} placeholder='{"cases":[]...}' />
        <Button mt="sm" onClick={() => imp.mutate()}>
          Import
        </Button>
      </Card>
      <FileInput label="Excel import (mapping via AI)" accept=".xlsx,.csv" description="Upload from Portfolio after selecting file in API" />
    </Stack>
  );
}