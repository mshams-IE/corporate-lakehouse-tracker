import {DndContext, PointerSensor, useDraggable, useDroppable, useSensor, useSensors, type DragEndEvent} from '@dnd-kit/core';
import {Badge, Group, Paper, ScrollArea, Stack, Text} from '@mantine/core';
import {useState} from 'react';
import {Link} from 'react-router-dom';
import {post} from '../api';
import type {PortfolioRow} from '../types';
import {useGateFlow} from './GateDialog';
import {HealthBadge, PriorityBadge} from './ui';
import {useAction} from '../lib/hooks';
import {LiveChip} from '../live/LiveBits';

function Card({row, draggable}: {row: PortfolioRow; draggable: boolean}) {
  const {attributes, listeners, setNodeRef, transform, isDragging} = useDraggable({id: row.id, disabled: !draggable});
  const style = transform ? {transform: `translate3d(${transform.x}px, ${transform.y}px, 0)`, zIndex: 20} : undefined;
  return (
    <Paper ref={setNodeRef} withBorder p="xs" shadow={isDragging ? 'md' : undefined} style={{...style, cursor: draggable ? 'grab' : 'default', opacity: row.state === 'On hold' ? 0.7 : 1}} {...attributes} {...listeners} data-testid={`card-${row.id}`}>
      <Text component={Link} to={`/use-cases/${row.id}`} size="sm" fw={600} c="inherit" style={{textDecoration: 'none'}} onPointerDown={(e) => e.stopPropagation()}>
        {row.name}
      </Text>
      <Group gap={6} mt={4} wrap="wrap">
        <HealthBadge health={row.health} />
        <PriorityBadge priority={row.priority} />
        <LiveChip caseId={row.id} />
        {row.state !== 'Active' && (
          <Badge size="sm" color="gray" variant="filled">
            {row.state}
          </Badge>
        )}
      </Group>
      <Text size="xs" c={row.sla_breached ? 'red' : 'dimmed'} mt={4}>
        {row.owner_name || 'No lead'} · {row.days_in_stage}d{row.sla_days ? ` of ${row.sla_days}d` : ''}
      </Text>
    </Paper>
  );
}

function Column({stage, rows, draggable}: {stage: string; rows: PortfolioRow[]; draggable: boolean}) {
  const {isOver, setNodeRef} = useDroppable({id: stage});
  return (
    <Paper ref={setNodeRef} w={250} p="xs" withBorder bg={isOver ? 'var(--mantine-color-brand-0)' : 'var(--mantine-color-gray-0)'} style={{flexShrink: 0}} data-testid={`column-${stage}`}>
      <Group justify="space-between" mb="xs">
        <Text fw={650} size="sm">
          {stage}
        </Text>
        <Badge variant="light" color="gray">
          {rows.length}
        </Badge>
      </Group>
      <ScrollArea.Autosize mah="calc(100vh - 330px)">
        <Stack gap="xs">
          {rows.map((r) => (
            <Card key={r.id} row={r} draggable={draggable} />
          ))}
        </Stack>
      </ScrollArea.Autosize>
    </Paper>
  );
}

export function PortfolioBoard({rows, stages, canMove}: {rows: PortfolioRow[]; stages: string[]; canMove: boolean}) {
  const sensors = useSensors(useSensor(PointerSensor, {activationConstraint: {distance: 6}}));
  const gate = useGateFlow();
  const [moving, setMoving] = useState(false);
  const move = useAction(({id, stage, reason}: {id: string; stage: string; reason?: string}) => post(`/api/use-cases/${id}/stage`, {stage, reason: reason ?? ''}), {silent: true});

  const onDragEnd = (e: DragEndEvent) => {
    const id = String(e.active.id);
    const stage = e.over ? String(e.over.id) : null;
    const row = rows.find((r) => r.id === id);
    if (!row || !stage || stage === row.stage || moving) return;
    setMoving(true);
    void gate
      .attempt({title: `Move ${row.name} to ${stage}`, run: (reason) => move.mutateAsync({id, stage, reason})})
      .finally(() => setMoving(false));
  };

  return (
    <>
      {gate.dialog}
      {!canMove && (
        <Text size="sm" c="dimmed" mb="xs">
          Only Managers can move use cases between stages.
        </Text>
      )}
      <DndContext sensors={sensors} onDragEnd={onDragEnd}>
        <ScrollArea type="auto">
          <Group align="flex-start" wrap="nowrap" gap="sm" pb="md">
            {stages.map((s) => (
              <Column key={s} stage={s} rows={rows.filter((r) => r.stage === s)} draggable={canMove} />
            ))}
          </Group>
        </ScrollArea>
      </DndContext>
    </>
  );
}
