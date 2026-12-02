import {Alert, Badge, Box, Button, Checkbox, Divider, Drawer, FileButton, Group, Paper, ScrollArea, Select, Stack, Switch, Tabs, Text, Textarea, TextInput} from '@mantine/core';
import {useQuery} from '@tanstack/react-query';
import {useEffect, useRef, useState} from 'react';
import {get, post, streamChat, upload} from '../api';
import {useCopilot, type CopilotTab} from '../lib/copilot';
import {describeValue, ago} from '../lib/format';
import {notifyError, useAction, useCan, usePortfolio} from '../lib/hooks';
import type {ActResult, Change, Review} from '../types';
import {CopilotAvatar, CopilotStatusLine} from './CopilotAvatar';
import {CitedText, EmptyState, Loading, ModeTag} from './ui';

function MonjezDrawerTitle({phase}: {phase: ReturnType<typeof useCopilot>['phase']}) {
  return (
    <div className="copilot-header-band">
      <CopilotAvatar phase={phase} size={36} />
      <div>
        <div className="monjez-title">منجز</div>
        <Text className="monjez-subtitle" component="span">
          Monjez · portfolio copilot
        </Text>
        <div style={{marginTop: 4}}>
          <CopilotStatusLine phase={phase} />
        </div>
      </div>
    </div>
  );
}

export function CopilotDrawer() {
  const copilot = useCopilot();
  return (
    <Drawer
      className="copilot-drawer"
      opened={copilot.opened}
      onClose={copilot.close}
      position="right"
      size={560}
      title={<MonjezDrawerTitle phase={copilot.phase} />}
      padding="md"
      keepMounted
    >
      <Tabs value={copilot.tab} onChange={(v) => copilot.setTab((v ?? 'ask') as CopilotTab)} keepMounted>
        <Tabs.List mb="md">
          <Tabs.Tab value="ask">Ask</Tabs.Tab>
          <Tabs.Tab value="act">Make changes</Tabs.Tab>
          <Tabs.Tab value="notes">Update from notes</Tabs.Tab>
        </Tabs.List>
        <Tabs.Panel value="ask">
          <AskPanel />
        </Tabs.Panel>
        <Tabs.Panel value="act">
          <ActPanel />
        </Tabs.Panel>
        <Tabs.Panel value="notes">
          <NotesPanel />
        </Tabs.Panel>
      </Tabs>
    </Drawer>
  );
}

interface Msg {
  role: 'user' | 'assistant';
  content: string;
}

const SUGGESTIONS = ['Which use cases are at risk and why?', 'What should I discuss at the next SteerCo?', 'Who is overloaded in the next two weeks?'];

function AskPanel() {
  const {setPhase} = useCopilot();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({block: 'end'});
  }, [messages]);
  useEffect(() => () => abort.current?.abort(), []);

  const send = async (question: string) => {
    if (!question.trim() || busy) return;
    const history = messages.slice(-10);
    setMessages((m) => [...m, {role: 'user', content: question}, {role: 'assistant', content: ''}]);
    setText('');
    setBusy(true);
    setPhase('thinking');
    abort.current = new AbortController();
    let gotChunk = false;
    try {
      await streamChat(
        {question, history},
        (chunk) => {
          if (!gotChunk) {
            gotChunk = true;
            setPhase('streaming');
          }
          setMessages((m) => m.map((x, i) => (i === m.length - 1 ? {...x, content: x.content + chunk} : x)));
        },
        abort.current.signal,
      );
      setPhase('idle');
    } catch (e) {
      setMessages((m) => m.slice(0, -1));
      setPhase('error');
      notifyError(e, 'Monjez unavailable');
      setTimeout(() => setPhase('idle'), 2500);
    } finally {
      setBusy(false);
    }
  };

  return (
    <Stack gap="sm">
      <ScrollArea h="calc(100vh - 260px)" type="auto">
        <Stack gap="sm" pr="xs">
          {messages.length === 0 && (
            <Stack gap={6}>
              <Text size="sm" c="dimmed">
                Ask about the portfolio. Answers use your live data and link to the records they come from.
              </Text>
              {SUGGESTIONS.map((s) => (
                <Button key={s} className="copilot-suggestion-chip" variant="light" color="orange" size="compact-sm" justify="flex-start" onClick={() => void send(s)}>
                  {s}
                </Button>
              ))}
            </Stack>
          )}
          {messages.map((m, i) => (
            <Paper key={i} p="sm" withBorder className={m.role === 'assistant' ? 'copilot-message-ai' : undefined} bg={m.role === 'user' ? 'var(--mantine-color-gray-0)' : undefined}>
              <Text size="xs" c="dimmed" mb={2}>
                {m.role === 'user' ? 'You' : 'منجز Monjez'}
              </Text>
              <Text size="sm" style={{whiteSpace: 'pre-wrap'}}>
                {m.role === 'assistant' ? <CitedText text={m.content || '…'} /> : m.content}
              </Text>
            </Paper>
          ))}
          <div ref={end} />
        </Stack>
      </ScrollArea>
      <Group align="flex-end" wrap="nowrap">
        <Textarea
          style={{flex: 1}}
          autosize
          minRows={2}
          maxRows={5}
          placeholder="Ask a question"
          value={text}
          onChange={(e) => setText(e.currentTarget.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
              e.preventDefault();
              void send(text);
            }
          }}
        />
        <Button loading={busy} onClick={() => void send(text)}>
          Send
        </Button>
      </Group>
    </Stack>
  );
}

function ChangeList({changes}: {changes: Change[]}) {
  return (
    <Stack gap={4}>
      {changes.map((c, i) => (
        <Box key={i} fz="sm">
          <Text span fw={600}>
            {c.label ?? c.path}
          </Text>
          <Text span c="dimmed">
            {' '}
            {describeValue(c.before)} → {describeValue(c.after)}
          </Text>
        </Box>
      ))}
    </Stack>
  );
}

function ActPanel() {
  const can = useCan();
  const [request, setRequest] = useState('');
  const [result, setResult] = useState<ActResult | null>(null);
  const plan = useAction(() => post<ActResult>('/api/copilot/act', {request}), {onDone: setResult, silent: false});
  const apply = useAction(() => post('/api/change-sets/apply', {ops: result?.ops ?? [], description: result?.summary || 'Copilot change'}), {
    ok: 'Changes applied',
    onDone: () => {
      setResult(null);
      setRequest('');
    },
  });
  const blocked = !result?.preview.ok || (result?.ops.length ?? 0) === 0;
  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Describe the change in plain words. You will see exactly what changes before anything is saved.
      </Text>
      <Textarea autosize minRows={3} placeholder="For example: move Advanced CRM document pipeline to Build" value={request} onChange={(e) => setRequest(e.currentTarget.value)} />
      <Group justify="flex-end">
        <Button disabled={request.trim().length < 3} loading={plan.isPending} onClick={() => plan.mutate(undefined)}>
          Preview changes
        </Button>
      </Group>
      {result && (
        <Paper withBorder p="sm">
          <Group gap="xs" mb={6}>
            <ModeTag mode={result.mode} />
            <Text fw={600} size="sm">
              {result.summary || 'No change proposed'}
            </Text>
          </Group>
          {result.clarification && <Alert color="blue">{result.clarification}</Alert>}
          {result.warnings.map((w) => (
            <Alert key={w} color="yellow" mt={6}>
              {w}
            </Alert>
          ))}
          {result.preview.errors.map((e) => (
            <Alert key={e.message} color="red" mt={6} title="This cannot be applied">
              {e.message}
            </Alert>
          ))}
          {result.preview.changes.length > 0 && (
            <>
              <Divider my="xs" label="Will change" />
              <ChangeList changes={result.preview.changes} />
            </>
          )}
          <Group justify="flex-end" mt="sm">
            <Button variant="default" onClick={() => setResult(null)}>
              Discard
            </Button>
            <Button disabled={blocked || !can.contributor} loading={apply.isPending} onClick={() => apply.mutate(undefined)}>
              Apply changes
            </Button>
          </Group>
          {!can.contributor && (
            <Text size="xs" c="dimmed" ta="right">
              Your role is read-only.
            </Text>
          )}
        </Paper>
      )}
    </Stack>
  );
}

function NotesPanel() {
  const copilot = useCopilot();
  const can = useCan();
  const portfolio = usePortfolio();
  const [title, setTitle] = useState('');
  const [text, setText] = useState('');
  const [useAi, setUseAi] = useState(true);
  const [note, setNote] = useState('');
  const reviews = useQuery({queryKey: ['reviews'], queryFn: () => get<Review[]>('/api/reviews')});
  const detail = useQuery({queryKey: ['review', copilot.reviewId], queryFn: () => get<Review>(`/api/reviews/${copilot.reviewId}`), enabled: !!copilot.reviewId});
  const [accept, setAccept] = useState<Set<string>>(new Set());
  const [assign, setAssign] = useState<Record<string, string>>({});

  useEffect(() => {
    if (detail.data) {
      setAccept(new Set(detail.data.items.filter((i) => i.decision === 'Pending' && i.op).map((i) => i.id)));
      setAssign({});
    }
  }, [detail.data]);

  const read = useAction((f: File) => upload<{text: string; name: string}>('/api/files/extract', f), {
    onDone: (r) => {
      setText((t) => (t ? `${t}\n\n${r.text}` : r.text));
      setTitle((t) => t || r.name.replace(/\.[^.]+$/, ''));
    },
  });
  const create = useAction(() => post<Review>('/api/reviews', {title: title || 'Update from notes', text, use_ai: useAi}), {
    onDone: (r) => {
      setNote(r.note ?? '');
      setText('');
      setTitle('');
      copilot.open('notes', r.id);
    },
    ok: 'Proposed updates are ready to review',
  });
  const finish = useAction(
    (rejectIds: string[]) => post(`/api/reviews/${copilot.reviewId}/apply`, {accept: [...accept], reject: rejectIds, assign}),
    {ok: 'Review saved'},
  );

  const review = detail.data;
  const pending = review?.items.filter((i) => i.decision === 'Pending' || i.decision === 'Clarify') ?? [];

  if (copilot.reviewId) {
    return (
      <Stack>
        <Group justify="space-between">
          <Button variant="subtle" size="compact-sm" onClick={() => copilot.open('notes', null)}>
            Back to reviews
          </Button>
          {review && (
            <Group gap="xs">
              <ModeTag mode={review.mode} />
              <Text size="xs" c="dimmed">
                {review.pending} of {review.total} pending
              </Text>
            </Group>
          )}
        </Group>
        {detail.isLoading && <Loading />}
        {note && <Alert color="yellow">{note}</Alert>}
        {review && (
          <>
            <Text fw={600}>{review.name}</Text>
            <ScrollArea h="calc(100vh - 340px)">
              <Stack gap="xs" pr="xs">
                {review.items.map((i) => {
                  const open = i.decision === 'Pending' || i.decision === 'Clarify';
                  const needsCase = i.decision === 'Clarify' || !i.use_case_id;
                  return (
                    <Paper key={i.id} withBorder p="sm" opacity={open ? 1 : 0.6}>
                      <Group justify="space-between" wrap="nowrap" align="flex-start">
                        <Group gap="xs" wrap="nowrap" align="flex-start">
                          {open && (
                            <Checkbox
                              checked={accept.has(i.id)}
                              disabled={!can.contributor || (needsCase && !assign[i.id])}
                              onChange={(e) =>
                                setAccept((s) => {
                                  const n = new Set(s);
                                  if (e.currentTarget.checked) n.add(i.id);
                                  else n.delete(i.id);
                                  return n;
                                })
                              }
                              aria-label={`Accept ${i.title}`}
                              mt={2}
                            />
                          )}
                          <div>
                            <Text size="sm" fw={600}>
                              {i.title}
                            </Text>
                            <Text size="xs" c="dimmed">
                              {i.use_case_name || 'No use case matched'} · {i.kind}
                              {i.time ? ` · ${i.time}` : ''}
                            </Text>
                          </div>
                        </Group>
                        <Badge size="sm" variant="light" color={i.decision === 'Applied' ? 'teal' : i.decision === 'Rejected' ? 'gray' : i.decision === 'Clarify' ? 'yellow' : 'blue'}>
                          {i.decision}
                        </Badge>
                      </Group>
                      {(i.before || i.after) && (
                        <Text size="sm" mt={4}>
                          <Text span c="dimmed">
                            {i.field}:{' '}
                          </Text>
                          {i.before || 'empty'} → <b>{i.after}</b>
                        </Text>
                      )}
                      {i.quote && (
                        <Text size="xs" c="dimmed" fs="italic" mt={4}>
                          “{i.quote}”
                        </Text>
                      )}
                      {open && needsCase && (
                        <Select
                          mt={6}
                          size="xs"
                          placeholder="Assign to a use case"
                          searchable
                          data={(portfolio.data?.rows ?? []).map((r) => ({value: r.id, label: r.name}))}
                          value={assign[i.id] ?? null}
                          onChange={(v) => {
                            setAssign((a) => ({...a, [i.id]: v ?? ''}));
                            if (v) setAccept((s) => new Set(s).add(i.id));
                          }}
                        />
                      )}
                    </Paper>
                  );
                })}
              </Stack>
            </ScrollArea>
            {pending.length > 0 && can.contributor && (
              <Group justify="flex-end">
                <Button variant="default" disabled={accept.size === 0} loading={finish.isPending} onClick={() => finish.mutate(pending.filter((i) => !accept.has(i.id)).map((i) => i.id))}>
                  Apply selected, reject the rest
                </Button>
                <Button disabled={accept.size === 0} loading={finish.isPending} onClick={() => finish.mutate([])}>
                  Apply {accept.size} selected
                </Button>
              </Group>
            )}
          </>
        )}
      </Stack>
    );
  }

  return (
    <Stack>
      <Text size="sm" c="dimmed">
        Paste meeting notes or upload a transcript. The assistant proposes updates to stages, actions, dependencies and dates, each with the quote it came from. You approve what is applied.
      </Text>
      <TextInput placeholder="Title, for example SteerCo 2 Dec" value={title} onChange={(e) => setTitle(e.currentTarget.value)} />
      <Textarea autosize minRows={6} maxRows={12} placeholder="Paste notes here" value={text} onChange={(e) => setText(e.currentTarget.value)} />
      <Group justify="space-between">
        <FileButton accept=".txt,.md,.vtt,.eml,.docx" onChange={(f) => f && read.mutate(f)}>
          {(props) => (
            <Button variant="default" loading={read.isPending} {...props}>
              Upload a file
            </Button>
          )}
        </FileButton>
        <Group>
          <Switch label="Use the model" checked={useAi} onChange={(e) => setUseAi(e.currentTarget.checked)} />
          <Button disabled={text.trim().length < 3 || !can.contributor} loading={create.isPending} onClick={() => create.mutate(undefined)}>
            Find updates
          </Button>
        </Group>
      </Group>
      <Divider label="Recent reviews" />
      {reviews.isLoading && <Loading />}
      {reviews.data?.length === 0 && <EmptyState title="No reviews yet" />}
      {reviews.data?.map((r) => (
        <Paper key={r.id} withBorder p="xs" style={{cursor: 'pointer'}} onClick={() => copilot.open('notes', r.id)}>
          <Group justify="space-between">
            <div>
              <Text size="sm" fw={600}>
                {r.name}
              </Text>
              <Text size="xs" c="dimmed">
                {ago(r.at)} · {r.total} proposed
              </Text>
            </div>
            <Badge color={r.pending ? 'blue' : 'gray'} variant="light">
              {r.pending ? `${r.pending} to review` : 'Done'}
            </Badge>
          </Group>
        </Paper>
      ))}
    </Stack>
  );
}
