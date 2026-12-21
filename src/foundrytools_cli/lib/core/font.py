import hashlib
from io import BytesIO
from pathlib import Path
from types import TracebackType
from typing import Literal, TypeVar

from fontTools.ttLib import TTFont
from fontTools.ttLib.scaleUpem import scale_upem

from foundrytools_cli.lib import constants as const
from foundrytools_cli.lib.core import conversion, glyphs
from foundrytools_cli.lib.core.errors import FontConversionError, FontError
from foundrytools_cli.lib.core.glyphs import SUBSETTER_DEFAULTS, GlyphBounds
from foundrytools_cli.lib.core.style_flags import StyleFlags
from foundrytools_cli.lib.core.tables import (
    TABLES_LOOKUP,
    CFFTable,
    CmapTable,
    FvarTable,
    GdefTable,
    GlyfTable,
    GsubTable,
    HeadTable,
    HheaTable,
    HmtxTable,
    KernTable,
    NameTable,
    OS2Table,
    PostTable,
)
from foundrytools_cli.lib.core.tables.default import DefaultTbl
from foundrytools_cli.lib.utils.output_files import output_file

_R = TypeVar("_R")

__all__ = [
    "SUBSETTER_DEFAULTS",
    "Font",
    "FontConversionError",
    "FontError",
    "GlyphBounds",
    "StyleFlags",
]


def _save_keeping_timestamp(ttfont: TTFont, file: BytesIO, **kwargs: object) -> None:
    """
    Save a ``TTFont`` to an in-memory stream without setting the ``modified`` timestamp.

    ``TTFont.save`` sets ``head.modified`` to the current time when ``recalcTimestamp`` is
    ``True``, in the saved data and in the ``head`` table in memory. A copy or a reload of the font
    in memory is not a save: only the save to the output file may set the timestamp.
    """
    recalc_timestamp = ttfont.recalcTimestamp
    ttfont.recalcTimestamp = False
    try:
        ttfont.save(file, **kwargs)  # type: ignore[arg-type]
    finally:
        ttfont.recalcTimestamp = recalc_timestamp


class Font:  # pylint: disable=too-many-public-methods, too-many-instance-attributes
    """
    The ``Font`` class is a high-level wrapper around the ``TTFont`` class from the fontTools
    library, providing a user-friendly interface for working with font files and their data.
    """

    def __init__(
        self,
        font_source: str | Path | BytesIO | TTFont,
        lazy: bool | None = None,
        recalc_bboxes: bool = True,
        recalc_timestamp: bool = False,
    ) -> None:
        """
        Initialize a ``Font`` object.

        :param font_source: A path to a font file (``str`` or ``Path`` object), a ``BytesIO`` object
            or a ``TTFont`` object.
        :type font_source: Union[str, Path, BytesIO, TTFont]
        :param lazy: If ``True``, many data structures are loaded lazily, upon access only. If
            ``False``, many data structures are loaded immediately. The default is ``None``
            which is somewhere in between.
        :type lazy: Optional[bool]
        :param recalc_bboxes: If ``True`` (the default), recalculates ``glyf``, ``CFF``, ``head``
            bounding box values and ``hhea``/``vhea`` min/max values on save. Also compiles the
            glyphs on importing, which saves memory consumption and time.
        :type recalc_bboxes: bool
        :param recalc_timestamp: If ``True``, set the ``modified`` timestamp in the ``head`` table
            on save. Defaults to ``False``.
        :type recalc_timestamp: bool
        """

        self._file: Path | None = None
        self._bytesio: BytesIO | None = None
        self._ttfont: TTFont | None = None
        self._modified = False
        self._init_font(font_source, lazy, recalc_bboxes, recalc_timestamp)
        self._initial_tags = self._table_tags()
        self._init_tables()  # Ensure tables are initialized before flags
        self.flags = StyleFlags(self)

    def _init_font(
        self,
        font_source: str | Path | BytesIO | TTFont,
        lazy: bool | None,
        recalc_bboxes: bool,
        recalc_timestamp: bool,
    ) -> None:
        if isinstance(font_source, (str, Path)):
            self._init_from_file(font_source, lazy, recalc_bboxes, recalc_timestamp)
        elif isinstance(font_source, BytesIO):
            self._init_from_bytesio(font_source, lazy, recalc_bboxes, recalc_timestamp)
        elif isinstance(font_source, TTFont):
            self._init_from_ttfont(font_source, lazy, recalc_bboxes, recalc_timestamp)
        else:
            raise FontError(
                f"Invalid source type {type(font_source)}. Expected str, Path, BytesIO, or TTFont."
            )

    def _init_from_file(
        self,
        path: str | Path,
        lazy: bool | None,
        recalc_bboxes: bool,
        recalc_timestamp: bool,
    ) -> None:
        self._file = Path(path).resolve()
        self._ttfont = TTFont(
            path, lazy=lazy, recalcBBoxes=recalc_bboxes, recalcTimestamp=recalc_timestamp
        )

    def _init_from_bytesio(
        self, bytesio: BytesIO, lazy: bool | None, recalc_bboxes: bool, recalc_timestamp: bool
    ) -> None:
        self._bytesio = bytesio
        self._ttfont = TTFont(
            bytesio, lazy=lazy, recalcBBoxes=recalc_bboxes, recalcTimestamp=recalc_timestamp
        )
        bytesio.close()

    def _init_from_ttfont(
        self, ttfont: TTFont, lazy: bool | None, recalc_bboxes: bool, recalc_timestamp: bool
    ) -> None:
        self._bytesio = BytesIO()
        _save_keeping_timestamp(ttfont, self._bytesio, reorderTables=False)
        self._bytesio.seek(0)
        self._ttfont = TTFont(
            self._bytesio, lazy=lazy, recalcBBoxes=recalc_bboxes, recalcTimestamp=recalc_timestamp
        )

    def _init_tables(self) -> None:
        """
        Initialize all font table attributes to None. This method sets up the initial state
        for each table in the font, ensuring that they are ready to be loaded when accessed.

        Before the wrappers are dropped, their modified state is stored in the font, so that
        ``is_modified`` survives a reload.
        """
        self._store_tables_state()
        self._cff: CFFTable | None = None
        self._cmap: CmapTable | None = None
        self._fvar: FvarTable | None = None
        self._gdef: GdefTable | None = None
        self._glyf: GlyfTable | None = None
        self._gsub: GsubTable | None = None
        self._head: HeadTable | None = None
        self._hhea: HheaTable | None = None
        self._hmtx: HmtxTable | None = None
        self._kern: KernTable | None = None
        self._name: NameTable | None = None
        self._os_2: OS2Table | None = None
        self._post: PostTable | None = None

    def _loaded_tables(self) -> list[DefaultTbl]:
        """Return the table wrappers that have been loaded."""
        tables = (getattr(self, attr, None) for attr, _ in TABLES_LOOKUP.values())
        return [table for table in tables if table is not None]

    def _store_tables_state(self) -> None:
        """Store the modified state of the loaded table wrappers in the font."""
        if any(table.is_modified for table in self._loaded_tables()):
            self._modified = True

    def _reset_table(self, table_tag: str) -> None:
        """
        Drop the wrapper of a table that has been replaced in the ``TTFont``, storing its modified
        state first.
        """
        table_attr, _ = TABLES_LOOKUP[table_tag]
        table = getattr(self, table_attr, None)
        if table is not None and table.is_modified:
            self._modified = True
        setattr(self, table_attr, None)

    def _replace_ttfont(self, value: TTFont, modified: bool) -> None:
        """
        Replace the ``TTFont`` object and drop the table wrappers bound to the old one.

        The new ``TTFont`` takes the ``recalcBBoxes`` and ``recalcTimestamp`` options of the old
        one, so that the save options chosen when the font was opened still apply.

        :param value: The new ``TTFont`` object.
        :param modified: Whether the replacement is a modification of the font (``False`` for a
            plain reload).
        """
        old = getattr(self, "_ttfont", None)
        if old is not None and old is not value:
            # The save options belong to the font, not to the TTFont that holds it.
            value.recalcBBoxes = old.recalcBBoxes
            value.recalcTimestamp = old.recalcTimestamp
        self._init_tables()
        self._ttfont = value
        if modified:
            self._modified = True
        self.flags = StyleFlags(self)

    @property
    def is_modified(self) -> bool:
        """
        ``True`` if the font has been modified since it was loaded.

        The font is modified if any loaded table wrapper reports a modification (see
        :attr:`foundrytools_cli.lib.core.tables.default.DefaultTbl.is_modified`), if
        :meth:`mark_modified` was called, or if a ``Font`` method that changes the font reported a
        change. The state survives :meth:`reload`.

        :return: Whether the font has been modified.
        :rtype: bool
        """
        return self._modified or any(table.is_modified for table in self._loaded_tables())

    def _table_tags(self) -> set[str]:
        return set(self.ttfont.keys()) - {"GlyphOrder"}

    def changes(self) -> dict[str, list[str]]:
        """
        Describe how the font changed since it was loaded, table by table: tables added or
        removed, and for the tables changed through their wrappers (``font.t_os_2``...) the values
        changed (``usWeightClass: 400 -> 500``), or only ``changed`` for the tables that are not
        compared value by value (``CFF``, ``glyf``, ``GSUB``, ``GDEF``).

        Changes made to ``font.ttfont`` directly, or before the ``TTFont`` was replaced, are not
        described: then a ``"*"`` entry says that the font changed.

        :return: The lines of each table tag, sorted by tag; empty if nothing changed.
        """
        tags = self._table_tags()
        report: dict[str, list[str]] = {}
        for tag in sorted(tags - self._initial_tags):
            report[tag] = ["added"]
        for tag in sorted(self._initial_tags - tags):
            report[tag] = ["removed"]
        for table in self._loaded_tables():
            tag = table.table.tableTag
            if tag not in report:
                lines = table.changes()
                if lines:
                    report[tag] = lines
        if not report and self.is_modified:
            report["*"] = ["changed"]
        return dict(sorted(report.items()))

    def mark_modified(self) -> None:
        """Flag the font as modified, e.g. after changing ``self.ttfont`` directly."""
        self._modified = True

    def _mark_if(self, result: _R) -> _R:
        """Flag the font as modified if ``result`` is truthy, and return ``result``."""
        if result:
            self._modified = True
        return result

    def _get_table(self, table_tag: str):  # type: ignore
        table_attr, table_cls = TABLES_LOOKUP[table_tag]
        if getattr(self, table_attr) is None:
            if self.ttfont.get(table_tag) is None:
                raise KeyError(f"The '{table_tag}' table is not present in the font")
            setattr(self, table_attr, table_cls(self.ttfont))
        table = getattr(self, table_attr)
        if table is None:
            raise KeyError(f"An error occurred while loading the '{table_tag}' table")
        return table

    def __enter__(self) -> "Font":
        return self

    def __exit__(
        self,
        exc_type: type | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        self.close()

    def __repr__(self) -> str:
        return f"<Font: ttfont={self.ttfont}, file={self.file}, bytesio={self.bytesio}>"

    @property
    def file(self) -> Path | None:
        """
        A property with both getter and setter methods for the file path of the font. If the font
        was loaded from a file, this property will return the file path. If the font was loaded from
        a ``BytesIO`` object or a ``TTFont`` object, this property will return ``None``.

        :return: The file path of the font, if any.
        :rtype: Optional[Path]
        """
        return self._file

    @file.setter
    def file(self, value: str | Path) -> None:
        """
        Set the file path of the font.

        :param value: The file path of the font.
        :type value: Path
        """
        if isinstance(value, str):
            value = Path(value)
        self._file = value

    @property
    def bytesio(self) -> BytesIO | None:
        """
        A property with both getter and setter methods for the ``BytesIO`` object of the font. If
        the font was loaded from a ``BytesIO`` object, this property will return the ``BytesIO``
        object. If the font was loaded from a file or a ``TTFont`` object, this property will return
        ``None``.

        :return: The ``BytesIO`` object of the font, if any.
        :rtype: Optional[BytesIO]
        """
        return self._bytesio

    @bytesio.setter
    def bytesio(self, value: BytesIO) -> None:
        """
        Set the ``BytesIO`` object of the font.

        :param value: The ``BytesIO`` object of the font.
        :type value: BytesIO
        """
        self._bytesio = value

    @property
    def ttfont(self) -> TTFont:
        """
        A property with both getter and setter methods for the underlying ``TTFont`` object of the
        font.

        :return: The ``TTFont`` object of the font.
        :rtype: TTFont
        """
        return self._ttfont

    @ttfont.setter
    def ttfont(self, value: TTFont) -> None:
        """
        Set the underlying ``TTFont`` object of the font.

        The table wrappers bound to the old ``TTFont`` are dropped and the font is flagged as
        modified.

        Args:
            value: The ``TTFont`` object of the font.
        """
        self._replace_ttfont(value, modified=True)

    @property
    def t_cff_(self) -> CFFTable:
        """
        The ``CFF`` table wrapper.

        :return: The loaded ``CFFTable``.
        :rtype: CFFTable
        """
        return self._get_table(const.T_CFF)

    @property
    def t_cmap(self) -> CmapTable:
        """
        The ``cmap`` table wrapper.

        :return: The loaded ``CmapTable``.
        :rtype: CmapTable
        """
        return self._get_table(const.T_CMAP)

    @property
    def t_fvar(self) -> FvarTable:
        """
        The ``fvar`` table wrapper.

        :return: The loaded ``FvarTable``.
        :rtype: FvarTable
        """
        return self._get_table(const.T_FVAR)

    @property
    def t_gdef(self) -> GdefTable:
        """
        The ``GDEF`` table wrapper.

        :return: The loaded ``GdefTable``.
        :rtype: GdefTable
        """
        return self._get_table(const.T_GDEF)

    @property
    def t_glyf(self) -> GlyfTable:
        """
        The ``glyf`` table wrapper.

        :return: The loaded ``GlyfTable``.
        :rtype: GlyfTable
        """
        return self._get_table(const.T_GLYF)

    @property
    def t_gsub(self) -> GsubTable:
        """
        The ``GSUB`` table wrapper.

        :return: The loaded ``GsubTable``.
        :rtype: GsubTable
        """
        return self._get_table(const.T_GSUB)

    @property
    def t_head(self) -> HeadTable:
        """
        The ``head`` table wrapper.

        :return: The loaded ``HeadTable``.
        :rtype: HeadTable
        """
        return self._get_table(const.T_HEAD)

    @property
    def t_hhea(self) -> HheaTable:
        """
        The ``hhea`` table wrapper.

        :return: The loaded ``HheaTable``.
        :rtype: HheaTable
        """
        return self._get_table(const.T_HHEA)

    @property
    def t_hmtx(self) -> HmtxTable:
        """
        The ``hmtx`` table wrapper.

        :return: The loaded ``HmtxTable``.
        :rtype: HmtxTable
        """
        return self._get_table(const.T_HMTX)

    @property
    def t_kern(self) -> KernTable:
        """
        The ``kern`` table wrapper.

        :return: The loaded ``KernTable``.
        :rtype: KernTable
        """
        return self._get_table(const.T_KERN)

    @property
    def t_name(self) -> NameTable:
        """
        The ``name`` table wrapper.

        :return: The loaded ``NameTable``.
        :rtype: NameTable
        """
        return self._get_table(const.T_NAME)

    @property
    def t_os_2(self) -> OS2Table:
        """
        The ``OS/2`` table wrapper.

        :return: The loaded ``OS2Table``.
        :rtype: OS2Table
        """
        return self._get_table(const.T_OS_2)

    @property
    def t_post(self) -> PostTable:
        """
        The ``post`` table wrapper.

        :return: The loaded ``PostTable``.
        :rtype: PostTable
        """
        return self._get_table(const.T_POST)

    @property
    def is_ps(self) -> bool:
        """
        A read-only property for checking if the font has PostScript outlines. The font has
        PostScript outlines if the ``sfntVersion`` attribute of the ``TTFont`` object is ``OTTO``.

        :return: ``True`` if the font sfntVersion is ``OTTO``, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.sfntVersion == const.PS_SFNT_VERSION

    @property
    def is_cff(self) -> bool:
        """
        A read-only property for checking if the font has a ``CFF`` table. Variable PostScript
        fonts have a ``CFF2`` table instead: ``is_ps`` is ``True`` for them, ``is_cff`` is not.

        :return: ``True`` if the font has a ``CFF`` table, ``False`` otherwise.
        :rtype: bool
        """
        return const.T_CFF in self.ttfont

    @property
    def is_tt(self) -> bool:
        """
        A read-only property for checking if the font has TrueType outlines. The font has TrueType
        outlines if the ``sfntVersion`` attribute of the ``TTFont`` object is ``\0\1\0\0``.

        :return: ``True`` if the font sfntVersion is ``\0\1\0\0``, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.sfntVersion == const.TT_SFNT_VERSION

    @property
    def is_woff(self) -> bool:
        """
        A read-only property for checking if the font is a WOFF font. The font is a WOFF font if the
        ``flavor`` attribute of the ``TTFont`` object is ``woff``.

        :return: ``True`` if the font flavor is ``woff``, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.flavor == const.WOFF_FLAVOR

    @property
    def is_woff2(self) -> bool:
        """
        A read-only property for checking if the font is a WOFF2 font. The font is a WOFF2 font if
        the ``flavor`` attribute of the ``TTFont`` object is ``woff2``.

        :return: ``True`` if the font flavor is ``woff2``, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.flavor == const.WOFF2_FLAVOR

    @property
    def is_sfnt(self) -> bool:
        """
        A read-only property for checking if the font is an SFNT font. The font is an SFNT font if
        the ``flavor`` attribute of the ``TTFont`` object is ``None``.

        :return: ``True`` if the font flavor is ``None``, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.flavor is None

    @property
    def is_static(self) -> bool:
        """
        A read-only property for checking if the font is a static font. The font is a static font if
        the ``TTFont`` object does not have a ``fvar`` table.

        :return: ``True`` if the font does not have a ``fvar`` table, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.get(const.T_FVAR) is None

    @property
    def is_variable(self) -> bool:
        """
        A read-only property for checking if the font is a variable font. The font is a variable
        font if the ``TTFont`` object has a ``fvar`` table.

        :return: ``True`` if the font has a ``fvar`` table, ``False`` otherwise.
        :rtype: bool
        """
        return self.ttfont.get(const.T_FVAR) is not None

    def save(
        self,
        file: str | Path | BytesIO,
        reorder_tables: bool | None = True,
    ) -> None:
        """
        Save the font to a file.

        :param file: The file path or ``BytesIO`` object to save the font to.
        :type file: Union[str, Path, BytesIO]
        :param reorder_tables: If ``True`` (the default), reorder the tables, sorting them by tag
            (recommended by the OpenType specification). If ``False``, retain the original order.
            If ``None``, reorder by table dependency (fastest).
        :type reorder_tables: Optional[bool]
        """
        self.ttfont.save(file, reorderTables=reorder_tables)

    def close(self) -> None:
        """Close the font and delete the temporary file."""
        self.ttfont.close()
        if self.bytesio:
            self.bytesio.close()

    def reload(self) -> None:
        """Reload the font by saving it to a temporary stream and then loading it back."""
        recalc_bboxes = self.ttfont.recalcBBoxes
        recalc_timestamp = self.ttfont.recalcTimestamp
        buf = BytesIO()
        _save_keeping_timestamp(self.ttfont, buf)
        buf.seek(0)
        self._replace_ttfont(
            TTFont(buf, recalcBBoxes=recalc_bboxes, recalcTimestamp=recalc_timestamp),
            modified=False,
        )
        buf.close()

    def rebuild(self) -> None:
        """Rebuild the font by saving it as XML to a temporary stream and then loading it back."""
        recalc_bboxes = self.ttfont.recalcBBoxes
        recalc_timestamp = self.ttfont.recalcTimestamp
        buf = BytesIO()
        self.ttfont.saveXML(buf)
        buf.seek(0)
        ttfont = TTFont(recalcBBoxes=recalc_bboxes, recalcTimestamp=recalc_timestamp)
        ttfont.importXML(buf)
        # A web font stays a web font: the XML doesn't keep the flavor.
        ttfont.flavor = self.ttfont.flavor
        ttfont.flavorData = self.ttfont.flavorData
        self._replace_ttfont(ttfont, modified=True)
        buf.close()

    def get_file_ext(self) -> str:
        """
        Get the real extension of the font (e.g., ``.otf``, ``.ttf``, ``.woff``, ``.woff2``).

        :return: The real extension of the font.
        :rtype: str
        """

        # Order of if statements is important.
        # WOFF and WOFF2 must be checked before OTF and TTF.
        if self.is_woff:
            return const.WOFF_EXTENSION
        if self.is_woff2:
            return const.WOFF2_EXTENSION
        if self.is_ps:
            return const.OTF_EXTENSION
        if self.is_tt:
            return const.TTF_EXTENSION
        raise ValueError("Unknown font type.")

    def get_file_path(
        self,
        file: Path | None = None,
        output_dir: Path | None = None,
        overwrite: bool = True,
        extension: str | None = None,
        suffix: str = "",
    ) -> Path:
        """
        Get the output file for a ``Font`` object. If ``output_dir`` is not specified, the output
        file will be saved in the same directory as the input file. It the output file exists and
        ``overwrite`` is ``False``, file name will be incremented by adding a number preceded by '#'
        before the extension until a non-existing file name is found. If ``suffix`` is specified, it
        will be appended to the file name. If the suffix is already present, it will be removed
        before adding it again.

        :param file: The file name to use for the output file.
        :type file: Optional[Path]
        :param output_dir: The output directory.
        :type output_dir: Optional[Path]
        :param overwrite: If ``True``, overwrite the output file if it exists. If ``False``,
            increment the file name until a non-existing file name is found.
        :type overwrite: bool
        :param extension: The extension of the output file. If not specified, the extension of the
            input file will be used.
        :type extension: Optional[str]
        :param suffix: The suffix to add to the file name.
        :type suffix: str
        :return: The output file.
        :rtype: Path
        """

        if file is None and self.file is None:
            raise ValueError(
                "Cannot get output file for a BytesIO object without providing a file name."
            )

        file = file or self.file
        if not isinstance(file, Path):
            raise ValueError("File must be a Path object.")

        out_dir = output_dir or file.parent
        extension = extension or self.get_file_ext()
        # The name is taken as it is: a dot in it ("Font 1.5 Regular") does not start an extension.
        stem = file.stem
        # The extensions that earlier conversions put at the end of the name are removed, so that
        # they are not added twice: a web font named after its outlines ('font.ttf.woff2', as
        # ft2wf names it) becomes 'font.ttf' as a desktop font, not 'font.ttf.ttf', and
        # 'font.woff2.ttf' becomes 'font.ttf.woff2' again as a web font. Without a suffix only
        # an extension of the outlines is removed, and only when the new extension is one too
        # ('font.ttf.woff2' saved as a web font keeps its name).
        web = (const.WOFF2_EXTENSION, const.WOFF_EXTENSION)
        outlines = (const.OTF_EXTENSION, const.TTF_EXTENSION)
        removable: tuple[str, ...] = ()
        if suffix != "":
            removable = outlines + web
        elif extension in outlines:
            removable = outlines
        while ext := next((e for e in removable if stem.lower().endswith(e)), None):
            stem = stem[: -len(ext)]
            if suffix == "":
                break

        out_file = output_file(stem, out_dir, extension, suffix=suffix, overwrite=overwrite)
        # Saved in place, a file keeps its name when only the case of its extension differs
        # ('FONT.TTF'), instead of becoming another file on Linux.
        if (
            overwrite
            and out_file.parent == file.parent
            and out_file.name.lower() == file.name.lower()
        ):
            out_file = file
        return out_file

    def to_woff(self) -> None:
        """Convert a font to WOFF. See :func:`foundrytools_cli.lib.core.conversion.to_woff`."""
        conversion.to_woff(self)
        self._modified = True

    def to_woff2(self) -> None:
        """Convert a font to WOFF2. See :func:`foundrytools_cli.lib.core.conversion.to_woff2`."""
        conversion.to_woff2(self)
        self._modified = True

    def to_ttf(
        self, max_err: float = 1.0, reverse_direction: bool = True, correct_contours: bool = True
    ) -> None:
        """
        Converts a PostScript font to TrueType. See
        :func:`foundrytools_cli.lib.core.conversion.to_ttf`.
        """
        conversion.to_ttf(
            self,
            max_err=max_err,
            reverse_direction=reverse_direction,
            correct_contours=correct_contours,
        )
        self._modified = True

    def to_otf(
        self, tolerance: float = 1.0, correct_contours: bool = True, simplify: int = 0
    ) -> None:
        """
        Converts a TrueType font to PostScript. See
        :func:`foundrytools_cli.lib.core.conversion.to_otf`.
        """
        conversion.to_otf(
            self, tolerance=tolerance, correct_contours=correct_contours, simplify=simplify
        )
        self._modified = True

    def ensure_postscript_name(self) -> None:
        """
        Build the PostScript name (name ID 6) from the family and subfamily names if it is missing.
        See :func:`foundrytools_cli.lib.core.conversion.ensure_postscript_name`.
        """
        if const.T_NAME in self.ttfont:
            _ = self.t_name  # load the wrapper, so that its snapshot sees the change
        conversion.ensure_postscript_name(self)

    def postscript_name_mismatch(self) -> tuple[str, str] | None:
        """
        Return the PostScript name (Windows English ``name`` ID 6) and the CFF ``FontName`` when
        they differ, which fontbakery reports as a failure; ``None`` when they match, or when the
        font has no CFF table or one of the two names.

        :rtype: tuple[str, str] | None
        """
        if not self.is_cff:
            return None
        names = self.t_cff_.table.cff.fontNames
        cff_name = names[0] if names else None
        record = self.t_name.table.getName(const.NameIds.POSTSCRIPT_NAME, 3, 1, 0x409)
        ps_name = record.toUnicode() if record is not None else None
        if cff_name is None or ps_name is None or cff_name == ps_name:
            return None
        return ps_name, cff_name

    def obfuscate_names(self) -> tuple[str, str]:
        """
        Remove the names that identify the font (name IDs 1-6 and 16-25: family, style, unique,
        full and PostScript names, version, typographic and WWS names), so that a web font does
        not reveal the original font name and cannot be installed as a desktop font once
        converted back to TTF or OTF. Browsers do not need these records: the font is named by the
        ``@font-face`` rule (the browser sanitizer, OTS, fills in placeholders).

        The legal records (copyright, trademark, manufacturer, designer, license...) and the names
        referenced by other tables (name IDs 256 and above) are kept. The CFF names, which cannot
        be empty, are replaced with hashes.

        :return: An obfuscated family name and PostScript name (hashes of the original names), to
            name the output files and the CSS ``font-family``.
        :rtype: tuple[str, str]
        """
        name_table = self.t_name
        # The raw getters return None for a missing record (the wrapper ones return "None").
        family = str(name_table.table.getBestFamilyName() or "")
        original_ps = str(name_table.table.getDebugName(6) or family)

        def digest(value: str, length: int) -> str:
            return hashlib.sha256(value.encode("utf-8")).hexdigest()[:length]

        new_family = f"f{digest(family, 10)}"
        new_ps = f"{new_family}-{digest(original_ps, 8)}"
        name_table.remove_names(name_ids=(1, 2, 3, 4, 5, 6, 16, 17, 18, 19, 20, 21, 22, 23, 24, 25))
        if const.T_CFF in self.ttfont:
            self.t_cff_.set_names(fontNames=new_ps, FullName=new_ps, FamilyName=new_family)
        return new_family, new_ps

    def get_features(self) -> tuple[str, ...]:
        """
        Return the sorted OpenType feature tags defined in the GSUB and GPOS tables.

        :return: The feature tags.
        :rtype: tuple[str, ...]
        """
        tags: set[str] = set()
        if const.T_GSUB in self.ttfont:
            tags.update(self.t_gsub.get_feature_tags())
        if "GPOS" in self.ttfont:
            feature_list = self.ttfont["GPOS"].table.FeatureList
            if feature_list is not None:
                tags.update(record.FeatureTag for record in feature_list.FeatureRecord)
        return tuple(sorted(tags))

    def to_sfnt(self) -> None:
        """Convert a font to SFNT. See :func:`foundrytools_cli.lib.core.conversion.to_sfnt`."""
        conversion.to_sfnt(self)
        self._modified = True

    def calc_italic_angle(self, min_slant: float = 2.0) -> float:
        """
        Calculates the italic angle of a font by measuring the slant of the glyph of 'H' (U+0048).
        See :func:`foundrytools_cli.lib.core.glyphs.calc_italic_angle`.
        """
        return glyphs.calc_italic_angle(self, min_slant=min_slant)

    def calc_x_height(self) -> int:
        """
        Calculates the x-height from the flat top of the lowercase letters. See
        :func:`foundrytools_cli.lib.core.glyphs.calc_x_height`.
        """
        return glyphs.calc_x_height(self)

    def calc_cap_height(self) -> int:
        """
        Calculates the cap height from the flat top of the capital letters. See
        :func:`foundrytools_cli.lib.core.glyphs.calc_cap_height`.
        """
        return glyphs.calc_cap_height(self)

    def get_glyph_bounds(self, glyph_name: str) -> GlyphBounds:
        """
        Get the bounding box of a glyph. See
        :func:`foundrytools_cli.lib.core.glyphs.get_glyph_bounds`.
        """
        return glyphs.get_glyph_bounds(self, glyph_name=glyph_name)

    def get_glyph_bounds_many(self, glyph_names: set[str]) -> dict[str, GlyphBounds]:
        """
        Get the bounding box of multiple glyphs. See
        :func:`foundrytools_cli.lib.core.glyphs.get_glyph_bounds_many`.
        """
        return glyphs.get_glyph_bounds_many(self, glyph_names=glyph_names)

    def scale_upm(self, target_upm: int) -> bool:
        """
        Scale the font to the specified Units Per Em (UPM) value.

        :param target_upm: The target UPM value. Must be in the range 16 to 16384.
        :type target_upm: int
        :return: ``True`` if the font was scaled, ``False`` if it already has that UPM.
        :rtype: bool
        """

        if target_upm < const.MIN_UPM or target_upm > const.MAX_UPM:
            raise ValueError(
                f"units_per_em must be in the range {const.MIN_UPM} to {const.MAX_UPM}."
            )

        if self.t_head.units_per_em == target_upm:
            return False

        scale_upem(self.ttfont, new_upem=target_upm)
        self._modified = True
        return True

    def correct_contours(
        self,
        remove_hinting: bool = True,
        ignore_errors: bool = True,
        remove_unused_subroutines: bool = True,
        min_area: int = 25,
    ) -> set[str]:
        """
        Correct the contours of a font by removing overlaps and tiny paths and correcting the
        direction of contours. See :func:`foundrytools_cli.lib.core.glyphs.correct_contours`.
        """
        return glyphs.correct_contours(
            self,
            remove_hinting=remove_hinting,
            ignore_errors=ignore_errors,
            remove_unused_subroutines=remove_unused_subroutines,
            min_area=min_area,
        )

    def add_extremes(self, remove_hinting: bool = True, tolerance: float = 1) -> set[str]:
        """
        Add points at the horizontal and vertical extrema of the curves. Composite glyphs in
        TrueType fonts are not modified. See :func:`foundrytools_cli.lib.core.glyphs.add_extremes`.
        """
        return glyphs.add_extremes(self, remove_hinting=remove_hinting, tolerance=tolerance)

    def simplify_contours(self, tolerance: float = 1, remove_hinting: bool = True) -> set[str]:
        """
        Simplify the contours, keeping extrema and corners. See
        :func:`foundrytools_cli.lib.core.glyphs.simplify_contours`.
        """
        return glyphs.simplify_contours(self, tolerance=tolerance, remove_hinting=remove_hinting)

    def remove_glyphs(
        self,
        glyph_names_to_remove: set[str] | None = None,
        glyph_ids_to_remove: set[int] | None = None,
    ) -> set[str]:
        """
        Removes glyphs from the font using the fontTools subsetter. See
        :func:`foundrytools_cli.lib.core.glyphs.remove_glyphs`.
        """
        return self._mark_if(
            glyphs.remove_glyphs(
                self,
                glyph_names_to_remove=glyph_names_to_remove,
                glyph_ids_to_remove=glyph_ids_to_remove,
            )
        )

    def find_unreachable_glyphs(self) -> set[str]:
        """
        Finds the glyphs not reachable from the cmap or from the OpenType features, without
        changing the font. See :func:`foundrytools_cli.lib.core.glyphs.find_unreachable_glyphs`.
        """
        return glyphs.find_unreachable_glyphs(self)

    def remove_unused_glyphs(self) -> set[str]:
        """
        Remove glyphs that are not reachable by Unicode values or by substitution rules in the font.
        See :func:`foundrytools_cli.lib.core.glyphs.remove_unused_glyphs`.
        """
        return self._mark_if(glyphs.remove_unused_glyphs(self))

    def rename_glyph(self, old_name: str, new_name: str) -> bool:
        """
        Rename a single glyph in the font. See
        :func:`foundrytools_cli.lib.core.glyphs.rename_glyph`.
        """
        return self._mark_if(glyphs.rename_glyph(self, old_name=old_name, new_name=new_name))

    def rename_glyphs(self, new_glyph_order: list[str]) -> bool:
        """
        Rename the glyphs in the font based on the new glyph order. See
        :func:`foundrytools_cli.lib.core.glyphs.rename_glyphs`.
        """
        return self._mark_if(glyphs.rename_glyphs(self, new_glyph_order=new_glyph_order))

    def set_production_names(self, store_names: bool = False) -> list[tuple[str, str]]:
        """
        Set the production names for the glyphs in the font. See
        :func:`foundrytools_cli.lib.core.glyphs.set_production_names`.
        """
        return self._mark_if(glyphs.set_production_names(self, store_names=store_names))

    def sort_glyphs(
        self, sort_by: Literal["unicode", "alphabetical", "cannedDesign"] = "unicode"
    ) -> bool:
        """
        Reorder the glyphs based on the Unicode values, alphabetical order, or canned design order.
        See :func:`foundrytools_cli.lib.core.glyphs.sort_glyphs`.
        """
        return self._mark_if(glyphs.sort_glyphs(self, sort_by=sort_by))

    def subroutinize(self) -> bool:
        """
        Subroutinize the CFF table of a font. See
        :func:`foundrytools_cli.lib.core.glyphs.subroutinize`.
        """
        result = glyphs.subroutinize(self)
        # cffsubr replaces the CFF table: drop the wrapper bound to the old one.
        self._reset_table(const.T_CFF)
        self._modified = True
        return result

    def desubroutinize(self) -> bool:
        """
        Desubroutinize the CFF table of a font. See
        :func:`foundrytools_cli.lib.core.glyphs.desubroutinize`.
        """
        result = glyphs.desubroutinize(self)
        # cffsubr replaces the CFF table: drop the wrapper bound to the old one.
        self._reset_table(const.T_CFF)
        self._modified = True
        return result

    def del_table(self, table_tag: str) -> bool:
        """
        Delete a table from the font.

        :param table_tag: The table tag.
        :type table_tag: str
        """
        if table_tag not in self.ttfont:
            return False

        # ``del`` removes the table whether it has been loaded or not; popping it from
        # ``reader.tables`` alone leaves a loaded table in the font.
        del self.ttfont[table_tag]
        if table_tag in TABLES_LOOKUP:
            self._reset_table(table_tag)
        self._modified = True
        return True
