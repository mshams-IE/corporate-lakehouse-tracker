import {Alert, Anchor, Badge, Button, FileButton, Group, Modal, Select, Stack, Tabs, Text, Textarea, TextInput} from '@mantine/core';
import {useState} from 'react';
import {Link, useNavigate} from 'react-router-dom';
import {post, upload} from '../api';
import {useAction, usePortfolio} from '../lib/hooks';
import {ModeTag, PersonSelect} from './ui';

interface Draft {
  name: string;
  summary: string;
  sponsor: string;
  requested: string;
  conditions: string;
  next_milestone: string;
  priority: string;
}

const EMPTY: Draft = {name: '', summary: '', sponsor: '', requested: '', conditions: '', next_milestone: '', priority: 'Medium'};

export function NewUseCaseDialog({opened, onClose, initialTab = 'form'}: {opened: boolean; onClose: () => void; initialTab?: 'form' | 'intake'}) {
  const navigate = useNavigate();
  const portfolio = usePortfolio();
  const [tab, setTab] = useState<string>(initialTab);
  const [draft, setDraft] = useState<Draft>(EMPTY);
  const [owner, setOwner] = useState<string | null>(null);
  const [source, setSource] = useState('');
  const [analysis, setAnalysis] = useState<{mode: string; note: string; duplicates: {id: string; name: string; stage: string; score: number}[]} | null>(null);
  const reset = () => {
    setDraft(EMPTY);
    setOwner(null);
    setSource('');
    setAnalysis(null);
    setTab(initialTab);
  };
  const close = () => {
    reset();
    onClose();
  };
  const set = (k: keyof Draft) => (v: string | null) => setDraft((d) => ({...d, [k]: v ?? ''}));

  const read = useAction((file: File) => upload<{text: string; truncated: boolean}>('/api/files/extract', file), {onDone: (r) => setSource((s) => (s ? `${s}\n\n${r.text}` : r.text))});
  const analyse = useAction(() => post<{draft: Draft; duplicates: {id: string; name: string; stage: string; score: number}[]; mode: string; note: string}>('/api/intake/draft', {text: source}), {
    onDone: (r) => {
      setDraft({...EMPTY, ...r.draft});
      setAnalysis({mode: r.mode, note: r.note, duplicates: r.duplicates});
      setTab('form');
    },
  });
  const create = useAction(
    () => {
      const fields: Record<string, unknown> = {...draft};
      Object.keys(fields).forEach((k) => fields[k] === '' && delete fields[k]);
      if (owner) fields.owner_id = owner;
      return post<{id: string}>('/api/use-cases', {fields, stage: 'Intake'});
    },
    {
      ok: 'Use case created',
      onDone: (r) => {
        close();
        navigate(`/use-cases/${r.id}`);
      },
    },
  );

  return (
    <Modal opened={opened} onClose={close} title="New use case" size="lg">
      <Tabs value={tab} onChange={(v) => setTab(v ?? 'form')}>
        <Tabs.List mb="md">
          <Tabs.Tab value="form">Details</Tabs.Tab>
          <Tabs.Tab value="intake">From an email or notes</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="intake">
          <Stack>
            <Text size="sm" c="dimmed">
              Paste a request email, chat or meeting notes. The assistant drafts the record and checks for similar use cases.
            </Text>
            <Textarea minRows={8} autosize maxRows={14} placeholder="Paste text here" value={source} onChange={(e) => setSource(e.currentTarget.value)} />
            <Group justify="space-between">
              <FileButton accept=".txt,.md,.vtt,.eml,.docx" onChange={(f) => f && read.mutate(f)}>
                {(props) => (
                  <Button variant="default" loading={read.isPending} {...props}>
                    Upload .txt, .md, .vtt, .eml or .docx
                  </Button>
                )}
              </FileButton>
              <Button disabled={source.trim().length < 3} loading={analyse.isPending} onClick={() => analyse.mutate(undefined)}>
                Draft the use case
              </Button>
            </Group>
          </Stack>
        </Tabs.Panel>
        <Tabs.Panel value="form">
          <Stack>
            {analysis && (
              <Stack gap={6}>
                <Group gap="xs">
                  <ModeTag mode={analysis.mode} />
                  <Text size="sm" c="dimmed">
                    Review the draft before saving.
                  </Text>
                </Group>
                {analysis.note && <Alert color="yellow">{analysis.note}</Alert>}
                {analysis.duplicates.length > 0 && (
                  <Alert color="orange" title="Similar use cases already exist">
                    <Stack gap={2}>
                      {analysis.duplicates.map((d) => (
                        <Group key={d.id} gap="xs">
                          <Anchor component={Link} to={`/use-cases/${d.id}`} onClick={close} size="sm">
                            {d.name}
                          </Anchor>
                          <Badge size="sm" variant="light">
                            {d.stage}
                          </Badge>
                          <Text size="xs" c="dimmed">
                            {Math.round(d.score * 100)}% similar
                          </Text>
                        </Group>
                      ))}
                    </Stack>
                  </Alert>
                )}
              </Stack>
            )}
            <TextInput label="Name" required value={draft.name} onChange={(e) => set('name')(e.currentTarget.value)} data-autofocus />
            <Textarea label="Business outcome" autosize minRows={2} value={draft.summary} onChange={(e) => set('summary')(e.currentTarget.value)} />
            <Group grow align="flex-start">
              <TextInput label="Business sponsor" value={draft.sponsor} onChange={(e) => set('sponsor')(e.currentTarget.value)} />
              <Select label="Priority" data={['High', 'Medium', 'Low']} value={draft.priority} onChange={set('priority')} allowDeselect={false} />
              <PersonSelect people={portfolio.data?.people ?? []} label="Delivery lead" value={owner} onChange={setOwner} />
            </Group>
            <Textarea label="What was requested" autosize minRows={2} value={draft.requested} onChange={(e) => set('requested')(e.currentTarget.value)} />
            <TextInput label="Next milestone" value={draft.next_milestone} onChange={(e) => set('next_milestone')(e.currentTarget.value)} />
            <Group justify="flex-end">
              <Button variant="default" onClick={close}>
                Cancel
              </Button>
              <Button disabled={!draft.name.trim()} loading={create.isPending} onClick={() => create.mutate(undefined)}>
                Create in Intake
              </Button>
            </Group>
          </Stack>
        </Tabs.Panel>
      </Tabs>
    </Modal>
  );
}
