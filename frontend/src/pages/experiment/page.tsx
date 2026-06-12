import { Box, Grid, GridItem, HStack, VStack } from "@chakra-ui/react"
import { useEffect, useState } from "react"
import { AssetsList } from "./components/AssetsList"
import { DetectionsFeed } from "./components/DetectionsFeed"
import { RouterControl } from "./components/RouterControl"
import { SessionControls } from "./components/SessionControls"
import { StatusBar } from "./components/StatusBar"
import { TimelineChart } from "./components/TimelineChart"
import { useExperiment, useRouterControl } from "./hooks/useExperiment"
import { useTelemetry } from "./hooks/useTelemetry"

export const Page: React.FC = () => {
  const router = useRouterControl()
  const exp = useExperiment()
  const telemetry = useTelemetry()

  const [selected, setSelected] = useState<string[]>([])

  // подхватываем текущее состояние traffic-flow роутера
  useEffect(() => {
    if (router.trafficFlow !== undefined && selected.length === 0) {
      setSelected(router.trafficFlow.interfaces)
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [router.trafficFlow])

  const toggleInterface = (name: string) =>
    setSelected(prev => prev.includes(name)
      ? prev.filter(i => i !== name)
      : [...prev, name])

  return <Box
    bg='gray.100'
    borderRadius='xl'
    marginTop='4'
    p='4'>
    <VStack
align='stretch'
gap='4'>
      <StatusBar status={telemetry.status} />

      <HStack
align='stretch'
gap='4'>
        <Box flex='1'>
          <RouterControl
            interfaces={router.interfaces}
            interfacesStatus={router.interfacesStatus}
            trafficFlow={router.trafficFlow}
            selected={selected}
            onToggleInterface={toggleInterface}
            onSetTrafficFlow={(enabled) =>
              router.setTrafficFlow({ enabled, names: selected })}
            updating={router.updating} />
        </Box>

        <Box flex='2'>
          <SessionControls
            active={exp.active}
            selectedInterfaces={selected}
            onCreate={(name, enableExport) => exp.create({
              name,
              interfaces: selected,
              enableExport,
            })}
            creating={exp.creating}
            onStartPhase={(kind, note) => exp.active !== undefined &&
              exp.startPhase({
                experimentId: exp.active.experimentId,
                kind,
                note,
              })}
            startingPhase={exp.startingPhase}
            onFinish={(disableExport) => exp.active !== undefined &&
              exp.finish({
                experimentId: exp.active.experimentId,
                disableExport,
              })}
            finishing={exp.finishing}
            error={exp.mutationError ?? undefined} />
        </Box>
      </HStack>

      <TimelineChart
        windows={telemetry.windows}
        detections={telemetry.detections}
        phases={exp.active?.phases} />

      <Grid
templateColumns='2fr 1fr'
gap='4'>
        <GridItem>
          <DetectionsFeed detections={telemetry.detections} />
        </GridItem>

        <GridItem>
          <AssetsList assets={telemetry.assets} />
        </GridItem>
      </Grid>
    </VStack>
  </Box>
}
