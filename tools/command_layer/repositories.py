"""CI reference repository contracts for the CLM Command Layer.

These classes express application boundaries only. Python encapsulation is not a
security boundary; production enforcement requires controlled adapters and DB grants.
"""
from __future__ import annotations

from typing import Iterable

from .core import (CommandError, CommandExecutionContext, _is_pipeline_authorized_context)
from .persistence import UnitOfWork


class _RepositoryBase:
    """Shared statement access; never owns transaction lifecycle."""

    def __init__(self, unit_of_work: UnitOfWork):
        if not isinstance(unit_of_work, UnitOfWork) or not unit_of_work.active:
            raise CommandError("STATE_CONFLICT", "repository requires an active Unit of Work")
        self._uow = unit_of_work

    def _statement(self, sql: str, parameters=()):
        return self._uow.execute(sql, parameters)


class ReadRepository(_RepositoryBase):
    """Read-oriented repository contract; no mutation convenience methods."""

    def fetch_one(self, sql: str, parameters=()):
        return self._statement(sql, parameters).fetchone()

    def fetch_all(self, sql: str, parameters=()):
        return self._statement(sql, parameters).fetchall()


class WriteRepository(ReadRepository):
    """Mutation repository bound to an authorized command execution context.

    Construction after the pipeline's authorization/lock phase prevents normal
    application code from obtaining a write repository from a bare UoW.
    """

    def __init__(self, context: CommandExecutionContext):
        if not _is_pipeline_authorized_context(context):
            raise CommandError("FORBIDDEN", "write repository requires an active context issued by CommandExecutionPipeline")
        super().__init__(context.unit_of_work)
        self._context = context

    def execute_write(self, sql: str, parameters=()):
        """Execute one parameterized mutation statement in the command transaction."""
        return self._statement(sql, parameters)

    def executemany_write(self, sql: str, parameters: Iterable):
        """Execute a parameterized batch in the command transaction."""
        return self._uow.executemany(sql, parameters)
