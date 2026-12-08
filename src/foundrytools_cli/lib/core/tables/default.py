from copy import deepcopy
from typing import Any, ClassVar, Generic, TypeVar

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables.DefaultTable import DefaultTable

from foundrytools_cli.lib.utils.bits_tools import update_bit

T = TypeVar("T", bound=DefaultTable)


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
        return deep_equal(vars(a), vars(b))
    return bool(a == b)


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
