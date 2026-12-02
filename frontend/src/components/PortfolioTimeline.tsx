import {Text} from '@mantine/core';
import {useNavigate} from 'react-router-dom';
import type {PortfolioRow} from '../types';
import {Chart, palette} from './Chart';
import {isoToday} from '../lib/format';
import {EmptyState} from './ui';

const color = {'On track': palette.teal, 'At risk': palette.amber, Blocked: palette.red} as const;

export function PortfolioTimeline({rows}: {rows: PortfolioRow[]}) {
  const navigate = useNavigate();
  const dated = rows.filter((r) => r.target_date).sort((a, b) => (a.target_date! < b.target_date! ? -1 : 1));
  const missing = rows.length - dated.length;
  if (dated.length === 0) return <EmptyState title="No target dates yet">Add target dates in the grid to see the timeline.</EmptyState>;

  const data = dated.map((r, i) => {
    const end = new Date(r.target_date!).getTime();
    const created = r.created_at ? new Date(r.created_at).getTime() : end - 30 * 86_400_000;
    return {value: [i, Math.min(created, end - 86_400_000), end, r.name], itemStyle: {color: color[r.health] ?? palette.gray}, id: r.id};
  });

  const option = {
    animation: false,
    grid: {left: 240, right: 30, top: 20, bottom: 40},
    tooltip: {
      formatter: (p: {data: {value: [number, number, number, string]}}) => {
        const [i, s, e, name] = p.data.value;
        return `${name}<br/>${dated[i].stage} · ${dated[i].health}<br/>${new Date(s).toISOString().slice(0, 10)} to ${new Date(e).toISOString().slice(0, 10)}`;
      },
    },
    xAxis: {type: 'time', splitLine: {lineStyle: {color: '#e6ecea'}}},
    yAxis: {type: 'category', inverse: true, data: dated.map((r) => `${r.name}`), axisLabel: {width: 220, overflow: 'truncate'}},
    series: [
      {
        type: 'custom',
        encode: {x: [1, 2], y: 0},
        data,
        renderItem: (_: unknown, api: any) => {
          const idx = api.value(0);
          const start = api.coord([api.value(1), idx]);
          const end = api.coord([api.value(2), idx]);
          const height = api.size([0, 1])[1] * 0.55;
          return {type: 'rect', shape: {x: start[0], y: start[1] - height / 2, width: Math.max(end[0] - start[0], 4), height, r: 3}, style: api.style()};
        },
        markLine: {silent: true, symbol: 'none', lineStyle: {color: palette.orange, type: 'dashed'}, label: {formatter: 'Today'}, data: [{xAxis: new Date(isoToday()).getTime()}]},
      },
    ],
  };
  return (
    <>
      <Chart option={option} height={Math.max(260, dated.length * 34 + 70)} onEvents={{click: (p: {data: {id: string}}) => navigate(`/use-cases/${p.data.id}`)}} />
      {missing > 0 && (
        <Text size="sm" c="dimmed">
          {missing} use case{missing > 1 ? 's have' : ' has'} no target date and {missing > 1 ? 'are' : 'is'} not shown.
        </Text>
      )}
    </>
  );
}
