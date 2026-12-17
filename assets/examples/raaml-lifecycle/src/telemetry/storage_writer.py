##
# @file     storage_writer.py
# @brief    Sample SQLite WAL batch writer for telemetry persistence
#
# @copyright
# Copyright (c) 2026 Deniz Eren <deniz.eren@outlook.com>
# SPDX-License-Identifier: MIT
#

"""Sample telemetry storage writer with WAL durability checkpointing."""

from __future__ import annotations


class StorageWriter:
    """Persist telemetry frame batches with quota and WAL checks."""

    def __init__(self, max_batch: int = 256) -> None:
        self.max_batch = max_batch
        self.pending: list[int] = []

    def flush_batch(self, wal_ready: bool) -> int:
        """Flush buffered frames when the WAL checkpoint is healthy."""
        if not wal_ready or not self.pending:
            return 0
        count = min(len(self.pending), self.max_batch)
        del self.pending[:count]
        return count
