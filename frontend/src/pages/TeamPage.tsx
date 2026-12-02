import {Card, Stack, Table, Text, Title} from '@mantine/core';
import {useQuery} from '@tanstack/react-query';
import {api} from '../api';

export function TeamPage() {
  const {data} = useQuery({
    queryKey: ['team'],
    queryFn: () =>
      api<{budget: number; used: number; planned: number; balance: number; headroom: number; resources: {name: string; capacity_per_week: number}[]; entries: {resource_id: string; days: number; kind: string; week: string}[]}>('/api/team'),
  });
  if (!data) return <Text>Loading…</Text>;
  return (
    <Stack>
      <Title order={2}>Team & capacity</Title>
      <Card withBorder>
        <Text>
          Budget {data.budget} · Used {data.used} · Planned {data.planned} · Remaining {data.balance}
        </Text>
      </Card>
      <Table>
        <Table.Thead>
          <Table.Tr>
            <Table.Th>Resource</Table.Th>
            <Table.Th>Days / week</Table.Th>
          </Table.Tr>
        </Table.Thead>
        <Table.Tbody>
          {data.resources.map((r) => (
            <Table.Tr key={r.name}>
              <Table.Td>{r.name}</Table.Td>
              <Table.Td>{r.capacity_per_week}</Table.Td>
            </Table.Tr>
          ))}
        </Table.Tbody>
      </Table>
    </Stack>
  );
}