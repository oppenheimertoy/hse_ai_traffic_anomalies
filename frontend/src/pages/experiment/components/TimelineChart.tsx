import { Box, Text } from "@chakra-ui/react"
import ReactECharts, { EChartsOption } from "echarts-for-react"
import { Detection, ExperimentPhase, WindowPoint } from "../types/experiment"

type TimelineChartProps = {
  windows: WindowPoint[] | undefined
  detections: Detection[] | undefined
  phases: ExperimentPhase[] | undefined
}

const PHASE_COLORS: Record<string, string> = {
  baseline: 'rgba(66, 153, 225, 0.10)',
  portscan: 'rgba(237, 137, 54, 0.18)',
  syn_flood: 'rgba(229, 62, 62, 0.18)',
  udp_flood: 'rgba(229, 62, 62, 0.14)',
  dns_tunnel: 'rgba(128, 90, 213, 0.18)',
  beacon: 'rgba(214, 158, 46, 0.18)',
  other: 'rgba(113, 128, 150, 0.18)',
}

export const TimelineChart: React.FC<TimelineChartProps> = ({
  windows,
  detections,
  phases,
}) => {
  // суммируем по всем source_key в точку на таймстемп
  const byTs = new Map<string, {
    nFlows: number
    uniqueDstPorts: number
    failedConnRatio: number
    n: number
  }>()
  for (const w of windows ?? []) {
    const cur = byTs.get(w.timestamp) ??
      { nFlows: 0, uniqueDstPorts: 0, failedConnRatio: 0, n: 0 }
    cur.nFlows += w.nFlows
    cur.uniqueDstPorts = Math.max(cur.uniqueDstPorts, w.uniqueDstPorts)
    cur.failedConnRatio = Math.max(cur.failedConnRatio, w.failedConnRatio)
    cur.n += 1
    byTs.set(w.timestamp, cur)
  }
  const points = [...byTs.entries()]
    .map(([ts, v]) => ({ ts, ...v }))
    .sort((a, b) => a.ts.localeCompare(b.ts))

  const markAreas = (phases ?? []).map(p => [
    {
      name: p.kind,
      xAxis: p.startedAt.getTime(),
      itemStyle: { color: PHASE_COLORS[p.kind] ?? PHASE_COLORS.other },
      label: { show: true, position: 'insideTop' },
    },
    { xAxis: p.endedAt !== null ? p.endedAt.getTime() : Date.now() },
  ])

  const option: EChartsOption = {
    animation: false,
    tooltip: { trigger: 'axis' },
    legend: { top: 0 },
    grid: { left: 50, right: 60, top: 30, bottom: 50 },
    xAxis: { type: 'time' },
    yAxis: [
      { type: 'value', name: 'flows / ports' },
      { type: 'value', name: 'score', min: 0, max: 1, position: 'right' },
    ],
    dataZoom: [{ type: 'inside' }, { type: 'slider', height: 18 }],
    series: [
      {
        name: 'n_flows',
        type: 'line',
        showSymbol: false,
        data: points.map(p => [p.ts, p.nFlows]),
        markArea: { silent: true, data: markAreas },
      },
      {
        name: 'unique_dst_ports',
        type: 'line',
        showSymbol: false,
        data: points.map(p => [p.ts, p.uniqueDstPorts]),
      },
      {
        name: 'failed_conn_ratio',
        type: 'line',
        yAxisIndex: 1,
        showSymbol: false,
        lineStyle: { type: 'dashed' },
        data: points.map(p => [p.ts, p.failedConnRatio]),
      },
      {
        name: 'detections',
        type: 'scatter',
        yAxisIndex: 1,
        symbolSize: (val: [string, number, boolean]) => val[2] ? 14 : 7,
        itemStyle: {
          // eslint-disable-next-line @typescript-eslint/no-explicit-any
          color: (p: any) => p.value[2] ? '#e53e3e' : '#a0aec0',
        },
        data: (detections ?? []).map(d => [
          d.timestamp,
          d.finalScore,
          d.isAnomaly,
        ]),
      },
    ],
  }

  return <Box
bg='white'
p='4'
borderRadius='xl'>
    <Text
fontWeight='bold'
mb='2'>
Трафик и детекции
</Text>

    <ReactECharts
      option={option}
      notMerge
      style={{ height: 380 }} />
  </Box>
}
