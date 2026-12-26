"""
Fonts made from another one by its substitution features: with some features always on
(:func:`freeze_features`), or without them (:func:`remove_features`), with a family name of their
own (:func:`append_family_suffix`).

They are for the applications that do not support a feature: a family ``Haultin SC``, where the
small letters are the small caps of ``Haultin``, has them everywhere.
"""

import logging
import re
from collections.abc import Collection, Iterable, Iterator
from pathlib import Path
from typing import Any

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables._n_a_m_e import NameRecord

from foundrytools_cli.lib.batch import SaveOptions
from foundrytools_cli.lib.core.font import Font
from foundrytools_cli.lib.core.tables.gsub import remove_feature_records
from foundrytools_cli.lib.utils.output_files import claim_output, output_file
from foundrytools_cli.lib.utils.ps_names import (
    postscript_name_dropped,
    postscript_name_error,
    to_ascii,
)

__all__ = [
    "append_family_suffix",
    "count_frozen_characters",
    "file_stem_with_suffix",
    "freeze_features",
    "frozen_glyphs",
    "has_reserved_font_name",
    "remove_features",
    "save_variant",
    "unfreezable_lookups",
]

logger = logging.getLogger(__name__)

_SINGLE, _ALTERNATE = 1, 3
_EXTENSION = 7
#: The cmap format of the variation sequences: it has no characters of its own.
_VARIATION_SEQUENCES = 14
#: The feature that lists the alternates of the other features.
_ALL_ALTERNATES = "aalt"
#: The longest family name (nameID 1) that Word reads on Windows.
_MAX_FAMILY_NAME = 31


def _feature_tags(ttfont: TTFont, table_tag: str) -> set[str]:
    feature_list = ttfont[table_tag].table.FeatureList if table_tag in ttfont else None
    return {r.FeatureTag for r in feature_list.FeatureRecord} if feature_list else set()


def _lookups(ttfont: TTFont, feature_tags: Collection[str]) -> list[Any]:
    """
    The ``GSUB`` lookups of some features, in the order they are applied: those of the default
    language of each script. The forms of a single language are not the ones a font without the
    feature should have; they count only for a feature that no default language has.
    """
    if "GSUB" not in ttfont or not ttfont["GSUB"].table.FeatureList:
        return []
    table = ttfont["GSUB"].table
    records = table.FeatureList.FeatureRecord
    default = {
        index
        for script_record in table.ScriptList.ScriptRecord
        if script_record.Script.DefaultLangSys is not None
        for index in script_record.Script.DefaultLangSys.FeatureIndex
    }
    indices: set[int] = set()
    for tag in feature_tags:
        found = [i for i, record in enumerate(records) if record.FeatureTag == tag]
        for i in [i for i in found if i in default] or found:
            indices.update(records[i].Feature.LookupListIndex)
    return [table.LookupList.Lookup[i] for i in sorted(indices)]


def _subtables(lookup: Any) -> Iterator[tuple[int, Any]]:
    """The subtables of a lookup with their type, those of the extensions included."""
    for subtable in lookup.SubTable:
        if lookup.LookupType == _EXTENSION:
            yield subtable.ExtensionLookupType, subtable.ExtSubTable
        else:
            yield lookup.LookupType, subtable


def _one_to_one(lookup: Any) -> dict[str, str]:
    """The glyph that a lookup puts in the place of another one, whatever is around it."""
    found: dict[str, str] = {}
    for kind, subtable in _subtables(lookup):
        if kind == _SINGLE:
            pairs = subtable.mapping.items()
        elif kind == _ALTERNATE:
            # A feature turned on gives the first of the alternates.
            pairs = [(glyph, others[0]) for glyph, others in subtable.alternates.items() if others]
        else:
            continue
        for glyph, other in pairs:
            found.setdefault(glyph, other)
    return found


def frozen_glyphs(ttfont: TTFont, feature_tags: Collection[str]) -> dict[str, str]:
    """
    The glyphs that some ``GSUB`` features change, one with another, all of them turned on.

    :param ttfont: The font.
    :param feature_tags: The tags of the features.
    :return: The glyphs, and those that take their place.
    """
    swaps = [_one_to_one(lookup) for lookup in _lookups(ttfont, feature_tags)]
    result: dict[str, str] = {}
    for glyph in {glyph for swap in swaps for glyph in swap}:
        other = glyph
        for swap in swaps:
            other = swap.get(other, other)
        if other != glyph:
            result[glyph] = other
    return result


def count_frozen_characters(ttfont: TTFont, feature_tags: Collection[str]) -> int:
    """
    How many characters of the font get another glyph with some features always on.

    :param ttfont: The font.
    :param feature_tags: The tags of the features.
    :return: The number of characters.
    """
    swaps = frozen_glyphs(ttfont, feature_tags)
    return sum(1 for glyph in (ttfont.getBestCmap() or {}).values() if glyph in swaps)


def unfreezable_lookups(ttfont: TTFont, feature_tags: Collection[str]) -> int:
    """
    How many lookups of some features do more than put a glyph in the place of another one
    (ligatures, fractions, what depends on the glyphs around): a font can't have them always on.

    :param ttfont: The font.
    :param feature_tags: The tags of the features.
    :return: The number of lookups.
    """
    return sum(
        1
        for lookup in _lookups(ttfont, feature_tags)
        if any(kind not in (_SINGLE, _ALTERNATE) for kind, _ in _subtables(lookup))
    )


def _drop_features(font: Font, feature_tags: Iterable[str], tables: Iterable[str]) -> bool:
    """Take features away from some layout tables, and from their languages."""
    tags = set(feature_tags)
    changed = False
    for table_tag in tables:
        if not tags & _feature_tags(font.ttfont, table_tag):
            continue
        table = font.ttfont[table_tag].table
        records = table.FeatureList.FeatureRecord
        remove_feature_records(
            table, {i for i, record in enumerate(records) if record.FeatureTag in tags}
        )
        changed = True
    if changed:
        font.mark_modified()
    return changed


def _remove_leftover_glyphs(font: Font) -> set[str]:
    # What aalt lists is in the other features too: alone it would keep the glyphs of those gone.
    _drop_features(font, [_ALL_ALTERNATES], ["GSUB"])
    return font.remove_unused_glyphs()


def freeze_features(font: Font, feature_tags: Collection[str], keep_glyphs: bool = False) -> int:
    """
    Make some ``GSUB`` features always on: each character gets the glyph that the features give
    it, and the features, with nothing left to do, are removed.

    Only the substitutions of a glyph with another one can be always on (see
    :func:`unfreezable_lookups`). The kerning and the other features work on the new glyphs, as
    they do when an application turns the features on.

    :param font: The font.
    :param feature_tags: The tags of the features. The font must have them all.
    :param keep_glyphs: Keep the glyphs that no character and no feature reaches any more.
    :return: The number of characters that changed glyph; with ``0`` the font is not changed.
    :raises ValueError: If the font does not have one of the features.
    """
    missing = sorted(set(feature_tags) - _feature_tags(font.ttfont, "GSUB"))
    if missing or not feature_tags:
        raise ValueError(f"Feature not found: {', '.join(missing)}")
    count = count_frozen_characters(font.ttfont, feature_tags)
    if not count:
        return 0
    swaps = frozen_glyphs(font.ttfont, feature_tags)
    for subtable in font.ttfont["cmap"].tables:
        if subtable.format != _VARIATION_SEQUENCES:
            subtable.cmap = {
                codepoint: swaps.get(glyph, glyph) for codepoint, glyph in subtable.cmap.items()
            }
    font.mark_modified()
    _drop_features(font, feature_tags, ["GSUB"])
    if not keep_glyphs:
        _remove_leftover_glyphs(font)
    return count


def remove_features(font: Font, feature_tags: Collection[str], keep_glyphs: bool = False) -> bool:
    """
    Remove some features (``GSUB`` and ``GPOS``) and the glyphs that only they reach.

    :param font: The font.
    :param feature_tags: The tags of the features; those that the font does not have are ignored.
    :param keep_glyphs: Keep the glyphs that no character and no feature reaches any more.
    :return: ``True`` if the font has one of the features, ``False`` if it was not changed.
    """
    if not _drop_features(font, feature_tags, ["GSUB", "GPOS"]):
        return False
    if not keep_glyphs:
        _remove_leftover_glyphs(font)
    return True


def _postscript_suffix(suffix: str) -> str:
    plain = to_ascii(suffix)
    dropped = postscript_name_dropped(plain) + "-"
    return "".join(c for c in plain if not c.isspace() and c not in dropped)


def _hyphenated(name: str, suffix: str) -> str:
    """``Haultin-Black`` with ``SC`` is ``HaultinSC-Black``."""
    family, hyphen, style = name.partition("-")
    return f"{family}{suffix}{hyphen}{style}"


def _with_suffix(value: str, families: Iterable[str], suffix: str) -> str:
    """``Haultin Black`` with ``SC`` is ``Haultin SC Black``; at the end if no family is found."""
    for family in sorted({f for f in families if f}, key=len, reverse=True):
        if value == family or value.startswith(f"{family} "):
            return f"{family} {suffix}{value[len(family) :]}"
    return f"{value} {suffix}"


def _postscript_name_ids(ttfont: TTFont) -> set[int]:
    """The IDs of the PostScript names: of the font (6), of the instances, and their prefix (25)."""
    ids = {6, 25}
    if "fvar" in ttfont:
        ids.update(i.postscriptNameID for i in ttfont["fvar"].instances)
    return ids - {0xFFFF}


#: Typographic family, family, and WWS family.
_FAMILY_IDS = (16, 1, 21)
#: Full name, and the one of the Macintosh menus.
_FULL_NAME_IDS = (4, 18)
_UNIQUE_ID = 3


def append_family_suffix(font: Font, suffix: str) -> None:
    """
    Give a font a family of its own: ``Haultin`` with the suffix ``SC`` becomes ``Haultin SC``,
    and the styles keep their names.

    The suffix goes after the name of the family in the family names (nameID 1, 16 and 21), the
    full names (4 and 18), the PostScript names (6, 25 and those of the instances, without
    spaces), the unique ID (3) and the names of the ``CFF`` table.

    :param font: The font.
    :param suffix: The suffix.
    :raises ValueError: If the suffix has no character that a PostScript name can have, or the new
        PostScript name is not valid. The font is not changed.
    """
    suffix = " ".join(suffix.split())
    ps_suffix = _postscript_suffix(suffix)
    if not ps_suffix:
        raise ValueError(f"'{suffix}': a suffix needs a letter or a digit")
    names = font.ttfont["name"].names
    ps_ids = _postscript_name_ids(font.ttfont)
    errors = (
        postscript_name_error(_hyphenated(record.toUnicode(), ps_suffix))
        for record in names
        if record.nameID in ps_ids
    )
    if error := next(filter(None, errors), None):
        raise ValueError(error)

    old = {(r.platformID, r.langID, r.nameID): r.toUnicode() for r in names}
    families = {value for key, value in old.items() if key[2] in _FAMILY_IDS}
    for record in names:
        value = record.toUnicode()

        def same_language(name_id: int, record: NameRecord = record) -> str:
            own = old.get((record.platformID, record.langID, name_id))
            return own or old.get((3, 0x409, name_id), "")

        ps_name = same_language(6)
        if record.nameID in ps_ids:
            record.string = _hyphenated(value, ps_suffix)
        elif record.nameID == _UNIQUE_ID:
            new = value.replace(ps_name, _hyphenated(ps_name, ps_suffix)) if ps_name else value
            record.string = new if new != value else f"{value};{ps_suffix}"
        elif record.nameID in _FULL_NAME_IDS and value == ps_name and "-" in value:
            record.string = _hyphenated(value, ps_suffix)
        elif record.nameID in _FAMILY_IDS + _FULL_NAME_IDS:
            # The typographic family first: the nameID 1 of a Black ("Haultin Black") has the
            # style in it.
            typographic = same_language(16)
            found = {typographic} if typographic and value.startswith(typographic) else families
            record.string = _with_suffix(value, found, suffix)
    _warn_long_family(font.ttfont)
    font.mark_modified()
    _append_cff_suffix(font, families, suffix, ps_suffix)


def _warn_long_family(ttfont: TTFont) -> None:
    family = ttfont["name"].getName(1, 3, 1, 0x409)
    if family is not None and len(family.toUnicode()) > _MAX_FAMILY_NAME:
        logger.warning(
            f"The family name '{family.toUnicode()}' (nameID 1) has over {_MAX_FAMILY_NAME} "
            "characters: Word on Windows does not read the rest"
        )


def _append_cff_suffix(font: Font, families: set[str], suffix: str, ps_suffix: str) -> None:
    if "CFF " not in font.ttfont:
        return
    top_dict = font.t_cff_.top_dict
    plain = to_ascii(suffix)
    plain = plain if plain.isascii() else ps_suffix
    family, full = getattr(top_dict, "FamilyName", None), getattr(top_dict, "FullName", None)
    found = {family} if family else families
    font.t_cff_.set_names(
        fontNames=_hyphenated(font.t_cff_.table.cff.fontNames[0], ps_suffix),
        FamilyName=_with_suffix(family, found, plain) if family else None,
        FullName=(_with_suffix(full, found, plain)) if full else None,
    )


def has_reserved_font_name(ttfont: TTFont) -> bool:
    """
    ``True`` if the copyright or the license of a font keeps its name for the original (an OFL
    ``with Reserved Font Name``): a changed font can't be distributed with that name.

    :param ttfont: The font.
    """
    if "name" not in ttfont:
        return False
    texts = (ttfont["name"].getDebugName(name_id) or "" for name_id in (0, 13))
    return any(re.search(r"with\s+reserved\s+font\s+name", text, re.IGNORECASE) for text in texts)


def file_stem_with_suffix(stem: str, suffix: str) -> str:
    """
    The name of a file with the suffix of its family: ``Haultin-Black`` is ``HaultinSC-Black``.

    :param stem: The name of the file, without its extension.
    :param suffix: The suffix of the family.
    :return: The name of the new file, without its extension.
    """
    if "-" in stem:
        return _hyphenated(stem, _postscript_suffix(suffix))
    # A web font named after its outlines ("Haultin.otf.woff2").
    name, outlines = re.fullmatch(r"(.*?)(\.[ot]tf)?", stem, re.IGNORECASE | re.DOTALL).groups()  # type: ignore[union-attr]
    return f"{name}{_postscript_suffix(suffix)}{outlines or ''}"


def save_variant(font: Font, options: SaveOptions, suffix: str = "") -> Path:
    """
    Save a font made from the one in its file as a new file, never over the original.

    :param font: The font.
    :param options: The save options; ``suffix`` of the options is not used.
    :param suffix: The suffix of the family, that the name of the file gets too (see
        :func:`file_stem_with_suffix`). Without it the font needs another folder.
    :return: The new file (in a dry run, the one that would be written).
    :raises ValueError: If the new file would be the original one, or the font has no file.
    """
    if font.file is None:
        raise ValueError("The font was not read from a file.")
    stem = file_stem_with_suffix(font.file.stem, suffix) if suffix.strip() else font.file.stem
    folder = options.output_dir or font.file.parent
    path = output_file(stem, folder, font.get_file_ext(), overwrite=True)
    if path.exists() and path.samefile(font.file):
        raise ValueError(f"{path.name} is the original font: it is not overwritten")
    path = output_file(stem, folder, font.get_file_ext(), overwrite=options.overwrite)
    path = claim_output(path, overwrite=options.overwrite)
    if not options.dry_run:
        path.parent.mkdir(parents=True, exist_ok=True)
        font.save(path, reorder_tables=options.reorder_tables)
    return path
