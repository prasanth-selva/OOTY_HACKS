import type { EChartsOption } from 'echarts';

export const CHART_COLORS = {
  ember: '#ff6b2c',
  amber: '#ffb020',
  forest: '#2f9e6e',
  cyan: '#38bdf8',
  slate: '#64748b',
  violet: '#a78bfa',
  red: '#ef4444',
  grid: '#1d232d',
  text: '#94a3b8',
  muted: '#64748b',
};

export function baseChartOption(): EChartsOption {
  return {
    backgroundColor: 'transparent',
    animationDuration: 350,
    textStyle: { color: CHART_COLORS.text, fontFamily: 'ui-monospace, monospace', fontSize: 11 },
    grid: { left: 48, right: 18, top: 28, bottom: 34, containLabel: false },
    tooltip: {
      trigger: 'axis',
      backgroundColor: '#12161c',
      borderColor: '#2a323f',
      textStyle: { color: '#e2e8f0', fontSize: 12 },
    },
    legend: {
      top: 0,
      right: 8,
      textStyle: { color: CHART_COLORS.text, fontSize: 11 },
      itemWidth: 10,
      itemHeight: 8,
    },
    xAxis: {
      type: 'category',
      axisLine: { lineStyle: { color: CHART_COLORS.grid } },
      axisTick: { show: false },
      axisLabel: { color: CHART_COLORS.text },
      splitLine: { show: false },
    },
    yAxis: {
      type: 'value',
      axisLine: { show: false },
      axisTick: { show: false },
      axisLabel: { color: CHART_COLORS.text },
      splitLine: { lineStyle: { color: CHART_COLORS.grid, type: 'dashed' } },
    },
  };
}
