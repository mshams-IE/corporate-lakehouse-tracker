import {Alert, Badge, Button, Divider, Group, Menu, Paper, ScrollArea, Select, Stack, Text, Textarea, TextInput, Title} from '@mantine/core';
import {IconDownload} from '@tabler/icons-react';
import {addEdge, Background, Controls, MiniMap, ReactFlow, useEdgesState, useNodesState, type Connection, type Edge, type EdgeChange, type Node, type NodeChange} from '@xyflow/react';
import {useQuery} from '@tanstack/react-query';
import {useCallback, useMemo, useState} from 'react';
import {download, get, post, put} from '../api';
import {useAction} from '../lib/hooks';
import {fmtDateTime} from '../lib/format';
import type {ArchEdge, ArchNode, Architecture, ArchitectureData} from '../types';
import {ErrorBox, Loading, ModeTag} from './ui';

const STATUSES = ['Confirmed', 'To confirm', 'Planned'];
const STATUS_STYLE: Record<string, {background: string; border: string}> = {
  Confirmed: {background: '#ddf1e8', border: '1.5px solid #6ea898'},
  'To confirm': {background: '#ffffff', border: '1.5px solid #c08b32'},
  Planned: {background: '#eef4fb', border: '1.5px dashed #5a8fc0'},
};

function layout(nodes: ArchNode[], groups: {id: string}[]): Node[] {
  const counts = new Map<string, number>();
  return nodes.map((n) => {
    const col = Math.max(0, groups.findIndex((g) => g.id === n.group));
    const row = counts.get(n.group) ?? 0;
    counts.set(n.group, row + 1);
    return {
      id: n.id,
      position: {x: n.x ?? 40 + col * 240, y: n.y ?? 60 + row * 90},
      data: {label: `${n.name}\n${n.status}`, raw: n},
      style: {width: 190, whiteSpace: 'pre-line', textAlign: 'left', fontSize: 12, borderRadius: 6, ...STATUS_STYLE[n.status]},
    } as Node;
  });
}

function toEdges(edges: ArchEdge[]): Edge[] {
  return edges.map((e) => ({id: e.id || `${e.from}->${e.to}`, source: e.from, target: e.to, label: e.label, animated: false, style: {stroke: '#548f83'}}));
}

export default function ArchitectureEditor({caseId, caseName, editable, canApprove}: {caseId: string; caseName: string; editable: boolean; canApprove: boolean}) {
  const query = useQuery({queryKey: ['architecture', caseId], queryFn: () => get<ArchitectureData>(`/api/architecture/${caseId}`)});
  if (query.isLoading) return <Loading />;
  if (query.error || !query.data) return <ErrorBox error={query.error} />;
  return <Editor key={`${caseId}-${query.data.version}`} caseId={caseId} caseName={caseName} data={query.data} editable={editable} canApprove={canApprove} />;
}

function Editor({caseId, caseName, data, editable, canApprove}: {caseId: string; caseName: string; data: ArchitectureData; editable: boolean; canApprove: boolean}) {
  const groups = data.blueprint.groups ?? [];
  const arch = data.architecture;
  const [nodes, setNodes, onNodesChange] = useNodesState<Node>(layout(arch.nodes, groups));
  const [edges, setEdges, onEdgesChange] = useEdgesState<Edge>(toEdges(arch.edges));
  const [selected, setSelected] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [custom, setCustom] = useState('');
  const [mode, setMode] = useState('');
  const [note, setNote] = useState('');

  const selectedNode = nodes.find((n) => n.id === selected);
  const raw = selectedNode?.data.raw as ArchNode | undefined;

  const current = useMemo<Architecture>(
    () => ({
      ...arch,
      nodes: nodes.map((n) => ({...(n.data.raw as ArchNode), x: Math.round(n.position.x), y: Math.round(n.position.y)})),
      edges: edges.map((e) => ({id: e.id, from: e.source, to: e.target, label: typeof e.label === 'string' ? e.label : ''})),
    }),
    [arch, nodes, edges],
  );

  const save = useAction(() => put(`/api/architecture/${caseId}`, {architecture: current, version: data.version}), {ok: 'Architecture saved', onDone: () => setDirty(false)});
  const approve = useAction(() => post(`/api/architecture/${caseId}/approve`, {note}), {ok: 'Approved'});
  const generate = useAction(() => post<{nodes: ArchNode[]; edges: ArchEdge[]; mode: string}>(`/api/architecture/${caseId}/generate`), {
    ok: 'Components proposed. Review and save.',
    onDone: (r) => {
      setNodes(layout(r.nodes, groups));
      setEdges(toEdges(r.edges));
      setMode(r.mode);
      setDirty(true);
    },
  });

  const mark = useCallback(() => setDirty(true), []);
  const updateNode = (patch: Partial<ArchNode>) => {
    if (!selectedNode) return;
    const next = {...(selectedNode.data.raw as ArchNode), ...patch};
    setNodes((ns) => ns.map((n) => (n.id === selectedNode.id ? {...n, data: {label: `${next.name}\n${next.status}`, raw: next}, style: {...n.style, ...STATUS_STYLE[next.status]}} : n)));
    mark();
  };
  const addNode = (name: string, group: string) => {
    const id = `n${Date.now().toString(36)}${Math.random().toString(36).slice(2, 5)}`;
    const next: ArchNode = {id, name, group, status: 'To confirm'};
    const same = nodes.filter((n) => (n.data.raw as ArchNode).group === group).length;
    const col = Math.max(0, groups.findIndex((g) => g.id === group));
    setNodes((ns) => [...ns, ...layout([{...next, x: 40 + col * 240, y: 60 + same * 90}], groups)]);
    mark();
  };
  const removeSelected = () => {
    if (!selected) return;
    setNodes((ns) => ns.filter((n) => n.id !== selected));
    setEdges((es) => es.filter((e) => e.source !== selected && e.target !== selected));
    setSelected(null);
    mark();
  };
  const onConnect = useCallback((c: Connection) => {
    setEdges((es) => addEdge({...c, style: {stroke: '#548f83'}}, es));
    mark();
  }, [setEdges, mark]);

  const groupItems = (g: {items?: unknown[]}) => (g.items ?? []).map((i) => (typeof i === 'string' ? i : String((i as {name?: string}).name ?? ''))).filter(Boolean);
  const slug = caseName.replace(/[^a-z0-9]+/gi, '-').toLowerCase();

  return (
    <Stack>
      <Group justify="space-between">
        <Group gap="xs">
          <Title order={5}>Architecture</Title>
          <Badge color={arch.status === 'Approved' ? 'teal' : 'gray'}>{arch.status} · rev {arch.rev}</Badge>
          {mode && <ModeTag mode={mode} />}
          {dirty && <Badge color="yellow">Unsaved changes</Badge>}
        </Group>
        <Group gap="xs">
          <Menu>
            <Menu.Target>
              <Button variant="default" leftSection={<IconDownload size={16} />}>
                Export
              </Button>
            </Menu.Target>
            <Menu.Dropdown>
              <Menu.Item onClick={() => void download(`/api/architecture/${caseId}/export/svg`, {filename: `${slug}.svg`})}>SVG image</Menu.Item>
              <Menu.Item onClick={() => void download(`/api/architecture/${caseId}/export/drawio`, {filename: `${slug}.drawio`})}>draw.io diagram</Menu.Item>
              <Menu.Item onClick={() => void download(`/api/architecture/${caseId}/export/pptx`, {filename: `${slug}.pptx`})}>PowerPoint slide</Menu.Item>
            </Menu.Dropdown>
          </Menu>
          {editable && (
            <Button variant="light" loading={generate.isPending} onClick={() => generate.mutate(undefined)}>
              Propose from blueprint
            </Button>
          )}
          {editable && (
            <Button disabled={!dirty} loading={save.isPending} onClick={() => save.mutate(undefined)}>
              Save
            </Button>
          )}
        </Group>
      </Group>
      {arch.nodes.length === 0 && nodes.length === 0 && <Alert color="gray">No architecture yet. Add components from the reference blueprint, or propose a starting point.</Alert>}
      <Group align="stretch" wrap="nowrap" gap="md">
        {editable && (
          <Paper withBorder p="xs" w={220} style={{flexShrink: 0}}>
            <Text fw={600} size="sm" mb={4}>
              Reference components
            </Text>
            <ScrollArea h={460}>
              <Stack gap={8}>
                {groups.map((g) => (
                  <div key={g.id}>
                    <Text size="xs" c="dimmed" tt="uppercase" fw={700}>
                      {g.name}
                    </Text>
                    {groupItems(g).map((item) => (
                      <Button key={item} size="compact-xs" variant="subtle" justify="flex-start" fullWidth onClick={() => addNode(item, g.id)}>
                        + {item}
                      </Button>
                    ))}
                  </div>
                ))}
              </Stack>
            </ScrollArea>
            <Divider my="xs" />
            <Group gap={4} wrap="nowrap">
              <TextInput size="xs" placeholder="Custom component" value={custom} onChange={(e) => setCustom(e.currentTarget.value)} />
              <Button size="compact-sm" disabled={!custom.trim() || groups.length === 0} onClick={() => { addNode(custom.trim(), groups[0].id); setCustom(''); }}>
                Add
              </Button>
            </Group>
          </Paper>
        )}
        <Paper withBorder style={{flex: 1, height: 520}}>
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={(c) => { onNodesChange(c); if (editable && Array.from(c as Iterable<NodeChange>).some((x) => x.type === 'position' || x.type === 'remove')) mark(); }}
            onEdgesChange={(c) => { onEdgesChange(c); if (editable && Array.from(c as Iterable<EdgeChange>).some((x) => x.type === 'remove')) mark(); }}
            onConnect={editable ? onConnect : undefined}
            onNodeClick={(_, n) => setSelected(n.id)}
            onPaneClick={() => setSelected(null)}
            nodesDraggable={editable}
            nodesConnectable={editable}
            elementsSelectable
            deleteKeyCode={editable ? ['Backspace', 'Delete'] : null}
            fitView
          >
            <Background />
            <Controls showInteractive={false} />
            <MiniMap pannable zoomable />
          </ReactFlow>
        </Paper>
        <Paper withBorder p="sm" w={230} style={{flexShrink: 0}}>
          {raw ? (
            <Stack gap="xs">
              <Text fw={600} size="sm">
                Component
              </Text>
              <TextInput size="xs" label="Name" value={raw.name} readOnly={!editable} onChange={(e) => updateNode({name: e.currentTarget.value})} />
              <Select size="xs" label="Group" data={groups.map((g) => ({value: g.id, label: g.name}))} value={raw.group} readOnly={!editable} allowDeselect={false} onChange={(v) => v && updateNode({group: v})} />
              <Select size="xs" label="Status" data={STATUSES} value={raw.status} readOnly={!editable} allowDeselect={false} onChange={(v) => v && updateNode({status: v})} />
              <Textarea size="xs" label="Note" autosize minRows={2} value={raw.note ?? ''} readOnly={!editable} onChange={(e) => updateNode({note: e.currentTarget.value})} />
              {editable && (
                <Button size="compact-sm" color="red" variant="light" onClick={removeSelected}>
                  Remove component
                </Button>
              )}
            </Stack>
          ) : (
            <Text size="sm" c="dimmed">
              Select a component to edit it. Drag between components to connect them. Press Delete to remove a selected line.
            </Text>
          )}
        </Paper>
      </Group>
      <Group justify="space-between" align="flex-start">
        <Stack gap={4}>
          <Text fw={600} size="sm">
            Approved revisions
          </Text>
          {data.revisions.length === 0 && (
            <Text size="sm" c="dimmed">
              None yet.
            </Text>
          )}
          {data.revisions.map((r) => (
            <Text key={r.rev} size="sm">
              Rev {r.rev} approved by {r.by} on {fmtDateTime(r.at)} {r.note && `· ${r.note}`}
            </Text>
          ))}
        </Stack>
        {canApprove && (
          <Group align="flex-end" gap="xs">
            <TextInput size="xs" label="Approval note" value={note} onChange={(e) => setNote(e.currentTarget.value)} />
            <Button disabled={dirty || arch.status === 'Approved' || nodes.length === 0} loading={approve.isPending} onClick={() => approve.mutate(undefined)}>
              Approve revision
            </Button>
          </Group>
        )}
      </Group>
    </Stack>
  );
}
