import {Button, Drawer, Group, Paper, Stack, Text, Title} from '@mantine/core';
import {Link} from 'react-router-dom';
import {ErrorBox, Loading} from '../components/ui';
import {useClusterQuery, type AssetDetail} from './cluster';
import {LinkToCase} from './LinkToCase';
import {Detail} from './LiveTab';
import {agoSec} from './live';

const SEV: Record<string, string> = {critical: 'var(--rv-blocked)', warning: 'var(--rv-review)', recovered: 'var(--rv-ok)'};

export function SevDot({severity}: {severity: string}) {
  return <span className="lv-dot" style={{background: SEV[severity] ?? 'var(--rv-hold)'}} />;
}

function name(id: string) {
  return id.split(':').slice(1).join(':') || id;
}

/** One job or asset: numbers, details, links up and down stream, events. */
export function AssetDrawer({id, onClose, onOpen}: {id: string | null; onClose: () => void; onOpen: (id: string) => void}) {
  return (
    <Drawer opened={!!id} onClose={onClose} position="right" size="lg" title="Job or asset">
      {id && <AssetBody id={id} onOpen={onOpen} />}
    </Drawer>
  );
}

function AssetBody({id, onOpen}: {id: string; onOpen: (id: string) => void}) {
  const q = useClusterQuery<AssetDetail>('asset', '/api/monitor/asset', {id});
  if (q.isLoading) return <Loading label="Reading the asset" />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  const a = q.data;
  const attrs = Object.entries(a.attrs).filter(([k, v]) => v !== null && v !== '' && k !== 'error' && typeof v !== 'object');
  return (
    <Stack gap="md">
      <Detail
        a={a}
        actions={
          <>
            {a.pipeline_id && (
              <Button size="xs" variant="default" component={Link} to={`/live/pipeline?id=${encodeURIComponent(a.pipeline_id)}`}>
                Open pipeline {a.pipeline ?? ''}
              </Button>
            )}
            <LinkToCase kind={a.kind} pattern={a.name} what={a.name} size="xs" />
          </>
        }
      />
      <Paper className="rv-card" p="md">
        <Title order={5}>Details</Title>
        {[['owner', a.owner], ['service', a.service], ['started', a.started ? new Date(a.started * 1000).toLocaleString() : null], ['source', a.source], ...attrs].map(
          ([k, v]) =>
            v !== null &&
            v !== undefined &&
            v !== '' && (
              <div key={String(k)} className="lv-row">
                <Text size="sm" c="dimmed">
                  {String(k).replace(/_/g, ' ')}
                </Text>
                <Text size="sm" fw={600} style={{overflowWrap: 'anywhere', textAlign: 'right'}}>
                  {String(v)}
                </Text>
              </div>
            ),
        )}
      </Paper>
      <Paper className="rv-card" p="md">
        <Title order={5}>Links</Title>
        {!a.upstream.length && !a.downstream.length && (
          <Text size="sm" c="dimmed">
            No links found yet.
          </Text>
        )}
        {[...a.upstream.map((u) => ({...u, dir: 'from'})), ...a.downstream.map((d) => ({...d, dir: 'to'}))].map((l) => (
          <Group key={l.dir + l.id} justify="space-between" className="lv-row">
            <Text size="sm" c="dimmed">
              {l.dir === 'from' ? 'Reads from' : 'Writes to'}
            </Text>
            <Button size="compact-sm" variant="subtle" onClick={() => onOpen(l.id)}>
              {name(l.id)}
            </Button>
          </Group>
        ))}
      </Paper>
      <Paper className="rv-card" p="md">
        <Title order={5}>Events</Title>
        {a.events.length ? (
          a.events.map((e) => (
            <div key={e.id} className="lv-ev">
              <SevDot severity={e.severity} />
              <span>{e.message}</span>
              <Text span size="xs" c="dimmed" style={{whiteSpace: 'nowrap'}}>
                {agoSec(e.ts)}
              </Text>
            </div>
          ))
        ) : (
          <Text size="sm" c="dimmed">
            No changes since the monitor started.
          </Text>
        )}
      </Paper>
    </Stack>
  );
}
