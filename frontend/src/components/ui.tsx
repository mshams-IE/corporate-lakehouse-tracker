import {Alert, Anchor, Badge, Box, Center, Group, Loader, Select, Stack, Text, Title, Tooltip, type SelectProps} from '@mantine/core';
import {Link} from 'react-router-dom';
import type {ReactNode} from 'react';
import {healthColor, priorityColor} from '../lib/format';
import {splitCitations, sourceRoute} from '../lib/citations';
import {useNames} from '../lib/hooks';
import type {Health, Person} from '../types';

export function HealthBadge({health, hint}: {health: Health; hint?: string}) {
  const badge = (
    <Badge color={healthColor[health] ?? 'gray'} variant="light">
      {health}
    </Badge>
  );
  return hint ? <Tooltip label={hint}>{badge}</Tooltip> : badge;
}

export function PriorityBadge({priority}: {priority: string}) {
  return (
    <Badge color={priorityColor[priority] ?? 'gray'} variant="dot">
      {priority}
    </Badge>
  );
}

export function StateBadge({state}: {state: string}) {
  if (state === 'Active') return null;
  return (
    <Badge color={state === 'Rejected' ? 'red' : 'gray'} variant="filled">
      {state}
    </Badge>
  );
}

export function Loading({label = 'Loading'}: {label?: string}) {
  return (
    <Center py="xl">
      <Group gap="sm">
        <Loader size="sm" />
        <Text c="dimmed">{label}…</Text>
      </Group>
    </Center>
  );
}

export function ErrorBox({error, title = 'Could not load'}: {error: unknown; title?: string}) {
  return (
    <Alert color="red" title={title}>
      {error instanceof Error ? error.message : 'Unknown error'}
    </Alert>
  );
}

export function PageHeader({title, subtitle, actions}: {title: string; subtitle?: ReactNode; actions?: ReactNode}) {
  return (
    <Group justify="space-between" align="flex-end" mb="md" wrap="wrap">
      <Box>
        <Title order={2}>{title}</Title>
        {subtitle && (
          <Text c="dimmed" size="sm">
            {subtitle}
          </Text>
        )}
      </Box>
      {actions && <Group gap="xs">{actions}</Group>}
    </Group>
  );
}

export function ModeTag({mode}: {mode?: string}) {
  if (!mode) return null;
  const ai = mode.startsWith('Connected');
  return (
    <Badge data-ai-badge={ai || undefined} variant={ai ? 'filled' : 'outline'} color={ai ? 'orange' : 'gray'} size="sm">
      {ai ? 'AI drafted' : mode}
    </Badge>
  );
}

export function EmptyState({title, children}: {title: string; children?: ReactNode}) {
  return (
    <Center py="xl">
      <Stack align="center" gap={4}>
        <Text fw={600}>{title}</Text>
        {children && (
          <Text c="dimmed" size="sm" ta="center" maw={460}>
            {children}
          </Text>
        )}
      </Stack>
    </Center>
  );
}

export function PersonSelect({people, ...props}: {people: Person[]} & Omit<SelectProps, 'data'>) {
  return <Select data={people.map((p) => ({value: p.id, label: p.name}))} searchable clearable {...props} />;
}

export function SourceLink({source}: {source: string}) {
  const {cases} = useNames();
  const [kind, id] = source.split('/');
  const route = sourceRoute(source);
  const label = kind === 'use_cases' && id ? cases.get(id) ?? 'use case' : kind === 'dependencies' ? 'dependency' : kind === 'effort' ? 'effort' : 'portfolio';
  return route ? (
    <Anchor component={Link} to={route} size="xs">
      {label}
    </Anchor>
  ) : (
    <Text span size="xs" c="dimmed">
      {label}
    </Text>
  );
}

/** Models sometimes echo the source as plain text, e.g. "[source: use_cases/uc1]"; the link is shown separately. */
function stripSourceTags(text: string): string {
  return text.replace(/\s*\[source:\s*[^\]]*\]/gi, '');
}

/** Models often answer in Markdown; show **bold** as bold instead of raw asterisks. */
function withBold(text: string): ReactNode[] {
  return text.split(/\*\*([^*\n]+?)\*\*/g).map((t, j) => (j % 2 ? <strong key={j}>{t}</strong> : t));
}

export function CitedText({text}: {text: string}) {
  const {cases} = useNames();
  return (
    <>
      {splitCitations(stripSourceTags(text)).map((part, i) => {
        if (part.type === 'text') return <span key={i}>{withBold(part.text)}</span>;
        const route = sourceRoute(`${part.kind}/${part.id}`);
        const label = part.kind === 'use_cases' ? cases.get(part.id) ?? 'use case' : part.kind === 'dependencies' ? 'dependency' : part.kind;
        return route ? (
          <Anchor key={i} component={Link} to={route} fw={600}>
            {label}
          </Anchor>
        ) : (
          <span key={i}>{label}</span>
        );
      })}
    </>
  );
}
