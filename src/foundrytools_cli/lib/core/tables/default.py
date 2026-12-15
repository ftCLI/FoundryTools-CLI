from copy import deepcopy
from typing import Any, ClassVar, Generic, TypeVar

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from foundrytools_cli.lib.utils.bits_tools import update_bit

T = TypeVar("T", bound=DefaultTable)


#: Attributes left out of comparisons and change reports: caches that fontTools adds or drops.
#: ``post`` keeps the glyph names it decompiled in ``glyphOrder`` until ``TTFont.getGlyphOrder()``
#: takes them and deletes the attribute; the compiled table does not depend on it.
_IGNORED_FIELDS = frozenset({"glyphOrder"})


def _fields(obj: Any) -> dict[str, Any]:
    return {k: v for k, v in vars(obj).items() if k not in _IGNORED_FIELDS}


def deep_equal(a: Any, b: Any) -> bool:  # noqa: PLR0911
    """
    Compare two values structurally, without compiling anything.

    Many fontTools objects (cmap subtables, name records, ``Panose``...) do not define
    ``__eq__``, so they are compared attribute by attribute. ``TTFont`` objects are compared by
    identity, because table snapshots share the ``TTFont`` of the original table.

    :param a: The first value.
    :param b: The second value.
    :return: ``True`` if the values are equal, ``False`` otherwise.
    :rtype: bool
    """
    if a is b:
        return True
    if type(a) is not type(b):
        return False
    if isinstance(a, TTFont):
        return False
    if isinstance(a, dict):
        return a.keys() == b.keys() and all(deep_equal(v, b[k]) for k, v in a.items())
    if isinstance(a, (list, tuple)):
        return len(a) == len(b) and all(deep_equal(x, y) for x, y in zip(a, b, strict=True))
    if isinstance(a, (str, bytes, int, float, bool, set, frozenset)):
        return bool(a == b)
    if hasattr(a, "__dict__"):
        return deep_equal(_fields(a), _fields(b))
    return bool(a == b)


#: The most lines :meth:`DefaultTbl.changes` returns for a table.
MAX_CHANGES = 20

_SCALARS = (str, bytes, int, float, bool, type(None))


def format_value(value: Any) -> str:
    """A short text for a value in a change report."""
    if isinstance(value, str):
        return f'"{value}"'
    if isinstance(value, bytes):
        return f"<{len(value)} bytes>"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (list, tuple)) and all(isinstance(v, _SCALARS) for v in value):
        return f"({', '.join(format_value(v) for v in value)})"
    if isinstance(value, (set, frozenset)):
        return "{" + ", ".join(sorted(format_value(v) for v in value)) + "}"
    return str(value)


def describe_changes(old: Any, new: Any, path: str = "") -> list[str]:  # noqa: C901
    """
    Describe the differences between two values, one line per changed value
    (``usWeightClass: 400 -> 500``), going into dicts, lists and objects. Values that are not
    compared field by field (``TTFont`` objects) are skipped.

    :param old: The old value.
    :param new: The new value.
    :param path: The name of the value, used as prefix.
    :return: The lines.
    """
    if deep_equal(old, new) or isinstance(old, TTFont):
        return []
    name = path or "value"
    simple = (*_SCALARS, set, frozenset)
    if isinstance(old, simple) or isinstance(new, simple) or type(old) is not type(new):
        return [f"{name}: {format_value(old)} -> {format_value(new)}"]
    if isinstance(old, (list, tuple)):
        if all(isinstance(v, _SCALARS) for v in (*old, *new)) or len(old) != len(new):
            if len(old) != len(new) and not all(isinstance(v, _SCALARS) for v in (*old, *new)):
                return [f"{name}: {len(old)} -> {len(new)} items"]
            return [f"{name}: {format_value(old)} -> {format_value(new)}"]
        lines: list[str] = []
        for i, (a, b) in enumerate(zip(old, new, strict=True)):
            lines.extend(describe_changes(a, b, f"{path}[{i}]"))
        return lines
    if isinstance(old, dict):
        lines = []
        for key in sorted(old.keys() | new.keys(), key=str):
            key_path = f"{path}[{key!r}]" if path else repr(key)
            if key not in new:
                lines.append(f"{key_path}: removed")
            elif key not in old:
                lines.append(f"{key_path}: added {format_value(new[key])}")
            else:
                lines.extend(describe_changes(old[key], new[key], key_path))
        return lines
    if hasattr(old, "__dict__"):
        lines = []
        old_vars, new_vars = vars(old), vars(new)
        for key in sorted(old_vars.keys() | new_vars.keys()):
            if key.startswith("_") or key in _IGNORED_FIELDS:
                continue
            key_path = f"{path}.{key}" if path else key
            if key not in new_vars:
                lines.append(f"{key_path}: removed")
            elif key not in old_vars:
                lines.append(f"{key_path}: added {format_value(new_vars[key])}")
            else:
                lines.extend(describe_changes(old_vars[key], new_vars[key], key_path))
        return lines
    return [f"{name}: changed"]


def limit_changes(lines: list[str], limit: int = MAX_CHANGES) -> list[str]:
    """Keep the first ``limit`` lines and say how many were left out."""
    if len(lines) <= limit:
        return lines
    return [*lines[:limit], f"... and {len(lines) - limit} more"]


class DefaultTbl(Generic[T]):
    """
    Manages font table data with functionality for detecting modifications and setting bits.

    This class allows you to interact with a specific table in a font's data to determine if the
    table has been modified and to set specific bits within the table's fields.

    Modifications are detected in two ways:

    * Tables that are cheap to copy (``track_snapshot = True``, the default) are deep-copied when
      the wrapper is created, and ``is_modified`` compares the current table with that copy. No
      table is compiled, so the check is fast and does not trigger fontTools warnings.
    * Tables that are expensive to copy or compile (``CFF``, ``glyf``, ``GSUB``, ``GDEF``) set
      ``track_snapshot = False``. Their wrapper methods call :meth:`mark_modified` when they change
      the table; code that changes the table directly must call it too.
    """

    #: Whether ``is_modified`` compares the table with a copy taken when the wrapper is created.
    track_snapshot: ClassVar[bool] = True

    def __init__(self, ttfont: TTFont, table_tag: str):
        """
        Initializes the table.

        :param ttfont: The ``TTFont`` object.
        :type ttfont: TTFont
        :param table_tag: The table tag.
        :type table_tag: str
        """
        if table_tag not in ttfont:
            raise KeyError(f"Table {table_tag} not found in font")
        self._ttfont: TTFont = ttfont
        self._table: T = ttfont.get(table_tag)
        self._modified = False
        self._snapshot: Any = None
        if self.track_snapshot:
            ensure_decompiled = getattr(self._table, "ensureDecompiled", None)
            if callable(ensure_decompiled):
                ensure_decompiled()
            # Share the TTFont instead of copying it: lazily loaded subtables reference it.
            self._snapshot = deepcopy(self._state(), memo={id(ttfont): ttfont})

    def _state(self) -> Any:
        """
        Return the data that ``is_modified`` compares. Subclasses can override this to ignore
        differences that do not change the compiled table (e.g. the order of name records).
        """
        return self._table

    @property
    def ttfont(self) -> TTFont:
        """
        Returns the ``TTFont`` object to which the table belongs.

        :return: The TTFont object.
        :rtype: TTFont
        """
        return self._ttfont

    @property
    def table(self) -> T:
        """
        Thw wrapped table object.
        """
        return self._table

    @table.setter
    def table(self, value: T) -> None:
        """
        Wraps a new table object.
        """
        self._table = value
        self.mark_modified()

    @property
    def is_modified(self) -> bool:
        """
        Checks if the table has been modified.

        :return: ``True`` if :meth:`mark_modified` was called or, for tables tracked with a
            snapshot, if the table differs from the snapshot taken when the wrapper was created.
        :rtype: bool
        """
        if self._modified:
            return True
        if not self.track_snapshot:
            return False
        return not deep_equal(self._snapshot, self._state())

    def changes(self) -> list[str]:
        """
        Describe how the table changed since the wrapper was created, one line per value
        (``usWeightClass: 400 -> 500``). Tables not tracked with a snapshot only report
        ``changed``.

        :return: The lines; empty if the table did not change.
        """
        if not self.is_modified:
            return []
        lines = describe_changes(self._snapshot, self._state()) if self.track_snapshot else []
        return limit_changes(lines) or ["changed"]

    def mark_modified(self) -> None:
        """
        Flag the table as modified. Use it after changing a table that is not tracked with a
        snapshot (``CFF``, ``glyf``, ``GSUB``, ``GDEF``) without using the wrapper methods.
        """
        self._modified = True

    def set_bit(self, field_name: str, pos: int, value: bool) -> None:
        """
        Sets a specific bit in a field of the table.

        :param field_name: The field name.
        :type field_name: str
        :param pos: The position of the bit to set.
        :type pos: int
        :param value: The value to set.
        :type value: bool
        """
        field_value = getattr(self._table, field_name)
        new_field_value = update_bit(field_value, pos, value)
        setattr(self._table, field_name, new_field_value)
