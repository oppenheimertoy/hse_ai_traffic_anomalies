export type RouterInterface = {
  id: string
  name: string
  type: string | null
  running: boolean
  disabled: boolean
  comment: string | null
}

export type TrafficFlowState = {
  enabled: boolean
  interfaces: string[]
  targetHost: string | null
  targetPort: number | null
}

export type ExperimentPhase = {
  phaseId: string
  kind: string
  note: string | null
  startedAt: Date
  endedAt: Date | null
}

export type Experiment = {
  experimentId: string
  name: string
  status: 'baseline' | 'attack' | 'done'
  routerInterfaces: string[]
  startedAt: Date
  finishedAt: Date | null
  phases: ExperimentPhase[]
}

export type WindowPoint = {
  timestamp: string
  sourceKey: string
  nFlows: number
  uniqueDstIps: number
  uniqueDstPorts: number
  entropyDstPort: number
  entropyDstIp: number
  failedConnRatio: number
  avgBytesPerFlow: number
  totalBytes: number
}

export type Detection = {
  detectionId: string
  timestamp: string
  sourceKey: string
  windowSizeS: number
  finalScore: number
  threshold: number
  isAnomaly: boolean
  tierScores: Record<string, number>
  modelVersion: string | null
}

export type TelemetryStatus = {
  flowsPerSec: number
  windowsLastMin: number
  lastWindowAt: Date | null
  lastDetectionAt: Date | null
}

export type Asset = {
  hostIp: string
  mac: string | null
  vendor: string | null
  role: string | null
  networkZone: string | null
  firstSeen: Date
  lastSeen: Date
}

export const PHASE_KINDS = [
  'portscan',
  'syn_flood',
  'udp_flood',
  'dns_tunnel',
  'beacon',
  'baseline',
  'other',
] as const

export type PhaseKind = typeof PHASE_KINDS[number]
