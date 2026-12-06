import {ActionIcon, Button, Group, Indicator, Popover, Stack, Text, Tooltip} from '@mantine/core';
import {notifications} from '@mantine/notifications';
import {IconBell} from '@tabler/icons-react';
import {useEffect, useRef, useState} from 'react';
import {useNavigate} from 'react-router-dom';
import {useCopilot} from '../lib/copilot';
import {STATUS_VAR, useLiveSummary, type LiveAlert} from './live';

const key = (a: LiveAlert) => `${a.case_id}|${a.asset}|${a.severity}`;

/** Header: a bell for live pipeline alerts, and a pop-up when a new one appears. Renders nothing when the add-on is off. */
export function LiveBell() {
  const {data} = useLiveSummary();
  const navigate = useNavigate();
  const copilot = useCopilot();
  const [open, setOpen] = useState(false);
  const seen = useRef<Set<string> | null>(null);

  useEffect(() => {
    if (!data) return;
    const now = new Set(data.alerts.map(key));
    if (seen.current) {
      const fresh = data.alerts.filter((a) => !seen.current!.has(key(a)));
      fresh.slice(0, 2).forEach((a) =>
        notifications.show({
          color: a.severity === 'fail' ? 'red' : 'orange',
          title: `${a.case_name}: ${a.severity === 'fail' ? 'pipeline failing' : 'pipeline degraded'}`,
          message: a.message,
          autoClose: 9000,
          onClick: () => navigate(`/use-cases/${a.case_id}?tab=live`),
          style: {cursor: 'pointer'},
        }),
      );
    }
    seen.current = now;
  }, [data, navigate]);

  if (!data) return null;
  const alerts = data.alerts;
  return (
    <Popover opened={open} onChange={setOpen} position="bottom-end" width={380} shadow="md">
      <Popover.Target>
        <Tooltip label="Live pipeline alerts">
          <Indicator disabled={!alerts.length} label={alerts.length} size={16} color="red" offset={4}>
            <ActionIcon variant="default" aria-label={`Live pipeline alerts: ${alerts.length}`} onClick={() => setOpen((o) => !o)}>
              <IconBell size={16} />
            </ActionIcon>
          </Indicator>
        </Tooltip>
      </Popover.Target>
      <Popover.Dropdown>
        <Text fw={700}>Live pipeline alerts</Text>
        <Text size="xs" c="dimmed" mb="xs">
          They close on their own when a pipeline recovers. Delivery alerts stay on Today.
        </Text>
        <Stack gap={6}>
          {alerts.length ? (
            alerts.slice(0, 8).map((a) => (
              <button
                key={key(a)}
                type="button"
                className="rv-card"
                style={{textAlign: 'left', padding: 10, cursor: 'pointer', display: 'grid', gridTemplateColumns: 'auto minmax(0,1fr)', gap: 10, color: 'inherit', font: 'inherit'}}
                onClick={() => {
                  setOpen(false);
                  navigate(`/use-cases/${a.case_id}?tab=live`);
                }}
              >
                <span className="lv-dot" style={{background: STATUS_VAR[a.severity]}} />
                <span>
                  <Text size="sm" fw={600}>
                    {a.case_name}
                  </Text>
                  <Text size="xs" c="dimmed">
                    {a.message}
                  </Text>
                </span>
              </button>
            ))
          ) : (
            <Text size="sm" c="dimmed">
              All linked pipelines are healthy.
            </Text>
          )}
        </Stack>
        {alerts.length > 0 && (
          <Group justify="flex-end" mt="sm">
            <Button
              size="xs"
              variant="light"
              onClick={() => {
                setOpen(false);
                copilot.ask('Which live pipelines have problems right now, and what should we do first?');
              }}
            >
              Ask Monjez
            </Button>
          </Group>
        )}
      </Popover.Dropdown>
    </Popover>
  );
}
