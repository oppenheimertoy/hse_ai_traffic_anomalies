import { useQuery } from "@tanstack/react-query"
import { useMemo, useState } from "react"
import {
  fetchAssets,
  fetchDetections,
  fetchStatus,
  fetchWindows,
} from "../services/api"

const REFETCH_MS = 5000

export const useTelemetry = () => {
  const [rangeHours, setRangeHours] = useState(1)
  const [windowS, setWindowS] = useState(60)

  // from пересчитывается раз в минуту, чтобы ключ запроса был стабильным
  const from = useMemo(() => {
    const t = new Date(Date.now() - rangeHours * 3600 * 1000)
    t.setSeconds(0, 0)
    return t
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [rangeHours, Math.floor(Date.now() / 60000)])

  const windows = useQuery({
    queryKey: ['telemetry-windows', windowS, from.toISOString()],
    queryFn: () => fetchWindows(windowS, from),
    refetchInterval: REFETCH_MS,
  })

  const detections = useQuery({
    queryKey: ['telemetry-detections', from.toISOString()],
    queryFn: () => fetchDetections(from),
    refetchInterval: REFETCH_MS,
  })

  const status = useQuery({
    queryKey: ['telemetry-status'],
    queryFn: fetchStatus,
    refetchInterval: REFETCH_MS,
  })

  const assets = useQuery({
    queryKey: ['telemetry-assets'],
    queryFn: fetchAssets,
    refetchInterval: 30000,
  })

  return {
    windows: windows.data,
    windowsStatus: windows.status,
    detections: detections.data,
    detectionsStatus: detections.status,
    status: status.data,
    assets: assets.data,
    rangeHours,
    setRangeHours,
    windowS,
    setWindowS,
  }
}
