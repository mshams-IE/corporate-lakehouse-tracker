import {Alert, Badge, Button, FileButton, Group, Modal, ScrollArea, Select, Stack, Stepper, Table, Text} from '@mantine/core';
import {useState} from 'react';
import {post, upload} from '../api';
import {describeValue} from '../lib/format';
import {useAction} from '../lib/hooks';
import type {ImportPlan, ImportUpload} from '../types';
import {ModeTag} from './ui';

const VALUE_FIELDS = ['stage', 'priority', 'health'] as const;
const CANONICAL: Record<string, string[]> = {priority: ['High', 'Medium', 'Low'], health: ['On track', 'At risk', 'Blocked']};

export function ImportWizard({opened, onClose}: {opened: boolean; onClose: () => void}) {
  const [step, setStep] = useState(0);
  const [up, setUp] = useState<ImportUpload | null>(null);
  const [mapping, setMapping] = useState<Record<string, string>>({});
  const [valueMaps, setValueMaps] = useState<Record<string, Record<string, string>>>({});
  const [plan, setPlan] = useState<ImportPlan | null>(null);
  const [result, setResult] = useState<string>('');

  const reset = () => {
    setStep(0);
    setUp(null);
    setMapping({});
    setValueMaps({});
    setPlan(null);
    setResult('');
  };
  const close = () => {
    reset();
    onClose();
  };

  const parse = useAction((file: File) => upload<ImportUpload>('/api/import/excel/upload', file), {
    onDone: (r) => {
      setUp(r);
      setMapping(r.mapping);
      setValueMaps(r.value_maps);
      setStep(1);
    },
  });
  const body = () => ({mapping: Object.fromEntries(Object.entries(mapping).filter(([, v]) => v)), value_maps: valueMaps, rows: up?.rows ?? []});
  const preview = useAction(() => post<ImportPlan>('/api/import/excel/preview', body()), {onDone: (r) => { setPlan(r); setStep(2); }});
  const commit = useAction(() => post<{applied: number; summary: ImportPlan['summary']}>('/api/import/excel/commit', body()), {
    onDone: (r) => {
      setResult(`${r.summary.create} created, ${r.summary.update} updated, ${r.summary.unchanged} unchanged, ${r.summary.invalid} skipped.`);
      setStep(3);
    },
  });

  const headerOptions = up ? Object.entries(up.targets).map(([value, label]) => ({value, label})) : [];
  const distinctFor = (field: string) => {
    if (!up) return [];
    const header = Object.entries(mapping).find(([, f]) => f === field)?.[0];
    return header ? [...new Set(up.rows.map((r) => (r[header] ?? '').trim()).filter(Boolean))].slice(0, 30) : [];
  };

  return (
    <Modal opened={opened} onClose={close} title="Import from Excel or CSV" size="xl">
      <Stepper active={step} size="sm" mb="md">
        <Stepper.Step label="File" />
        <Stepper.Step label="Match columns" />
        <Stepper.Step label="Check" />
        <Stepper.Step label="Done" />
      </Stepper>
      {step === 0 && (
        <Stack>
          <Text size="sm" c="dimmed">
            Upload your tracking spreadsheet (.xlsx or .csv, first sheet, one row per use case, up to 2000 rows). Existing use cases are matched by ID or name and updated; nothing is saved until you confirm.
          </Text>
          <FileButton accept=".xlsx,.csv" onChange={(f) => f && parse.mutate(f)}>
            {(props) => (
              <Button loading={parse.isPending} {...props}>
                Choose file
              </Button>
            )}
          </FileButton>
        </Stack>
      )}
      {step === 1 && up && (
        <Stack>
          <Group gap="xs">
            <Text size="sm">{up.row_count} rows found.</Text>
            <ModeTag mode={up.mode} />
          </Group>
          {up.note && <Alert color="yellow">{up.note}</Alert>}
          <ScrollArea h={300}>
            <Table withRowBorders>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Column in your file</Table.Th>
                  <Table.Th>Example</Table.Th>
                  <Table.Th>Maps to</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {up.headers.map((h) => (
                  <Table.Tr key={h}>
                    <Table.Td>{h}</Table.Td>
                    <Table.Td>
                      <Text size="xs" c="dimmed" lineClamp={1} maw={220}>
                        {up.sample[0]?.[h]}
                      </Text>
                    </Table.Td>
                    <Table.Td>
                      <Select size="xs" clearable placeholder="Ignore" data={headerOptions} value={mapping[h] ?? null} onChange={(v) => setMapping((m) => ({...m, [h]: v ?? ''}))} />
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
          {VALUE_FIELDS.map((field) => {
            const values = distinctFor(field);
            if (!values.length) return null;
            const allowed = field === 'stage' ? up.stages : CANONICAL[field];
            return (
              <Stack key={field} gap={4}>
                <Text size="sm" fw={600} tt="capitalize">
                  {field} values
                </Text>
                <Group gap="sm">
                  {values.map((v) => (
                    <Group key={v} gap={4}>
                      <Badge variant="outline" color="gray">
                        {v}
                      </Badge>
                      <Text size="xs">→</Text>
                      <Select size="xs" w={130} placeholder="Auto" clearable data={allowed} value={valueMaps[field]?.[v] ?? null} onChange={(c) => setValueMaps((m) => ({...m, [field]: {...(m[field] ?? {}), ...(c ? {[v]: c} : {})}}))} />
                    </Group>
                  ))}
                </Group>
              </Stack>
            );
          })}
          <Group justify="space-between">
            <Button variant="default" onClick={reset}>
              Back
            </Button>
            <Button disabled={!Object.values(mapping).includes('name') && !Object.values(mapping).includes('id')} loading={preview.isPending} onClick={() => preview.mutate(undefined)}>
              Check the data
            </Button>
          </Group>
        </Stack>
      )}
      {step === 2 && plan && (
        <Stack>
          <Group gap="xs">
            <Badge color="teal">{plan.summary.create} to create</Badge>
            <Badge color="blue">{plan.summary.update} to update</Badge>
            <Badge color="gray">{plan.summary.unchanged} unchanged</Badge>
            <Badge color={plan.summary.invalid ? 'red' : 'gray'}>{plan.summary.invalid} with problems</Badge>
          </Group>
          {plan.summary.invalid > 0 && <Alert color="yellow">Rows with problems are skipped. Fix them in the file and import again, or continue with the valid rows.</Alert>}
          <ScrollArea h={340}>
            <Table withRowBorders stickyHeader>
              <Table.Thead>
                <Table.Tr>
                  <Table.Th>Row</Table.Th>
                  <Table.Th>Name</Table.Th>
                  <Table.Th>Result</Table.Th>
                  <Table.Th>Details</Table.Th>
                </Table.Tr>
              </Table.Thead>
              <Table.Tbody>
                {plan.rows.slice(0, 200).map((r) => (
                  <Table.Tr key={r.row}>
                    <Table.Td>{r.row}</Table.Td>
                    <Table.Td>{r.values.name ?? r.match_name}</Table.Td>
                    <Table.Td>
                      <Badge color={r.errors.length ? 'red' : r.action === 'create' ? 'teal' : r.action === 'update' ? 'blue' : 'gray'} variant="light">
                        {r.errors.length ? 'Problem' : r.action}
                      </Badge>
                    </Table.Td>
                    <Table.Td>
                      {r.errors.map((e) => (
                        <Text key={e} size="xs" c="red">
                          {e}
                        </Text>
                      ))}
                      {!r.errors.length &&
                        r.diffs?.map((d) => (
                          <Text key={d.field} size="xs" c="dimmed">
                            {d.field}: {describeValue(d.before)} → {describeValue(d.after)}
                          </Text>
                        ))}
                    </Table.Td>
                  </Table.Tr>
                ))}
              </Table.Tbody>
            </Table>
          </ScrollArea>
          <Group justify="space-between">
            <Button variant="default" onClick={() => setStep(1)}>
              Back
            </Button>
            <Button disabled={plan.summary.create + plan.summary.update === 0} loading={commit.isPending} onClick={() => commit.mutate(undefined)}>
              Import {plan.summary.create + plan.summary.update} rows
            </Button>
          </Group>
        </Stack>
      )}
      {step === 3 && (
        <Stack>
          <Alert color="teal" title="Import complete">
            {result}
          </Alert>
          <Group justify="flex-end">
            <Button onClick={close}>Close</Button>
          </Group>
        </Stack>
      )}
    </Modal>
  );
}
