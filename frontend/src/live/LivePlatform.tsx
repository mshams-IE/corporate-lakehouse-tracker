import {Group, Paper, Stack, Text, Title} from '@mantine/core';
import {Link} from 'react-router-dom';
import {StatusChip} from './LiveBits';
import {STATUS_LABEL, STATUS_VAR, useLiveSummary} from './live';

const STAGE_LABEL: Record<string, string> = {orchestrate: 'Orchestrate', ingest: 'Ingest', stream: 'Stream', process: 'Process', store: 'Store', serve: 'Serve'};
const BAR: Record<string, number> = {ok: 100, warn: 66, fail: 33, idle: 50};

/** Platform: added under the existing lakehouse view. Renders nothing when the add-on is off. */
export function LivePlatform() {
  const {data} = useLiveSummary();
  if (!data || (!data.cases.length && !data.services.length)) return null;
  const problems = data.totals.fail + data.totals.warn;
  return (
    <Stack gap="md">
      {data.cases.length > 0 && (
        <Paper className="rv-card" p="lg">
          <Group justify="space-between" mb="sm" wrap="wrap">
            <div>
              <Text className="rv-eyebrow">Live health</Text>
              <Title order={3}>{problems ? `${problems} use case${problems === 1 ? ' has' : 's have'} a pipeline problem` : 'Every linked pipeline is healthy'}</Title>
            </div>
            <Text size="sm" c="dimmed">
              Each tile is a layer of a use case's pipeline. Click one to watch it live.
            </Text>
          </Group>
          <div style={{overflowX: 'auto'}}>
            <div className="lv-mx" style={{['--cols' as string]: data.stages.length}}>
              <div />
              {data.stages.map((s) => (
                <Text key={s} size="sm" c="dimmed" fw={600} style={{alignSelf: 'end'}}>
                  {STAGE_LABEL[s] ?? s}
                </Text>
              ))}
              {data.cases.map((c) => (
                <div key={c.id} style={{display: 'contents'}}>
                  <Link to={`/use-cases/${c.id}?tab=live`} style={{color: 'inherit', textDecoration: 'none', alignSelf: 'center'}}>
                    <Text size="sm" fw={600}>
                      {c.name}
                    </Text>
                    <Text size="xs" c="dimmed">
                      {c.stage}
                    </Text>
                  </Link>
                  {data.stages.map((s) => {
                    const cell = c.stages?.[s];
                    if (!cell) return <div key={s} className="lv-cell lv-cell--empty" />;
                    return (
                      <Link key={s} to={`/use-cases/${c.id}?tab=live`} className="lv-cell" style={{background: STATUS_VAR[cell.status]}} aria-label={`${c.name}, ${STAGE_LABEL[s] ?? s}: ${STATUS_LABEL[cell.status]}`}>
                        {STATUS_LABEL[cell.status]}
                        <span>
                          {cell.n} asset{cell.n === 1 ? '' : 's'}
                        </span>
                      </Link>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </Paper>
      )}
      {data.services.length > 0 && (
        <Paper className="rv-card" p="lg">
          <Text className="rv-eyebrow">Data Hubs, live</Text>
          <Text size="sm" c="dimmed" mt={4} mb="sm">
            Service health from each hub's Cloudera Manager, read-only.
          </Text>
          <div className="lv-hubs">
            {data.services.map((h) => (
              <div key={h.id} className="lv-hub">
                <Group justify="space-between" wrap="nowrap" gap="xs">
                  <Text fw={600} size="sm" truncate>
                    {h.name}
                  </Text>
                  <StatusChip status={h.status} />
                </Group>
                <Text size="xs" c="dimmed" mt={2}>
                  {h.detail || h.kind}
                </Text>
                <div className="lv-bar">
                  <i style={{width: `${BAR[h.status] ?? 50}%`, background: STATUS_VAR[h.status]}} />
                </div>
              </div>
            ))}
          </div>
        </Paper>
      )}
    </Stack>
  );
}
