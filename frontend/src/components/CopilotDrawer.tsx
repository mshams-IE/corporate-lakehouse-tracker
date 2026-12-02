import {ActionIcon, Alert, Badge, Box, Button, Checkbox, CloseButton, Divider, FileButton, Group, Paper, ScrollArea, Select, Stack, Switch, Tabs, Text, Textarea, TextInput, Tooltip, UnstyledButton} from '@mantine/core';
import {IconMessageCircle, IconMessagePlus, IconNotes, IconPencil} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useEffect, useRef, useState} from 'react';
import {useLocation} from 'react-router-dom';
import {get, post, streamChat, upload} from '../api';
import {useCopilot, type CopilotTab} from '../lib/copilot';
import {describeValue, ago} from '../lib/format';
import {notifyError, useAction, useCan, usePortfolio} from '../lib/hooks';
import {useReducedMotion} from '../lib/motion';
import type {ActResult, Change, Review} from '../types';
import {CopilotAvatar, CopilotStatusLine} from './CopilotAvatar';
import {CitedText, EmptyState, Loading, ModeTag} from './ui';

const TABS: {value: CopilotTab; label: string; short: string; icon: typeof IconMessageCircle}[] = [
  {value: 'ask', label: 'Ask', short: 'Ask', icon: IconMessageCircle},
  {value: 'act', label: 'Make changes', short: 'Change', icon: IconPencil},
  {value: 'notes', label: 'Update from notes', short: 'Notes', icon: IconNotes},
];

/** What the person is looking at, so Monjez can say so and suggest relevant questions. */
function usePageContext(): {label: string; suggestions: string[]} {
  const {pathname} = useLocation();
  const portfolio = usePortfolio();
  const caseId = pathname.match(/^\/use-cases\/([^/]+)/)?.[1];
  if (caseId) {
    const row = portfolio.data?.rows.find((r) => r.id === caseId);
    const name = row?.name ?? 'this use case';
    return {
      label: row ? `${row.name} · ${row.stage}` : 'Use case',
      suggestions: [`What is the status of ${name}, and what are the risks?`, `What blocks ${name} from moving to the next stage?`, `Draft a short status update on ${name} for the sponsor`],
    };
  }
  if (pathname.startsWith('/steerco')) return {label: 'SteerCo mode', suggestions: ['What should I discuss at the next SteerCo?', 'Which decisions do we need from the SteerCo?', 'Summarise the portfolio in three lines']};
  if (pathname.startsWith('/team')) return {label: 'Team and capacity', suggestions: ['Who is overloaded in the next two weeks?', 'Where do we have spare capacity this month?', 'Which use cases are short of people?']};
  if (pathname.startsWith('/portfolio')) return {label: 'Portfolio', suggestions: SUGGESTIONS};
  return {label: 'Today · whole portfolio', suggestions: SUGGESTIONS};
}

/** Fixed bar on the right edge: the robot, its status light and shortcuts into each mode. */
function MonjezRail() {
  const copilot = useCopilot();
  const busy = copilot.phase === 'thinking' || copilot.phase === 'streaming';
  return (
    <nav className={`monjez-rail monjez-rail--${copilot.phase}`} aria-label="Monjez copilot" data-open={copilot.opened || undefined}>
      <Tooltip label={copilot.opened ? 'Close Monjez' : 'Ask Monjez (Ctrl/Cmd + J)'} position="left">
        <UnstyledButton className="monjez-rail-bot" onClick={() => (copilot.opened ? copilot.close() : copilot.open(copilot.tab))} aria-label={copilot.opened ? 'Close Monjez' : 'Open Monjez'}>
          <CopilotAvatar phase={copilot.phase} size={46} />
          <span className="monjez-rail-name" lang="ar">
            منجز
          </span>
        </UnstyledButton>
      </Tooltip>
      <span className={`monjez-rail-led${busy ? ' is-busy' : ''}`}>{STATUS_SHORT[copilot.phase]}</span>
      <span className="monjez-rail-sep" />
      {TABS.map((t) => (
        <Tooltip key={t.value} label={t.label} position="left">
          <UnstyledButton className="monjez-rail-btn" data-active={(copilot.opened && copilot.tab === t.value) || undefined} onClick={() => copilot.open(t.value)}>
            <t.icon size={18} />
            <span>{t.short}</span>
          </UnstyledButton>
        </Tooltip>
      ))}
    </nav>
  );
}

const STATUS_SHORT = {idle: 'READY', thinking: 'INFER', streaming: 'STREAM', error: 'FAULT'} as const;

export function CopilotDrawer() {
  const copilot = useCopilot();
  const ctx = usePageContext();
  // Remounting the Ask panel clears the conversation and cancels any answer in progress.
  const [chatId, setChatId] = useState(0);
  const newChat = () => {
    setChatId((n) => n + 1);
    copilot.setPhase('idle');
    copilot.setTab('ask');
  };
  const {close, opened, open, tab} = copilot;

  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'j') {
        e.preventDefault();
        if (opened) close();
        else open(tab);
      }
      if (e.key === 'Escape' && opened) close();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [opened, close, open, tab]);

  return (
    <>
      <MonjezRail />
      <section className={`monjez-float monjez-float--${copilot.phase}`} aria-label="Monjez copilot panel" hidden={!copilot.opened}>
        <header className="monjez-float-header">
          <CopilotAvatar phase={copilot.phase} size={60} />
          <Box style={{flex: 1, minWidth: 0}}>
            <Text fw={700} size="lg" lh={1.2}>
              <span lang="ar" className="monjez-ar">
                منجز
              </span>{' '}
              Monjez
            </Text>
            <Text size="xs" c="dimmed">
              Portfolio copilot · answers cite your records
            </Text>
            <CopilotStatusLine phase={copilot.phase} />
          </Box>
          <Tooltip label="New chat">
            <ActionIcon variant="subtle" color="gray" size="lg" aria-label="New chat" onClick={newChat}>
              <IconMessagePlus size={18} />
            </ActionIcon>
          </Tooltip>
          <CloseButton aria-label="Close Monjez" onClick={copilot.close} />
        </header>
        <Tabs value={copilot.tab} onChange={(v) => copilot.setTab((v ?? 'ask') as CopilotTab)} keepMounted className="monjez-tabs" color="orange">
          <Tabs.List px="sm">
            {TABS.map((t) => (
              <Tabs.Tab key={t.value} value={t.value}>
                {t.label}
              </Tabs.Tab>
            ))}
          </Tabs.List>
          <Group gap={8} px="md" py={8} wrap="wrap">
            <Text size="xs" c="dimmed" tt="uppercase" fw={600} style={{letterSpacing: '0.06em'}}>
              Looking at
            </Text>
            <Badge variant="light" size="sm" tt="none">
              {ctx.label}
            </Badge>
          </Group>
          <Tabs.Panel value="ask" className="monjez-panel">
            <AskPanel key={chatId} suggestions={ctx.suggestions} />
          </Tabs.Panel>
          <Tabs.Panel value="act" className="monjez-panel monjez-panel--scroll">
            <ActPanel />
          </Tabs.Panel>
          <Tabs.Panel value="notes" className="monjez-panel monjez-panel--scroll">
            <NotesPanel />
          </Tabs.Panel>
        </Tabs>
      </section>
    </>
  );
}

interface Msg {
  role: 'user' | 'assistant';
  content: string;
  /** The model's working, kept apart from the answer and shown only on request. */
  reasoning?: string;
}

const SUGGESTIONS = ['Which use cases are at risk and why?', 'What should I discuss at the next SteerCo?', 'Who is overloaded in the next two weeks?'];
const STEPS = ['Reading portfolio records', 'Finding the records that answer this', 'Composing the answer'];

/** Last few lines of the model's working while it reasons, so the wait shows progress. */
function ReasoningTail({text}: {text: string}) {
  const tail = text.length > 420 ? '…' + text.slice(-420) : text;
  return (
    <div className="monjez-reasoning-live" aria-hidden="true">
      {tail}
    </div>
  );
}

function ReasoningDetails({text}: {text: string}) {
  return (
    <details className="monjez-reasoning">
      <summary>Show reasoning</summary>
      <div>{text.trim()}</div>
    </details>
  );
}

function ThinkingSteps() {
  const reduced = useReducedMotion();
  const [step, setStep] = useState(0);
  useEffect(() => {
    if (reduced) return;
    const t = setInterval(() => setStep((s) => Math.min(s + 1, STEPS.length - 1)), 1100);
    return () => clearInterval(t);
  }, [reduced]);
  return (
    <ol className="monjez-steps" aria-live="polite">
      {STEPS.map((s, i) => (
        <li key={s} data-state={i < step ? 'done' : i === step ? 'run' : 'wait'}>
          {s}
        </li>
      ))}
    </ol>
  );
}

function AskPanel({suggestions}: {suggestions: string[]}) {
  const {setPhase, phase, pending, clearPending} = useCopilot();
  const [messages, setMessages] = useState<Msg[]>([]);
  const [text, setText] = useState('');
  const [busy, setBusy] = useState(false);
  const abort = useRef<AbortController | null>(null);
  const end = useRef<HTMLDivElement>(null);

  useEffect(() => {
    end.current?.scrollIntoView({block: 'end'});
  }, [messages, phase]);
  useEffect(() => () => abort.current?.abort(), []);

  const send = async (question: string) => {
    if (!question.trim() || busy) return;
    const history = messages.slice(-10).map(({role, content}) => ({role, content}));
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
        (thought) => setMessages((m) => m.map((x, i) => (i === m.length - 1 ? {...x, reasoning: (x.reasoning ?? '') + thought} : x))),
      );
      setPhase('idle');
    } catch (e) {
      if (abort.current?.signal.aborted) return; // cleared by New chat
      setMessages((m) => m.slice(0, -1));
      setPhase('error');
      notifyError(e, 'Monjez unavailable');
      setTimeout(() => setPhase('idle'), 2500);
    } finally {
      setBusy(false);
    }
  };

  useEffect(() => {
    if (pending && !busy) {
      clearPending();
      void send(pending);
    }
    // send is recreated each render; pending is the trigger
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [pending, busy]);

  return (
    <Stack gap={0} className="monjez-ask">
      <ScrollArea className="monjez-ask-scroll" type="auto">
        <Stack gap="sm" p="md" pt={4}>
          {messages.length === 0 && (
            <Stack align="center" gap={6} py="lg" ta="center">
              <CopilotAvatar phase={phase} size={84} />
              <Text fw={600}>Ask me about your portfolio</Text>
              <Text size="sm" c="dimmed" maw={300}>
                Answers use your live data and link to the records they come from.
              </Text>
            </Stack>
          )}
          {messages.map((m, i) => {
            const last = i === messages.length - 1;
            if (m.role === 'user') {
              return (
                <div key={i} className="monjez-msg monjez-msg--me">
                  {m.content}
                </div>
              );
            }
            return (
              <div key={i} className="monjez-msg monjez-msg--ai">
                {last && phase === 'thinking' && !m.content ? (
                  <>
                    <ThinkingSteps />
                    {m.reasoning?.trim() && <ReasoningTail text={m.reasoning} />}
                  </>
                ) : (
                  <>
                    <Text size="sm" style={{whiteSpace: 'pre-wrap'}} component="div">
                      <CitedText text={m.content.replace(/^\s+/, '')} />
                      {last && phase === 'streaming' && <span className="monjez-caret" />}
                    </Text>
                    {m.reasoning?.trim() && !(last && busy) && <ReasoningDetails text={m.reasoning} />}
                  </>
                )}
              </div>
            );
          })}
          <div ref={end} />
        </Stack>
      </ScrollArea>
      <Stack gap={6} px="md" py="sm" className="monjez-suggestions">
        {suggestions.map((s) => (
          <Button key={s} className="copilot-suggestion-chip" variant="light" color="orange" size="compact-sm" justify="flex-start" disabled={busy} onClick={() => void send(s)} styles={{root: {height: 'auto'}, label: {whiteSpace: 'normal', textAlign: 'left', lineHeight: 1.35}}} py={6}>
            {s}
          </Button>
        ))}
      </Stack>
      <Group align="flex-end" wrap="nowrap" px="md" py="sm" className="monjez-input">
        <Textarea
          style={{flex: 1}}
          autosize
          minRows={1}
          maxRows={5}
          placeholder="Ask about this page…"
          aria-label="Ask Monjez"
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
            <ScrollArea.Autosize mah="calc(100vh - 380px)">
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
            </ScrollArea.Autosize>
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
