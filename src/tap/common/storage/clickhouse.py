import asyncio
import time
from collections.abc import Sequence
from typing import Any

import clickhouse_connect
from clickhouse_connect.driver.client import Client

from tap.logging import get_logger
from tap.settings import Settings

log = get_logger(__name__)


class ClickHouseSink:
    """Буферизованная вставка: flush по числу строк или по таймеру."""

    def __init__(
        self,
        settings: Settings,
        table: str,
        columns: Sequence[str],
    ) -> None:
        self._settings = settings
        self._table = table
        self._columns = list(columns)
        self._buffer: list[list[Any]] = []
        self._client: Client | None = None
        self._last_flush = time.monotonic()

    async def start(self) -> None:
        self._client = await asyncio.to_thread(
            clickhouse_connect.get_client,
            host=self._settings.clickhouse_host,
            port=self._settings.clickhouse_port,
            username=self._settings.clickhouse_user,
            password=self._settings.clickhouse_password,
            database=self._settings.clickhouse_database,
        )

    def add(self, row: Sequence[Any]) -> None:
        self._buffer.append(list(row))

    async def maybe_flush(self, force: bool = False) -> None:
        if not self._buffer:
            return
        overdue = time.monotonic() - self._last_flush >= self._settings.ch_batch_delay_s
        if not (force or overdue or len(self._buffer) >= self._settings.ch_batch_rows):
            return
        rows, self._buffer = self._buffer, []
        self._last_flush = time.monotonic()
        assert self._client is not None  # noqa: S101
        await asyncio.to_thread(
            self._client.insert,
            self._table,
            rows,
            column_names=self._columns,
        )
        log.debug("clickhouse_insert", table=self._table, rows=len(rows))

    async def close(self) -> None:
        await self.maybe_flush(force=True)
        if self._client is not None:
            await asyncio.to_thread(self._client.close)
