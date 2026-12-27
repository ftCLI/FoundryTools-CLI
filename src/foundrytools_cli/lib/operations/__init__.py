"""
The catalog of font operations: each operation is described once, with its parameters, the fonts
it applies to and the function that runs it, so that the command line options, a graphical form or
a recipe can all be built from the same description.

.. warning::

    This API is provisional: it may change in any release, without deprecation. The command line
    commands and the recipes built from it are stable.

.. code-block:: python

    from foundrytools_cli.lib import Font
    from foundrytools_cli.lib.operations import get_operation

    operation = get_operation("fix.overlaps-bit")
    with Font("MyFont.ttf") as font:
        result = operation(font, mode="set")
        for message in result.messages:
            print(message.level, message.text, ", ".join(message.items))
        if result.modified:
            font.save("MyFont-fixed.ttf")

Nothing here prints or logs: an operation returns its messages in an :class:`OperationResult`.
"""

import importlib
from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Any, cast

from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.utils.font_finder import FinderFilter

__all__ = [
    "Level",
    "Message",
    "Operation",
    "OperationError",
    "OperationResult",
    "Param",
    "all_operations",
    "get_operation",
    "register",
]

# The modules that define operations, imported the first time the catalog is read.
_MODULES = ("cmap", "fix", "font", "hhea", "name", "os_2", "otf", "post", "ttf")
_REGISTRY: dict[str, "Operation"] = {}


class OperationError(Exception):
    """Raised for an unknown operation or invalid parameter values."""


class Level(StrEnum):
    """The level of a message, with the names used by the ``ftcli`` logger."""

    INFO = "INFO"
    SUCCESS = "SUCCESS"
    WARNING = "WARNING"
    ERROR = "ERROR"


@dataclass(frozen=True)
class Message:
    """
    A message from an operation.

    :param level: The level of the message.
    :param text: The text. When ``items`` is not empty, it is followed by ``": "`` and the items.
    :param items: Names (usually glyph names) the message is about, shown as a list.
    :param old: For a checked value (``text`` is its name): the value found.
    :param new: The value written, or None when the value found was correct.
    """

    level: Level
    text: str
    items: tuple[str, ...] = ()
    old: str | None = None
    new: str | None = None

    def __str__(self) -> str:
        if self.old is not None:
            return f"{self.text}: {self.old} -> {'OK' if self.new is None else self.new}"
        return f"{self.text}: {', '.join(self.items)}" if self.items else self.text


@dataclass
class OperationResult:
    """What an operation did to a font: whether it changed it, and its messages."""

    modified: bool = False
    messages: list[Message] = field(default_factory=list)

    def info(
        self,
        text: str,
        items: tuple[str, ...] | list[str] = (),
        old: str | None = None,
        new: str | None = None,
    ) -> None:
        """Add an informational message."""
        self.messages.append(Message(Level.INFO, text, tuple(items), old, new))

    def warning(
        self,
        text: str,
        items: tuple[str, ...] | list[str] = (),
        old: str | None = None,
        new: str | None = None,
    ) -> None:
        """Add a warning."""
        self.messages.append(Message(Level.WARNING, text, tuple(items), old, new))

    def error(
        self,
        text: str,
        items: tuple[str, ...] | list[str] = (),
        old: str | None = None,
        new: str | None = None,
    ) -> None:
        """Add an error: the font counts as failed."""
        self.messages.append(Message(Level.ERROR, text, tuple(items), old, new))

    @property
    def failed(self) -> bool:
        """True when an error message was added."""
        return any(m.level is Level.ERROR for m in self.messages)


@dataclass(frozen=True)
class Param:  # pylint: disable=too-many-instance-attributes
    """
    A parameter of an operation.

    :param name: The keyword argument name (``min_slant``).
    :param type: ``bool``, ``int``, ``float``, ``str`` or ``Path`` (an existing file; a string in a
        recipe).
    :param default: The default value. ``None`` with ``required=False`` means "not set"; for a
        ``bool``, it means "leave as it is" (``--flag/--no-flag`` on the command line).
    :param help: The help text.
    :param choices: The accepted values, for a ``str`` or ``int`` parameter.
    :param min: The minimum value, for a number.
    :param max: The maximum value, for a number.
    :param required: The value must be given.
    :param flags: The command line spellings (``("-m", "--mode")``). By default, ``--`` and the
        name with dashes.
    :param show_default: Show the default value in the command line help.
    :param validate: Called with a value that passed the other checks; returns why it is invalid,
        or None.
    :param multiple: The value is a tuple of values of ``type`` (a list in a recipe); each item is
        checked. On the command line, the option is repeated (``-n 1 -n 2``).
    """

    name: str
    type: type
    default: Any = None
    help: str = ""
    choices: tuple[Any, ...] | None = None
    min: float | None = None
    max: float | None = None
    required: bool = False
    flags: tuple[str, ...] = ()
    show_default: bool = True
    validate: Callable[[Any], str | None] | None = None
    multiple: bool = False

    @property
    def cli_flags(self) -> tuple[str, ...]:
        """The command line spellings of the parameter."""
        return self.flags or ("--" + self.name.replace("_", "-"),)

    def check(self, value: Any) -> Any:
        """
        Return the value, converted from ``int`` to ``float`` where needed (and to a tuple for a
        ``multiple`` parameter).

        :raises OperationError: If the value has the wrong type or is out of range.
        """
        if self.multiple and value is not None:
            if not isinstance(value, (list, tuple)):
                raise OperationError(f"{self.name}: expected a list, got {value!r}")
            if self.required and not value:
                raise OperationError(f"{self.name}: a value is required")
            return tuple(self._check_one(item) for item in value)
        return self._check_one(value)

    def _convert(self, value: Any) -> Any:
        """An ``int`` as a ``float``, a ``str`` as a ``Path``, where the parameter needs it."""
        if self.type is float and isinstance(value, int) and not isinstance(value, bool):
            return float(value)
        if self.type is Path and isinstance(value, str):
            return Path(value)
        return value

    def _check_range(self, value: Any) -> None:
        number = cast(float, value)
        if self.min is not None and number < self.min:
            raise OperationError(f"{self.name}: {value!r} is less than {self.min}")
        if self.max is not None and number > self.max:
            raise OperationError(f"{self.name}: {value!r} is greater than {self.max}")

    def _check_one(self, value: Any) -> Any:
        if value is None:
            if self.required:
                raise OperationError(f"{self.name}: a value is required")
            return None
        value = self._convert(value)
        # bool is a subclass of int: refuse true/false where a number is expected.
        if not isinstance(value, self.type) or (self.type is not bool and isinstance(value, bool)):
            raise OperationError(f"{self.name}: expected {self.type.__name__}, got {value!r}")
        if self.choices is not None and value not in self.choices:
            choices = ", ".join(str(choice) for choice in self.choices)
            raise OperationError(f"{self.name}: {value!r} is not one of {choices}")
        self._check_range(value)
        if isinstance(value, Path) and not value.is_file():
            raise OperationError(f"{self.name}: file {str(value)!r} does not exist")
        if self.validate is not None:
            reason = self.validate(value)
            if reason is not None:
                raise OperationError(f"{self.name}: {reason}")
        return value


def is_given(value: Any) -> bool:
    """True for a parameter value that was given: not None and not an empty tuple."""
    return value is not None and value != ()


@dataclass(frozen=True)
class Operation:  # pylint: disable=too-many-instance-attributes
    """
    An operation on one font.

    :param id: ``group.name``, as on the command line (``fix.overlaps-bit``).
    :param run: Called as ``run(font, **params)`` with every parameter; returns the result.
    :param description: The full description, the first sentence being the summary. By default,
        the docstring of ``run``.
    :param params: The parameters.
    :param truetype_only: Only TrueType-flavored fonts (``glyf`` outlines).
    :param cff_only: Only PostScript-flavored fonts (``CFF``/``CFF2`` outlines).
    :param static_only: Only static fonts.
    :param static_only_reason: Why the variable fonts are left out, when the user must know it: the
        command says it for each one it skips.
    :param variable_only: Only variable fonts.
    :param requires_any: At least one parameter must be given (not None, not an empty list): the
        operation sets the values given and leaves the others as they are.
    :param requires_any_message: The error when no parameter is given (by default, "No attributes
        provided to set.").
    """

    id: str
    run: Callable[..., OperationResult]
    description: str = ""
    params: tuple[Param, ...] = ()
    truetype_only: bool = False
    cff_only: bool = False
    static_only: bool = False
    static_only_reason: str = ""
    variable_only: bool = False
    requires_any: bool = False
    requires_any_message: str = "No attributes provided to set."

    def __post_init__(self) -> None:
        if not self.description:
            object.__setattr__(self, "description", self.run.__doc__ or "")

    @property
    def group(self) -> str:
        """The group of the operation (``fix``)."""
        return self.id.partition(".")[0]

    @property
    def name(self) -> str:
        """The name of the operation in its group (``overlaps-bit``)."""
        return self.id.partition(".")[2]

    def finder_filter(self) -> FinderFilter:
        """A filter that leaves out the fonts the operation does not apply to."""
        return FinderFilter(
            filter_out_ps=self.truetype_only,
            filter_out_tt=self.cff_only,
            filter_out_variable=self.static_only,
            filter_out_static=self.variable_only,
        )

    def not_applicable_reason(self, font: Font) -> str | None:
        """Why the operation does not apply to a font, or None if it does."""
        if self.truetype_only and not font.is_tt:
            return "TrueType fonts only"
        if self.cff_only and not font.is_ps:
            return "PostScript fonts only"
        if self.static_only and font.is_variable:
            return self.static_only_reason or "static fonts only"
        if self.variable_only and not font.is_variable:
            return "variable fonts only"
        return None

    def bind(self, **values: Any) -> dict[str, Any]:
        """
        Return every parameter, with the given values and the defaults of the others.

        :raises OperationError: For an unknown parameter or an invalid value.
        """
        known = {p.name: p for p in self.params}
        unknown = set(values) - set(known)
        if unknown:
            raise OperationError(f"{self.id}: unknown parameter(s) {', '.join(sorted(unknown))}")
        try:
            bound = {
                name: param.check(values.get(name, param.default)) for name, param in known.items()
            }
        except OperationError as e:
            raise OperationError(f"{self.id}: {e}") from e
        if self.requires_any and not any(map(is_given, bound.values())):
            message = self.requires_any_message
            raise OperationError(f"{self.id}: {message[0].lower()}{message[1:].rstrip('.')}")
        return bound

    def __call__(self, font: Font, **values: Any) -> OperationResult:
        """Check the values and run the operation on a font."""
        return self.run(font, **self.bind(**values))


def register(operation: Operation) -> Operation:
    """
    Add an operation to the catalog.

    :raises OperationError: If an operation with the same id is already registered.
    """
    if operation.id in _REGISTRY:
        raise OperationError(f"Operation {operation.id} is already registered")
    _REGISTRY[operation.id] = operation
    return operation


def _load() -> None:
    for module in _MODULES:
        importlib.import_module(f"{__name__}.{module}")


def all_operations(group: str | None = None) -> list[Operation]:
    """The operations of the catalog, or of one group, sorted by id."""
    _load()
    return sorted(
        (op for op in _REGISTRY.values() if group is None or op.group == group),
        key=lambda op: op.id,
    )


def get_operation(operation_id: str) -> Operation:
    """
    Return an operation by id.

    :raises OperationError: If there is no such operation.
    """
    _load()
    try:
        return _REGISTRY[operation_id]
    except KeyError:
        raise OperationError(f"Unknown operation {operation_id}") from None
