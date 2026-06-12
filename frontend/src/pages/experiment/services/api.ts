import { authenticatedRequest } from "../../../services/authFetch"
import {
  Asset,
  Detection,
  Experiment,
  ExperimentPhase,
  PhaseKind,
  RouterInterface,
  TelemetryStatus,
  TrafficFlowState,
  WindowPoint,
} from "../types/experiment"

/* eslint-disable @typescript-eslint/no-explicit-any */

const toPhase = (p: any): ExperimentPhase => ({
  phaseId: p.phase_id,
  kind: p.kind,
  note: p.note,
  startedAt: new Date(p.started_at),
  endedAt: p.ended_at ? new Date(p.ended_at) : null,
})

const toExperiment = (e: any): Experiment => ({
  experimentId: e.experiment_id,
  name: e.name,
  status: e.status,
  routerInterfaces: e.router_interfaces,
  startedAt: new Date(e.started_at),
  finishedAt: e.finished_at ? new Date(e.finished_at) : null,
  phases: (e.phases ?? []).map(toPhase),
})

export const fetchInterfaces = async (): Promise<RouterInterface[]> => {
  const data = await authenticatedRequest("GET", "router/interfaces")
  return data.map((i: any) => ({
    id: i.id,
    name: i.name,
    type: i.type,
    running: i.running,
    disabled: i.disabled,
    comment: i.comment,
  }))
}

export const fetchTrafficFlow = async (): Promise<TrafficFlowState> => {
  const data = await authenticatedRequest("GET", "router/traffic-flow")
  return {
    enabled: data.enabled,
    interfaces: data.interfaces,
    targetHost: data.target_host,
    targetPort: data.target_port,
  }
}

export const setTrafficFlow = async (enabled: boolean,
  interfaces: string[],): Promise<TrafficFlowState> => {
  const data = await authenticatedRequest(
    "POST",
    "router/traffic-flow",
    JSON.stringify({ enabled, interfaces }),
  )
  return {
    enabled: data.enabled,
    interfaces: data.interfaces,
    targetHost: data.target_host,
    targetPort: data.target_port,
  }
}

export const fetchExperiments = async (): Promise<Experiment[]> => {
  const data = await authenticatedRequest("GET", "experiments")
  return data.map(toExperiment)
}

export const fetchExperiment = async (id: string): Promise<Experiment> => {
  const data = await authenticatedRequest("GET", `experiments/${id}`)
  return toExperiment(data)
}

export const createExperiment = async (
  name: string,
  interfaces: string[],
  enableRouterExport: boolean,
): Promise<Experiment> => {
  const data = await authenticatedRequest(
    "POST",
    "experiments",
    JSON.stringify({
      name,
      interfaces,
      enable_router_export: enableRouterExport,
    }),
  )
  return toExperiment(data)
}

export const startPhase = async (
  experimentId: string,
  kind: PhaseKind,
  note?: string,
): Promise<ExperimentPhase> => {
  const data = await authenticatedRequest(
    "POST",
    `experiments/${experimentId}/phases`,
    JSON.stringify({ kind, note: note ?? null }),
  )
  return toPhase(data)
}

export const finishExperiment = async (experimentId: string,
  disableRouterExport: boolean,): Promise<Experiment> => {
  const data = await authenticatedRequest(
    "POST",
    `experiments/${experimentId}/finish`,
    JSON.stringify({ disable_router_export: disableRouterExport }),
  )
  return toExperiment(data)
}

export const fetchWindows = async (windowS: number,
  from: Date,): Promise<WindowPoint[]> => {
  const params = new URLSearchParams({
    window: windowS.toString(),
    from: from.toISOString(),
  })
  const data = await authenticatedRequest("GET",
    `telemetry/windows?${params}`,)
  return data.map((w: any) => ({
    timestamp: w.timestamp,
    sourceKey: w.source_key,
    nFlows: w.n_flows,
    uniqueDstIps: w.unique_dst_ips,
    uniqueDstPorts: w.unique_dst_ports,
    entropyDstPort: w.entropy_dst_port,
    entropyDstIp: w.entropy_dst_ip,
    failedConnRatio: w.failed_conn_ratio,
    avgBytesPerFlow: w.avg_bytes_per_flow,
    totalBytes: w.total_bytes,
  }))
}

export const fetchDetections = async (from: Date): Promise<Detection[]> => {
  const params = new URLSearchParams({ from: from.toISOString() })
  const data = await authenticatedRequest("GET",
    `telemetry/detections?${params}`,)
  return data.map((d: any) => ({
    detectionId: d.detection_id,
    timestamp: d.timestamp,
    sourceKey: d.source_key,
    windowSizeS: d.window_size_s,
    finalScore: d.final_score,
    threshold: d.threshold,
    isAnomaly: d.is_anomaly,
    tierScores: d.tier_scores,
    modelVersion: d.model_version,
  }))
}

export const fetchStatus = async (): Promise<TelemetryStatus> => {
  const data = await authenticatedRequest("GET", "telemetry/status")
  return {
    flowsPerSec: data.flows_per_sec,
    windowsLastMin: data.windows_last_min,
    lastWindowAt: data.last_window_at ? new Date(data.last_window_at) : null,
    lastDetectionAt: data.last_detection_at
      ? new Date(data.last_detection_at)
      : null,
  }
}

export const fetchAssets = async (): Promise<Asset[]> => {
  const data = await authenticatedRequest("GET", "telemetry/assets")
  return data.map((a: any) => ({
    hostIp: a.host_ip,
    mac: a.mac,
    vendor: a.vendor,
    role: a.role,
    networkZone: a.network_zone,
    firstSeen: new Date(a.first_seen),
    lastSeen: new Date(a.last_seen),
  }))
}
