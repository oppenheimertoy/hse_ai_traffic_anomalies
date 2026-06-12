import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query"
import {
  createExperiment,
  fetchExperiment,
  fetchExperiments,
  fetchInterfaces,
  fetchTrafficFlow,
  finishExperiment,
  setTrafficFlow,
  startPhase,
} from "../services/api"
import { PhaseKind } from "../types/experiment"

export const useRouterControl = () => {
  const client = useQueryClient()

  const interfaces = useQuery({
    queryKey: ['router-interfaces'],
    queryFn: fetchInterfaces,
    retry: false,
  })

  const trafficFlow = useQuery({
    queryKey: ['traffic-flow'],
    queryFn: fetchTrafficFlow,
    retry: false,
  })

  const update = useMutation({
    mutationFn: ({ enabled, names }: { enabled: boolean, names: string[] }) =>
      setTrafficFlow(enabled, names),
    onSuccess: () => client.invalidateQueries({ queryKey: ['traffic-flow'] }),
  })

  return {
    interfaces: interfaces.data,
    interfacesStatus: interfaces.status,
    trafficFlow: trafficFlow.data,
    trafficFlowStatus: trafficFlow.status,
    setTrafficFlow: update.mutate,
    updating: update.isPending,
  }
}

export const useExperiment = () => {
  const client = useQueryClient()

  const experiments = useQuery({
    queryKey: ['experiments'],
    queryFn: fetchExperiments,
    refetchInterval: 10000,
  })

  // активный эксперимент — последний незавершённый
  const active = experiments.data?.find(e => e.status !== 'done')

  const activeDetail = useQuery({
    queryKey: ['experiment', active?.experimentId],
    queryFn: () => fetchExperiment(active!.experimentId),
    enabled: active !== undefined,
    refetchInterval: 5000,
  })

  const invalidate = () => {
    client.invalidateQueries({ queryKey: ['experiments'] })
    client.invalidateQueries({ queryKey: ['experiment'] })
    client.invalidateQueries({ queryKey: ['traffic-flow'] })
  }

  const create = useMutation({
    mutationFn: ({ name, interfaces, enableExport }: {
      name: string
      interfaces: string[]
      enableExport: boolean
    }) => createExperiment(
name, interfaces, enableExport
),
    onSuccess: invalidate,
  })

  const phase = useMutation({
    mutationFn: ({ experimentId, kind, note }: {
      experimentId: string
      kind: PhaseKind
      note?: string
    }) => startPhase(
experimentId, kind, note
),
    onSuccess: invalidate,
  })

  const finish = useMutation({
    mutationFn: ({ experimentId, disableExport }: {
      experimentId: string
      disableExport: boolean
    }) => finishExperiment(experimentId, disableExport),
    onSuccess: invalidate,
  })

  return {
    experiments: experiments.data,
    experimentsStatus: experiments.status,
    active: activeDetail.data ?? active,
    create: create.mutate,
    creating: create.isPending,
    startPhase: phase.mutate,
    startingPhase: phase.isPending,
    finish: finish.mutate,
    finishing: finish.isPending,
    mutationError:
      create.error ?? phase.error ?? finish.error ?? undefined,
  }
}
