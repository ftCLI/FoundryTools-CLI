import copy
import logging
import re
from collections.abc import Container, Sequence
from typing import Any

from fontTools.ttLib import TTFont
from fontTools.ttLib.tables import otTables
from fontTools.ttLib.tables.G_S_U_B_ import table_G_S_U_B_

from foundrytools_cli.lib.constants import T_GSUB
from foundrytools_cli.lib.core.tables.default import DefaultTbl

logger = logging.getLogger(__name__)


class GsubTable(DefaultTbl):  # pylint: disable=too-few-public-methods
    """This class extends the fontTools ``GSUB`` table."""

    track_snapshot = False

    def __init__(self, ttfont: TTFont) -> None:
        """
        Initializes the ``GSUB`` table handler.

        :param ttfont: The ``TTFont`` object.
        :type ttfont: TTFont
        """
        super().__init__(ttfont=ttfont, table_tag=T_GSUB)

    @property
    def table(self) -> table_G_S_U_B_:
        """
        The wrapped ``table_G_S_U_B_`` table object.
        """
        return self._table

    @table.setter
    def table(self, value: table_G_S_U_B_) -> None:
        """
        Wraps a new ``table_G_S_U_B_`` object.
        """
        self._table = value
        self.mark_modified()

    def get_feature_tags(self) -> set[str]:
        """
        Returns the feature tags in the font's GSUB table.

        :return: The feature tags (empty if the table has no ``FeatureList``).
        :rtype: set[str]
        """
        feature_list = self.table.table.FeatureList
        if not feature_list:
            return set()
        return {record.FeatureTag for record in feature_list.FeatureRecord}

    # Name ID fields of the FeatureParams of ssXX (UINameID) and cvXX features.
    _UI_NAME_ID_ATTRS = (
        "UINameID",
        "FeatUILabelNameID",
        "FeatUITooltipTextNameID",
        "SampleTextNameID",
    )

    def _feature_params(self) -> list[Any]:
        feature_list = self.table.table.FeatureList
        if not feature_list:
            return []
        return [
            record.Feature.FeatureParams
            for record in feature_list.FeatureRecord
            if record.Feature.FeatureParams is not None
        ]

    def get_ui_name_ids(self) -> set[int]:
        """
        Returns a set of all the UI name IDs in the font's GSUB table: the names of the stylistic
        sets (ssXX) and the label, tooltip, sample text and parameter names of the character
        variants (cvXX).

        :return: The UI name IDs.
        :rtype: set[int]
        """
        name_ids: set[int] = set()
        for params in self._feature_params():
            for attr in self._UI_NAME_ID_ATTRS:
                name_id = getattr(params, attr, 0)
                if name_id:
                    name_ids.add(name_id)
            first = getattr(params, "FirstParamUILabelNameID", 0)
            if first:
                name_ids.update(range(first, first + getattr(params, "NumNamedParameters", 0)))
        return name_ids

    def remap_ui_name_ids(self, name_ids_map: dict[int, int]) -> None:
        """
        Remap the UI name IDs in the GSUB table.

        :param name_ids_map: A dictionary with the old and new UI name IDs.
        :type name_ids_map: dict[int, int]
        """
        for params in self._feature_params():
            for attr in (*self._UI_NAME_ID_ATTRS, "FirstParamUILabelNameID"):
                old_id = getattr(params, attr, 0)
                new_id = name_ids_map.get(old_id, old_id)
                if old_id and new_id != old_id:
                    setattr(params, attr, new_id)
                    self.mark_modified()

    def rename_feature(self, feature_tag: str, new_feature_tag: str) -> bool:
        """
        Rename a GSUB feature.

        :Example:

        >>> from foundrytools_cli.lib import Font
        >>> font = Font("path/to/font.ttf")
        >>> font.t_gsub.rename_feature("smcp", "ss20")
        >>> font.save("path/to/font.ttf")

        :param feature_tag: The feature tag to rename.
        :type feature_tag: str
        :param new_feature_tag: The new feature tag.
        :type new_feature_tag: str
        :return: True if the feature was renamed, False otherwise.
        :rtype: bool
        """
        if feature_tag == new_feature_tag:
            logger.warning("Old and new feature tags are the same. No changes made.")
            return False

        if new_feature_tag in self.get_feature_tags():
            logger.warning(f"Feature tag '{new_feature_tag}' already exists. No changes made.")
            return False

        return self.merge_features([feature_tag], new_feature_tag)

    def merge_features(
        self,
        feature_tags: Sequence[str],
        new_feature_tag: str,
        keep_old: bool = False,
        ui_name_id: int | None = None,
    ) -> bool:
        """
        Give the lookups of one or more features a new feature tag.

        In each script and language system that has at least one of ``feature_tags``, a feature
        tagged ``new_feature_tag`` is added, with all the lookups of those features. With one tag
        and ``keep_old=False`` this renames the feature; with more tags it merges them, for
        applications that turn on one feature at a time (Word applies one stylistic set at a
        time: ``smcp`` and ``c2sc`` merged into ``ss20`` give small caps from both cases).

        The ``FeatureParams`` are kept only when they are valid for the new tag (a stylistic set
        name on ``ssXX``, character variant data on ``cvXX``, optical size data on ``size``).

        :param feature_tags: The tags of the features to rename or merge.
        :param new_feature_tag: The tag of the new feature. It must not be in the table yet.
        :param keep_old: Keep the old features too: the new feature is a copy.
        :param ui_name_id: The name ID of the UI name of a new stylistic set (``ssXX`` only).
        :return: ``True`` if the table changed, ``False`` if none of ``feature_tags`` is in it.
        :raises ValueError: If the new tag is already in the table, ``ui_name_id`` is given for a
            tag that is not a stylistic set, or features with feature variations would be merged.
        """
        table = self.table.table
        old_tags = set(feature_tags)
        if not old_tags & self.get_feature_tags():
            return False
        if new_feature_tag in self.get_feature_tags():
            raise ValueError(f"Feature tag '{new_feature_tag}' already exists")
        if ui_name_id is not None and not _STYLISTIC_SET.fullmatch(new_feature_tag):
            raise ValueError("A UI name can only be given to a stylistic set (ss01-ss20)")

        records = table.FeatureList.FeatureRecord
        substitutions = _feature_substitutions(table)
        new_records: dict[tuple[int, ...], int] = {}
        for lang_sys in _lang_systems(table):
            sources = tuple(i for i in lang_sys.FeatureIndex if records[i].FeatureTag in old_tags)
            if not sources:
                continue
            if sources not in new_records:
                new_records[sources] = _add_merged_record(
                    table, sources, new_feature_tag, ui_name_id, substitutions
                )
            index = new_records[sources]
            lang_sys.FeatureIndex.append(index)
            if not keep_old:
                lang_sys.FeatureIndex = [i for i in lang_sys.FeatureIndex if i not in sources]
                if lang_sys.ReqFeatureIndex in sources:
                    lang_sys.ReqFeatureIndex = index

        if not keep_old:
            remove_feature_records(
                table, {i for i, record in enumerate(records) if record.FeatureTag in old_tags}
            )
        self.mark_modified()
        self.sort_feature_records()
        return True

    def sort_feature_records(self) -> None:
        """
        Sort the feature records in the GSUB table by tag, as the OpenType specification requires.

        The script and language systems, and the feature variations, refer to the feature records
        by index: the indices are remapped to the new order.
        """
        table = self.table.table
        if not getattr(table, "FeatureList", None):
            return
        records = table.FeatureList.FeatureRecord
        order = sorted(range(len(records)), key=lambda i: records[i].FeatureTag)
        if order == list(range(len(records))):
            return
        new_index = {old: new for new, old in enumerate(order)}
        table.FeatureList.FeatureRecord = [records[i] for i in order]
        for lang_sys in _lang_systems(table):
            lang_sys.FeatureIndex = sorted(new_index[i] for i in lang_sys.FeatureIndex)
            if lang_sys.ReqFeatureIndex != 0xFFFF:
                lang_sys.ReqFeatureIndex = new_index[lang_sys.ReqFeatureIndex]
        variations = getattr(table, "FeatureVariations", None)
        for record in variations.FeatureVariationRecord if variations else ():
            substitutions = record.FeatureTableSubstitution.SubstitutionRecord
            for substitution in substitutions:
                substitution.FeatureIndex = new_index[substitution.FeatureIndex]
            substitutions.sort(key=lambda r: r.FeatureIndex)
        self.mark_modified()


def first_free_stylistic_set(used_tags: Container[str]) -> str | None:
    """
    Return the first stylistic set tag (``ss01``-``ss20``) that is not in ``used_tags``.

    For a family, give the feature tags of all its fonts, ``GSUB`` and ``GPOS``: a set must be the
    same in every style, or changing style in an application changes what the set does.

    :param used_tags: The tags already taken.
    :return: The tag, or ``None`` if all twenty are taken.
    """
    tags = (f"ss{number:02}" for number in range(1, 21))
    return next((tag for tag in tags if tag not in used_tags), None)


_STYLISTIC_SET = re.compile(r"ss(0[1-9]|1[0-9]|20)")
_CHARACTER_VARIANT = re.compile(r"cv(0[1-9]|[1-9][0-9])")


def _params_for(tag: str, params: list[Any], ui_name_id: int | None) -> Any:
    """Return the FeatureParams of a new feature, or ``None`` if none is valid for its tag."""
    if ui_name_id is not None:
        new_params = otTables.FeatureParamsStylisticSet()
        new_params.Version = 0
        new_params.UINameID = ui_name_id
        return new_params
    present = [p for p in params if p is not None]
    if len(present) != 1:
        return None
    kinds = (
        (_STYLISTIC_SET, otTables.FeatureParamsStylisticSet),
        (_CHARACTER_VARIANT, otTables.FeatureParamsCharacterVariants),
        (re.compile("size"), otTables.FeatureParamsSize),
    )
    for pattern, kind in kinds:
        if pattern.fullmatch(tag) and isinstance(present[0], kind):
            return present[0]
    logger.warning(f"The FeatureParams are not valid for '{tag}' and were not copied")
    return None


def _merged_record(
    records: list[Any], sources: tuple[int, ...], tag: str, ui_name_id: int | None
) -> Any:
    """Return a new feature record with the lookups of the ``sources`` records."""
    lookups = sorted({i for s in sources for i in records[s].Feature.LookupListIndex})
    feature = otTables.Feature()
    feature.FeatureParams = _params_for(
        tag, [records[s].Feature.FeatureParams for s in sources], ui_name_id
    )
    feature.LookupListIndex = lookups
    feature.LookupCount = len(lookups)
    record = otTables.FeatureRecord()
    record.FeatureTag = tag
    record.Feature = feature
    return record


def _add_merged_record(
    table: Any,
    sources: tuple[int, ...],
    tag: str,
    ui_name_id: int | None,
    substitutions: dict[int, list[tuple[list[Any], Any]]],
) -> int:
    """
    Append a feature record with the lookups of the ``sources`` records and return its index.

    The feature variation substitutions of a single source are copied to the new record.
    """
    if len(sources) > 1 and any(i in substitutions for i in sources):
        raise ValueError("Features with feature variations cannot be merged")
    records = table.FeatureList.FeatureRecord
    record = _merged_record(records, sources, tag, ui_name_id)
    records.append(record)
    index = len(records) - 1
    if len(sources) == 1:
        for substitution_records, substitution in substitutions.get(sources[0], ()):
            copied = copy.deepcopy(substitution)
            copied.FeatureIndex = index
            copied.Feature.FeatureParams = record.Feature.FeatureParams
            substitution_records.append(copied)
    return index


def _feature_substitutions(table: Any) -> dict[int, list[tuple[list[Any], Any]]]:
    """Map the feature indices to their feature variation substitutions (and their lists)."""
    result: dict[int, list[tuple[list[Any], Any]]] = {}
    variations = getattr(table, "FeatureVariations", None)
    for record in variations.FeatureVariationRecord if variations else ():
        substitution_records = record.FeatureTableSubstitution.SubstitutionRecord
        for substitution in substitution_records:
            result.setdefault(substitution.FeatureIndex, []).append(
                (substitution_records, substitution)
            )
    return result


def remove_feature_records(table: Any, removed: set[int]) -> None:
    """
    Remove feature records from a ``GSUB`` or ``GPOS`` table and update the indices that refer to
    the others.
    """
    if not removed:
        return
    records = table.FeatureList.FeatureRecord
    new_index: dict[int, int] = {}
    kept: list[Any] = []
    for index, record in enumerate(records):
        if index not in removed:
            new_index[index] = len(kept)
            kept.append(record)
    table.FeatureList.FeatureRecord = kept
    table.FeatureList.FeatureCount = len(kept)
    for lang_sys in _lang_systems(table):
        lang_sys.FeatureIndex = [new_index[i] for i in lang_sys.FeatureIndex if i in new_index]
        lang_sys.FeatureCount = len(lang_sys.FeatureIndex)
        if lang_sys.ReqFeatureIndex != 0xFFFF:
            lang_sys.ReqFeatureIndex = new_index.get(lang_sys.ReqFeatureIndex, 0xFFFF)
    variations = getattr(table, "FeatureVariations", None)
    for record in variations.FeatureVariationRecord if variations else ():
        substitution_table = record.FeatureTableSubstitution
        substitution_table.SubstitutionRecord = [
            r for r in substitution_table.SubstitutionRecord if r.FeatureIndex in new_index
        ]
        for substitution in substitution_table.SubstitutionRecord:
            substitution.FeatureIndex = new_index[substitution.FeatureIndex]
        substitution_table.SubstitutionCount = len(substitution_table.SubstitutionRecord)


def _lang_systems(table: Any) -> list[Any]:
    """Return all the language systems (default ones included) of a GSUB or GPOS table."""
    lang_systems = []
    if getattr(table, "ScriptList", None):
        for script_record in table.ScriptList.ScriptRecord:
            script = script_record.Script
            if script.DefaultLangSys is not None:
                lang_systems.append(script.DefaultLangSys)
            lang_systems.extend(record.LangSys for record in script.LangSysRecord)
    return lang_systems
