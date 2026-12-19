"""Persistence-neutral contracts for CLM application orchestration.

Concrete database adapters implement these protocols. This module deliberately
contains no database-driver imports and no SQL dialect assumptions.
"""
from __future__ import annotations

from typing import Any, Callable, ContextManager, Iterable, Protocol, runtime_checkable


@runtime_checkable
class UnitOfWork(Protocol):
    """Transaction-scoped statement capability owned by an application pipeline."""

    @property
    def active(self) -> bool: ...

    def execute(self, statement: str, parameters: Any = ()) -> Any: ...

    def executemany(self, statement: str, parameters: Iterable[Any]) -> Any: ...

    def _commit(self) -> None: ...

    def _rollback(self) -> None: ...


@runtime_checkable
class UnitOfWorkFactory(Protocol):
    """Creates a fresh Unit of Work for one command execution."""

    def begin(self) -> ContextManager[UnitOfWork]: ...


@runtime_checkable
class ReadOnlySession(Protocol):
    """Read-only query capability; it exposes no mutation or transaction methods."""

    @property
    def active(self) -> bool: ...

    def fetch_one(self, statement: str, parameters: Any = ()) -> Any: ...

    def fetch_all(self, statement: str, parameters: Any = ()) -> Any: ...

    def close(self) -> None: ...


@runtime_checkable
class ReadOnlySessionFactory(Protocol):
    """Creates a fresh read-only session for one query execution."""

    def open(self) -> ContextManager[ReadOnlySession]: ...


class CallableUnitOfWorkFactory:
    """Small adapter for a callable returning a context-managed Unit of Work."""

    def __init__(self, factory: Callable[[], ContextManager[UnitOfWork]]):
        if not callable(factory):
            raise TypeError("Unit of Work factory must be callable")
        self._factory = factory

    def begin(self) -> ContextManager[UnitOfWork]:
        return self._factory()
