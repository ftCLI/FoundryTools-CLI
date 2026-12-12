import logging
import sys
from functools import partialmethod

from loguru import logger

__all__ = ["is_debug", "log_exception", "logger", "set_verbosity"]

_FORMAT = "[ <level>{level: <8}</level> ] {message}"
_state: dict = {"debug": False, "sink_id": None}

# Remove the default sink of loguru: set_verbosity adds the CLI one.
logger.remove()

# Add a custom level to the logger
logger.level("SKIP", no=27, color="<light-black><bold>", icon="⏭️")
logger.__class__.skip = partialmethod(logger.__class__.log, "SKIP")  # type: ignore


class _LibraryHandler(logging.Handler):
    """
    Pass the records of the standard ``logging`` loggers of the library to loguru, so that they
    get the ``ftcli`` format and follow ``--debug`` and ``-q``. The library does not use loguru.
    """

    def emit(self, record: logging.LogRecord) -> None:
        try:
            level: str | int = logger.level(record.levelname).name
        except ValueError:
            level = record.levelno
        # The message is passed as an argument, so that "<" in it is not read as a color tag.
        logger.opt(exception=record.exc_info).log(level, "{}", record.getMessage())


_library_logger = logging.getLogger("foundrytools_cli")
_library_logger.handlers = [_LibraryHandler()]
_library_logger.setLevel(logging.DEBUG)
_library_logger.propagate = False


def set_verbosity(debug: bool = False, quiet: bool = False) -> None:
    """
    Configure the logger: INFO by default, DEBUG with tracebacks when ``debug`` is True, only
    warnings and errors when ``quiet`` is True.
    """
    _state["debug"] = debug
    if _state["sink_id"] is not None:
        logger.remove(_state["sink_id"])
    _state["sink_id"] = logger.add(
        sys.stderr,
        backtrace=debug,
        diagnose=debug,
        colorize=True,
        format=_FORMAT,
        level="DEBUG" if debug else "WARNING" if quiet else "INFO",
    )


def is_debug() -> bool:
    """Return True if tracebacks are logged (``ftcli --debug``)."""
    return _state["debug"]


def log_exception(e: BaseException) -> None:
    """
    Log an exception on one line; with ``ftcli --debug``, with its traceback.
    """
    module = getattr(type(e), "__module__", "builtins")
    name = type(e).__name__ if module == "builtins" else f"{module}.{type(e).__name__}"
    # The message is passed as an argument, so that "<" in it is not read as a color tag.
    log = logger.opt(colors=True, exception=e if is_debug() else None)
    log.error("<lr>{}</lr>: {}", name, e)


set_verbosity()
