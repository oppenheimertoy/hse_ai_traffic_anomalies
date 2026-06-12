import { Badge, Box, Button, HStack, Spinner, Text, VStack } from "@chakra-ui/react"
import { RouterInterface, TrafficFlowState } from "../types/experiment"

type RouterControlProps = {
  interfaces: RouterInterface[] | undefined
  interfacesStatus: 'pending' | 'error' | 'success'
  trafficFlow: TrafficFlowState | undefined
  selected: string[]
  onToggleInterface: (name: string) => void
  onSetTrafficFlow: (enabled: boolean) => void
  updating: boolean
}

export const RouterControl: React.FC<RouterControlProps> = ({
  interfaces,
  interfacesStatus,
  trafficFlow,
  selected,
  onToggleInterface,
  onSetTrafficFlow,
  updating,
}) => {
  return <Box
bg='white'
p='4'
borderRadius='xl'>
    <HStack mb='3'>
      <Text fontWeight='bold'>Роутер (IPFIX export)</Text>

      {trafficFlow !== undefined &&
        <Badge colorPalette={trafficFlow.enabled ? 'green' : 'gray'}>
          {trafficFlow.enabled ? 'включён' : 'выключен'}
        </Badge>}
    </HStack>

    {interfacesStatus === 'pending' && <Spinner size='sm' />}

    {interfacesStatus === 'error' &&
      <Text
fontSize='sm'
color='fg.error'>
        Роутер недоступен — проверьте TAP_MIKROTIK_* настройки бэкенда.
      </Text>}

    {interfacesStatus === 'success' && interfaces !== undefined &&
      <VStack
align='stretch'
gap='2'>
        <Text
fontSize='sm'
color='gray.500'>
          Выберите интерфейсы для анализа:
        </Text>

        <HStack wrap='wrap'>
          {interfaces.map(iface => <Button
            key={iface.id}
            size='xs'
            variant={selected.includes(iface.name) ? 'solid' : 'outline'}
            colorPalette={selected.includes(iface.name) ? 'blue' : 'gray'}
            onClick={() => onToggleInterface(iface.name)}>
            {iface.name}
            {iface.running ? ' ●' : ''}
          </Button>)}
        </HStack>

        <HStack>
          <Button
            size='sm'
            variant='outline'
            colorPalette='green'
            disabled={updating || selected.length === 0}
            onClick={() => onSetTrafficFlow(true)}>
            Включить export
          </Button>

          <Button
            size='sm'
            variant='outline'
            colorPalette='red'
            disabled={updating}
            onClick={() => onSetTrafficFlow(false)}>
            Выключить
          </Button>

          {updating && <Spinner size='sm' />}
        </HStack>
      </VStack>}
  </Box>
}
