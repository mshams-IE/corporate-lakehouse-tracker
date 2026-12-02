import {Accordion, Alert, Badge, Button, Checkbox, Group, Modal, Paper, ScrollArea, Select, Stack, Text, Textarea, TextInput} from '@mantine/core';
import {IconDownload, IconPlus, IconTrash} from '@tabler/icons-react';
import {useQuery} from '@tanstack/react-query';
import {useState} from 'react';
import {download, get, post} from '../api';
import {useAction} from '../lib/hooks';
import type {FillItem, FillPreview, FillSlot, ReportTemplate} from '../types';
import {CitedText, ModeTag} from './ui';

export interface Edit {
  include: boolean;
  text: string | null;
  rows: string[][] | null;
  sources: string[];
}

type Edits = Record<string, Edit>;

const toEdits = (items: FillItem[]): Edits => Object.fromEntries(items.map((i) => [i.slot, {include: true, text: i.text, rows: i.rows, sources: i.sources}]));
const fromEdits = (edits: Edits): FillItem[] => Object.entries(edits).filter(([, e]) => e.include).map(([slot, e]) => ({slot, text: e.rows ? null : e.text ?? '', rows: e.rows, sources: e.sources}));

export function buildPayload(templateId: string, edits: Edits, repeat: {slide: number; cases: {use_case_id: string; name: string; edits: Edits}[]}[]) {
  return {
    template_id: templateId,
    items: fromEdits(edits),
    repeat: repeat.map((r) => ({slide: r.slide, cases: r.cases.map((c) => ({use_case_id: c.use_case_id, items: fromEdits(c.edits)}))})),
  };
}

function SlotEditor({slot, edit, onChange}: {slot: FillSlot; edit: Edit; onChange: (e: Edit) => void}) {
  const rows = edit.rows;
  return (
    <Paper withBorder p="sm" data-testid="fill-slot">
      <Group justify="space-between" align="flex-start" wrap="nowrap" mb={6}>
        <div style={{minWidth: 0}}>
          <Text size="sm" fw={600}>
            {slot.where}
            {slot.label ? `: ${slot.label}` : ''}
          </Text>
          <Text size="xs" c="dimmed" lineClamp={2}>
            Now: {slot.current || 'empty'}
          </Text>
        </div>
        <Checkbox size="xs" label="Use" checked={edit.include} onChange={(e) => onChange({...edit, include: e.currentTarget.checked})} aria-label={`Use proposal for ${slot.where}`} />
      </Group>
      {rows ? (
        <Stack gap={4}>
          <Text size="xs" c="dimmed">
            Columns: {slot.header?.join(' | ')}
          </Text>
          <ScrollArea.Autosize mah={260}>
            <Stack gap={4}>
              {rows.map((row, r) => (
                <Group key={r} gap={4} wrap="nowrap">
                  {row.map((cell, c) => (
                    <TextInput
                      key={c}
                      size="xs"
                      style={{flex: 1}}
                      value={cell}
                      aria-label={`Row ${r + 1}, ${slot.header?.[c] ?? `column ${c + 1}`}`}
                      disabled={!edit.include}
                      onChange={(e) => onChange({...edit, rows: rows.map((rr, i) => (i === r ? rr.map((v, j) => (j === c ? e.currentTarget.value : v)) : rr))})}
                    />
                  ))}
                  <Button size="compact-xs" variant="subtle" color="red" aria-label={`Remove row ${r + 1}`} disabled={!edit.include} onClick={() => onChange({...edit, rows: rows.filter((_, i) => i !== r)})}>
                    <IconTrash size={14} />
                  </Button>
                </Group>
              ))}
            </Stack>
          </ScrollArea.Autosize>
          <Button size="compact-xs" variant="subtle" leftSection={<IconPlus size={12} />} disabled={!edit.include} onClick={() => onChange({...edit, rows: [...rows, (slot.header ?? ['']).map(() => '')]})} style={{alignSelf: 'flex-start'}}>
            Add row
          </Button>
        </Stack>
      ) : (
        <Textarea autosize minRows={slot.kind === 'cell' ? 1 : 2} maxRows={10} value={edit.text ?? ''} disabled={!edit.include} aria-label={`Proposed text for ${slot.where}`} onChange={(e) => onChange({...edit, text: e.currentTarget.value})} />
      )}
      {edit.sources.length > 0 && (
        <Text size="xs" c="dimmed" mt={4} component="div">
          Sources: <CitedText text={edit.sources.filter((s) => /^[a-z_]+\/[\w-]+$/.test(s)).map((s) => `{${s}}`).join(' ')} /> {edit.sources.filter((s) => !/\//.test(s)).map((s) => <Badge key={s} size="xs" variant="outline">{s}</Badge>)}
        </Text>
      )}
    </Paper>
  );
}

export function TemplateFillDialog({report, opened, onClose}: {report: {id: string; name: string; scope: string}; opened: boolean; onClose: () => void}) {
  const templates = useQuery({queryKey: ['report-templates'], queryFn: () => get<ReportTemplate[]>('/api/report-templates'), enabled: opened});
  const [templateId, setTemplateId] = useState<string | null>(null);
  const [plan, setPlan] = useState<FillPreview | null>(null);
  const [edits, setEdits] = useState<Edits>({});
  const [repeat, setRepeat] = useState<{slide: number; cases: {use_case_id: string; name: string; edits: Edits}[]}[]>([]);

  const reset = () => {
    setPlan(null);
    setEdits({});
    setRepeat([]);
  };
  const preview = useAction(() => post<FillPreview>(`/api/reports/${report.id}/fill/preview`, {template_id: templateId}), {
    silent: false,
    onDone: (p) => {
      setPlan(p);
      setEdits(toEdits(p.items));
      setRepeat(p.repeat.map((r) => ({slide: r.slide, cases: r.cases.map((c) => ({use_case_id: c.use_case_id, name: c.name, edits: toEdits(c.items)}))})));
    },
  });
  const template = templates.data?.find((t) => t.id === templateId);
  const fill = useAction(() => download(`/api/reports/${report.id}/fill`, {method: 'POST', json: buildPayload(templateId!, edits, repeat), filename: `${report.name}-filled.${template?.kind ?? 'pptx'}`}), {ok: 'Filled file downloaded'});

  const repeatSlides = new Set(repeat.map((r) => r.slide));
  const groups = new Map<string, FillSlot[]>();
  plan?.slots.forEach((s) => {
    const key = s.where.split(',')[0];
    groups.set(key, [...(groups.get(key) ?? []), s]);
  });
  const proposed = Object.values(edits).filter((e) => e.include).length;

  const close = () => {
    reset();
    onClose();
  };

  return (
    <Modal opened={opened} onClose={close} title="Export using a template" size="xl">
      <Stack>
        {templates.data && templates.data.length === 0 && <Alert color="yellow">The template library is empty. A Manager can upload a PowerPoint or Excel template on the Reports page.</Alert>}
        <Group align="flex-end">
          <Select
            label="Template"
            style={{flex: 1}}
            placeholder="Choose a template"
            data={(templates.data ?? []).map((t) => ({value: t.id, label: `${t.name} (${t.kind === 'pptx' ? 'PowerPoint' : 'Excel'})`}))}
            value={templateId}
            onChange={(v) => {
              setTemplateId(v);
              reset();
            }}
          />
          <Button disabled={!templateId} loading={preview.isPending} onClick={() => preview.mutate(undefined)}>
            {plan ? 'Propose again' : 'Propose content'}
          </Button>
        </Group>
        {plan && (
          <>
            <Group gap="xs">
              <ModeTag mode={plan.mode} />
              <Text size="xs" c="dimmed">
                {proposed} of {plan.slots.length} places will be filled. Everything below is a proposal: edit it, untick what you do not want, then download.
              </Text>
            </Group>
            {plan.note && <Alert color="yellow">{plan.note}</Alert>}
            {repeat.length > 0 && (
              <Alert color="blue" title="Repeated slides">
                {repeat.map((r) => `Slide ${r.slide}`).join(', ')} will be repeated once per use case, each filled from that use case.
              </Alert>
            )}
            <ScrollArea.Autosize mah={460}>
              <Accordion multiple defaultValue={[...groups.keys()].filter((k) => [...groups.get(k)!].some((s) => edits[s.id]))} variant="separated">
                {[...groups.entries()].map(([group, slots]) => {
                  const shown = slots.filter((s) => edits[s.id] && !(s.slide && repeatSlides.has(s.slide)));
                  const repeated = slots.some((s) => s.slide && repeatSlides.has(s.slide));
                  return (
                    <Accordion.Item key={group} value={group}>
                      <Accordion.Control>
                        {group} <Text span size="xs" c="dimmed">{repeated ? '(repeats per use case)' : `${shown.length} of ${slots.length} filled`}</Text>
                      </Accordion.Control>
                      <Accordion.Panel>
                        <Stack gap="xs">
                          {shown.map((s) => (
                            <SlotEditor key={s.id} slot={s} edit={edits[s.id]} onChange={(e) => setEdits({...edits, [s.id]: e})} />
                          ))}
                          {repeated &&
                            repeat
                              .filter((r) => slots.some((s) => s.slide === r.slide))
                              .map((r) => (
                                <Stack key={r.slide} gap="xs">
                                  {r.cases.map((c, ci) => (
                                    <Paper key={c.use_case_id} withBorder p="xs">
                                      <Text size="sm" fw={600} mb={4}>
                                        {c.name}
                                      </Text>
                                      <Stack gap="xs">
                                        {slots
                                          .filter((s) => c.edits[s.id])
                                          .map((s) => (
                                            <SlotEditor
                                              key={s.id}
                                              slot={s}
                                              edit={c.edits[s.id]}
                                              onChange={(e) => setRepeat(repeat.map((rr) => (rr.slide !== r.slide ? rr : {...rr, cases: rr.cases.map((cc, i) => (i === ci ? {...cc, edits: {...cc.edits, [s.id]: e}} : cc))})))}
                                            />
                                          ))}
                                      </Stack>
                                    </Paper>
                                  ))}
                                </Stack>
                              ))}
                          {!repeated && shown.length === 0 && <Text size="sm" c="dimmed">Nothing proposed here. The original content stays as it is.</Text>}
                        </Stack>
                      </Accordion.Panel>
                    </Accordion.Item>
                  );
                })}
              </Accordion>
            </ScrollArea.Autosize>
          </>
        )}
        <Group justify="flex-end">
          <Button variant="default" onClick={close}>
            Close
          </Button>
          <Button leftSection={<IconDownload size={16} />} disabled={!plan || (proposed === 0 && repeat.length === 0)} loading={fill.isPending} onClick={() => fill.mutate(undefined)}>
            Download filled file
          </Button>
        </Group>
      </Stack>
    </Modal>
  );
}
