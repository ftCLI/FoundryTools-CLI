import logging
from typing import Any

from fontTools.ttLib import TTFont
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

        modified = False
        if hasattr(self.table.table, "FeatureList"):
            for feature_record in self.table.table.FeatureList.FeatureRecord:
                if feature_record.FeatureTag == feature_tag:
                    feature_record.FeatureTag = new_feature_tag
                    modified = True
                    self.mark_modified()

            # Sort the feature records by tag. OTS warns if they are not sorted.
            self.sort_feature_records()

        return modified

    def sort_feature_records(self) -> None:
        """Sorts the feature records in the GSUB table by tag."""
        if hasattr(self.table.table, "FeatureList"):
            records = self.table.table.FeatureList.FeatureRecord
            old_order = [id(record) for record in records]
            records.sort(key=lambda x: x.FeatureTag)
            if [id(record) for record in records] != old_order:
                self.mark_modified()
