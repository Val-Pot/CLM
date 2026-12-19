"""CI-only executable harness for the CLM Command Layer contract.

This package is a test model, not production runtime code.
"""
from .handler import ActorContext, CommandHandler, CommandResult, CommandError

__all__ = ["ActorContext", "CommandHandler", "CommandResult", "CommandError"]
