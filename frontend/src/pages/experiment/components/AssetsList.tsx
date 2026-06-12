import { Box, Table, Text } from "@chakra-ui/react"
import { Asset } from "../types/experiment"

type AssetsListProps = {
  assets: Asset[] | undefined
}

export const AssetsList: React.FC<AssetsListProps> = ({ assets }) => {
  return <Box
bg='white'
p='4'
borderRadius='xl'>
    <Text
fontWeight='bold'
mb='2'>
      Устройства в сети (
{assets?.length ?? 0}
)
</Text>

    {(assets ?? []).length === 0
      ? <Text
fontSize='sm'
color='gray.500'>
        Инвентарь пуст — tap-inventory ещё не увидел трафик.
      </Text>
      : <Table.Root size='sm'>
        <Table.Header>
          <Table.Row>
            <Table.ColumnHeader>IP</Table.ColumnHeader>
            <Table.ColumnHeader>MAC</Table.ColumnHeader>
            <Table.ColumnHeader>Vendor</Table.ColumnHeader>
            <Table.ColumnHeader>Роль</Table.ColumnHeader>
            <Table.ColumnHeader>Последняя активность</Table.ColumnHeader>
          </Table.Row>
        </Table.Header>

        <Table.Body>
          {(assets ?? []).map(a => <Table.Row key={a.hostIp}>
            <Table.Cell>
{a.hostIp}
</Table.Cell>

            <Table.Cell>
{a.mac ?? '—'}
</Table.Cell>

            <Table.Cell>
{a.vendor ?? '—'}
</Table.Cell>

            <Table.Cell>
{a.role ?? '—'}
</Table.Cell>

            <Table.Cell>
{a.lastSeen.toLocaleString()}
</Table.Cell>
          </Table.Row>)}
        </Table.Body>
      </Table.Root>}
  </Box>
}
