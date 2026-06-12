import { Badge, Box, HStack, Text } from "@chakra-ui/react"
import { TelemetryStatus } from "../types/experiment"

type StatusBarProps = {
  status: TelemetryStatus | undefined
}

const fmt = (d: Date | null) => d ? d.toLocaleTimeString() : "—"

export const StatusBar: React.FC<StatusBarProps> = ({ status }) => {
  const alive = (status?.windowsLastMin ?? 0) > 0
  return <Box
bg='white'
p='3'
borderRadius='xl'>
    <HStack gap='6'>
      <Badge
colorPalette={alive ? 'green' : 'red'}
size='lg'>
        {alive ? 'pipeline active' : 'no data'}
      </Badge>

      <Text fontSize='sm'>
        flows/sec: 
{' '}

<b>
{status?.flowsPerSec ?? 0}
</b>
      </Text>

      <Text fontSize='sm'>
        окон за минуту: 
{' '}

<b>
{status?.windowsLastMin ?? 0}
</b>
      </Text>

      <Text fontSize='sm'>
        последнее окно: 
{' '}

<b>
{fmt(status?.lastWindowAt ?? null)}
</b>
      </Text>

      <Text fontSize='sm'>
        последняя детекция: 
{' '}

<b>
{fmt(status?.lastDetectionAt ?? null)}
</b>
      </Text>
    </HStack>
  </Box>
}
