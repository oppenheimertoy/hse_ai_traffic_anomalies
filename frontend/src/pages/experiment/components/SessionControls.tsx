import { Badge, Box, Button, HStack, Input, Spinner, Text, VStack } from "@chakra-ui/react"
import { useState } from "react"
import { Experiment, PHASE_KINDS, PhaseKind } from "../types/experiment"

type SessionControlsProps = {
  active: Experiment | undefined
  selectedInterfaces: string[]
  onCreate: (name: string, enableExport: boolean) => void
  creating: boolean
  onStartPhase: (kind: PhaseKind, note?: string) => void
  startingPhase: boolean
  onFinish: (disableExport: boolean) => void
  finishing: boolean
  error: Error | undefined
}

const KIND_LABELS: Record<PhaseKind, string> = {
  baseline: 'Baseline',
  portscan: 'Port scan',
  syn_flood: 'SYN flood',
  udp_flood: 'UDP flood',
  dns_tunnel: 'DNS tunnel',
  beacon: 'C2 beacon',
  other: 'Other',
}

const STATUS_COLORS: Record<Experiment['status'], string> = {
  baseline: 'blue',
  attack: 'red',
  done: 'gray',
}

export const SessionControls: React.FC<SessionControlsProps> = ({
  active,
  selectedInterfaces,
  onCreate,
  creating,
  onStartPhase,
  startingPhase,
  onFinish,
  finishing,
  error,
}) => {
  const [name, setName] = useState('')
  const currentPhase = active?.phases.find(p => p.endedAt === null)

  return <Box
bg='white'
p='4'
borderRadius='xl'>
    <Text
fontWeight='bold'
mb='3'>
Эксперимент
</Text>

    {active === undefined
      ? <VStack
align='stretch'
gap='2'>
        <Input
          size='sm'
          placeholder='Название эксперимента'
          value={name}
          onChange={e => setName(e.target.value)} />

        <HStack>
          <Button
            size='sm'
            colorPalette='blue'
            disabled={creating || name.length === 0}
            onClick={() => onCreate(name, selectedInterfaces.length > 0)}>
            Старт (baseline)
          </Button>

          {creating && <Spinner size='sm' />}
        </HStack>

        <Text
fontSize='xs'
color='gray.500'>
          Старт включит IPFIX export на выбранных интерфейсах
          и откроет baseline-фазу.
        </Text>
      </VStack>
      : <VStack
align='stretch'
gap='3'>
        <HStack>
          <Text>
{active.name}
</Text>

          <Badge colorPalette={STATUS_COLORS[active.status]}>
            {active.status}
          </Badge>

          {currentPhase !== undefined &&
            <Text
fontSize='sm'
color='gray.500'>
              фаза: 
{' '}
{KIND_LABELS[currentPhase.kind as PhaseKind] ?? currentPhase.kind}
              {' с '}
              {currentPhase.startedAt.toLocaleTimeString()}
            </Text>}
        </HStack>

        <Box>
          <Text
fontSize='sm'
color='gray.500'
mb='1'>
            Отметить фазу (запустите соответствующий скрипт из scripts/attacks/):
          </Text>

          <HStack wrap='wrap'>
            {PHASE_KINDS.map(kind => <Button
              key={kind}
              size='xs'
              variant={currentPhase?.kind === kind ? 'solid' : 'outline'}
              colorPalette={kind === 'baseline' ? 'blue' : 'orange'}
              disabled={startingPhase || currentPhase?.kind === kind}
              onClick={() => onStartPhase(kind)}>
              {KIND_LABELS[kind]}
            </Button>)}
          </HStack>
        </Box>

        <HStack>
          <Button
            size='sm'
            variant='outline'
            colorPalette='red'
            disabled={finishing}
            onClick={() => onFinish(true)}>
            Завершить (выключить export)
          </Button>

          <Button
            size='sm'
            variant='ghost'
            disabled={finishing}
            onClick={() => onFinish(false)}>
            Завершить
          </Button>
        </HStack>
      </VStack>}

    {error !== undefined &&
      <Text
fontSize='sm'
color='fg.error'
mt='2'>
        {error.message}
      </Text>}
  </Box>
}
