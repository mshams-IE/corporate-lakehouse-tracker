import ReactEChartsCore from 'echarts-for-react/lib/core';
import {BarChart, CustomChart, LineChart} from 'echarts/charts';
import {GridComponent, LegendComponent, MarkLineComponent, TooltipComponent} from 'echarts/components';
import * as echarts from 'echarts/core';
import {CanvasRenderer} from 'echarts/renderers';
import type {CSSProperties} from 'react';
import {brandRuntime} from '../theme/brand';

echarts.use([BarChart, LineChart, CustomChart, GridComponent, LegendComponent, MarkLineComponent, TooltipComponent, CanvasRenderer]);

/** Chart colours. `teal`, `deep` and `orange` follow the active brand (primary, deep primary, accent). */
export const palette = {
  get teal() {
    return brandRuntime.primary;
  },
  get deep() {
    return brandRuntime.deep;
  },
  get orange() {
    return brandRuntime.accent;
  },
  blue: '#007aa1',
  amber: '#c08b32',
  red: '#c0392b',
  gray: '#a8b7b2',
  ink: '#102f38',
};

export function Chart({option, height = 220, onEvents, style}: {option: Record<string, unknown>; height?: number; onEvents?: Record<string, (p: any) => void>; style?: CSSProperties}) {
  return <ReactEChartsCore echarts={echarts} option={option} style={{height, width: '100%', ...style}} onEvents={onEvents} notMerge lazyUpdate />;
}

export function Sparkline({values, color: colorProp}: {values: number[]; color?: string}) {
  const color = colorProp ?? palette.teal;
  return (
    <Chart
      height={36}
      option={{
        animation: false,
        grid: {left: 0, right: 0, top: 4, bottom: 4},
        xAxis: {type: 'category', show: false, data: values.map((_, i) => i)},
        yAxis: {type: 'value', show: false, scale: true},
        series: [{type: 'line', data: values, smooth: true, symbol: 'none', lineStyle: {color, width: 2}, areaStyle: {color, opacity: 0.12}}],
      }}
    />
  );
}
