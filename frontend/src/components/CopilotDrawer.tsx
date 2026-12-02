import {Button, Drawer, Stack, Textarea, Text} from '@mantine/core';
import {useState} from 'react';
import {api} from '../api';

export function CopilotDrawer({opened, onClose}: {opened: boolean; onClose: () => void}) {
  const [q, setQ] = useState('');
  const [reply, setReply] = useState('');
  const [busy, setBusy] = useState(false);
  async function send() {
    setBusy(true);
    try {
      const res = await api<{text: string; mode: string}>('/api/chat', {method: 'POST', body: JSON.stringify({question: q, history: []})});
      setReply(`${res.mode}: ${res.text}`);
    } catch (e) {
      setReply(e instanceof Error ? e.message : 'Failed');
    } finally {
      setBusy(false);
    }
  }
  return (
    <Drawer opened={opened} onClose={onClose} title="Copilot" position="right" size="md">
      <Stack>
        <Textarea value={q} onChange={(e) => setQ(e.target.value)} placeholder="Ask about the registry…" minRows={3} />
        <Button onClick={send} loading={busy}>
          Send
        </Button>
        {reply && <Text style={{whiteSpace: 'pre-wrap'}}>{reply}</Text>}
      </Stack>
    </Drawer>
  );
}