import { Badge, Box, Table, Text } from "@chakra-ui/react"
import { Detection } from "../types/experiment"

type DetectionsFeedProps = {
  detections: Detection[] | undefined
}

const fmtTiers = (tiers: Record<string, number>) =>
  Object.entries(tiers)
    .map(([k, v]) => `${k}: ${v.toFixed(2)}`)
    .join(', ')

export const DetectionsFeed: React.FC<DetectionsFeedProps> = ({
  detections,
}) => {
  const rows = (detections ?? []).slice(0, 50)
  return <Box
bg='white'
p='4'
borderRadius='xl'>
    <Text
fontWeight='bold'
mb='2'>
      Детекции (
{detections?.length ?? 0}
)
</Text>

    {rows.length === 0
      ? <Text
fontSize='sm'
color='gray.500'>
Пока нет детекций.
</Text>
      : <Table.Root size='sm'>
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>Время</Table.ColumnHeader>
            <Table.ColumnHeader>Источник</Table.ColumnHeader>
            <Table.ColumnHeader>Окно</Table.ColumnHeader>
            <Table.ColumnHeader>Score</Table.ColumnHeader>
            <Table.ColumnHeader>Порог</Table.ColumnHeader>
            <Table.ColumnHeader>Тиры</Table.ColumnHeader>
          </Table.Row>
        </Table.Header>

        <Table.Body>
          {rows.map(d => <Table.Row key={d.detectionId}>
            <Table.Cell>
              {new Date(d.timestamp).toLocaleTimeString()}
            </Table.Cell>

            <Table.Cell>
{d.sourceKey}
</Table.Cell>

            <Table.Cell>
{d.windowSizeS}
s
</Table.Cell>

            <Table.Cell>
              <Badge colorPalette={d.isAnomaly ? 'red' : 'gray'}>
                {d.finalScore.toFixed(3)}
              </Badge>
            </Table.Cell>

            <Table.Cell>
{d.threshold.toFixed(3)}
</Table.Cell>

            <Table.Cell>
              <Text fontSize='xs'>
{fmtTiers(d.tierScores)}
</Text>
            </Table.Cell>
          </Table.Row>)}
        </Table.Body>
      </Table.Root>}
  </Box>
}
