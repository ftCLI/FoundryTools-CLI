"""``GsubTable.rename_feature`` must keep the language systems pointing at the right features."""

import shutil
from io import BytesIO
from pathlib import Path

import pytest
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont
from fontTools.varLib.featureVars import addFeatureVariations

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.core.tables.gsub import first_free_stylistic_set

FIXTURES = Path(__file__).parent.parent / "fixtures" / "fonts"


def _features_by_lang_sys(
    ttfont: TTFont,
) -> dict[tuple[str, str], dict[str, list[tuple[int, ...]]]]:
    table = ttfont["GSUB"].table
    records = table.FeatureList.FeatureRecord
    result = {}
    for script_record in table.ScriptList.ScriptRecord:
        script = script_record.Script
        systems = [("dflt", script.DefaultLangSys)]
        systems += [(r.LangSysTag, r.LangSys) for r in script.LangSysRecord]
        for lang_tag, lang_sys in systems:
            if lang_sys is None:
                continue
            features: dict[str, list[tuple[int, ...]]] = {}
            for index in lang_sys.FeatureIndex:
                record = records[index]
                features.setdefault(record.FeatureTag, []).append(
                    tuple(record.Feature.LookupListIndex)
                )
            result[(script_record.ScriptTag, lang_tag)] = features
    return result


def _reload(font: Font) -> TTFont:
    buffer = BytesIO()
    font.ttfont.save(buffer)
    buffer.seek(0)
    return TTFont(buffer)


def test_rename_feature_keeps_lang_sys_references(tmp_path: Path) -> None:
    path = tmp_path / "SourceSans3-Regular.otf"
    shutil.copy(FIXTURES / path.name, path)
    font = Font(path)
    expected = _features_by_lang_sys(font.ttfont)
    for features in expected.values():
        if "smcp" in features:
            features["ss20"] = features.pop("smcp")

    assert font.t_gsub.rename_feature("smcp", "ss20")

    saved = _reload(font)
    assert _features_by_lang_sys(saved) == expected
    tags = [r.FeatureTag for r in saved["GSUB"].table.FeatureList.FeatureRecord]
    assert tags == sorted(tags)


def test_rename_feature_remaps_feature_variations(tmp_path: Path) -> None:
    ttfont = TTFont(FIXTURES / "TestVF.ttf")
    addOpenTypeFeaturesFromString(
        ttfont,
        "feature zero { sub A by B; } zero;\nfeature salt { sub o by A; } salt;",
    )
    addFeatureVariations(ttfont, [([{"wght": (0.5, 1.0)}], {"A": "B"})], featureTag="salt")
    path = tmp_path / "vf.ttf"
    ttfont.save(path)
    font = Font(path)

    # "salt" -> "zzzz" moves the feature after "zero".
    assert font.t_gsub.rename_feature("salt", "zzzz")

    table = _reload(font)["GSUB"].table
    records = table.FeatureList.FeatureRecord
    assert [r.FeatureTag for r in records] == ["zero", "zzzz"]
    (variation,) = table.FeatureVariations.FeatureVariationRecord
    (substitution,) = variation.FeatureTableSubstitution.SubstitutionRecord
    assert records[substitution.FeatureIndex].FeatureTag == "zzzz"
    lookups = substitution.Feature.LookupListIndex
    assert set(records[1].Feature.LookupListIndex) < set(lookups)


def _font(tmp_path: Path, name: str = "SourceSans3-Regular.otf") -> Font:
    path = tmp_path / name
    shutil.copy(FIXTURES / name, path)
    return Font(path)


def test_merge_features_with_copy_keeps_the_old_features(tmp_path: Path) -> None:
    font = _font(tmp_path)
    before = _features_by_lang_sys(font.ttfont)

    assert font.t_gsub.merge_features(["smcp", "c2sc"], "ss20", keep_old=True)

    after = _features_by_lang_sys(_reload(font))
    for key, features in before.items():
        merged = {
            i for tag in ("smcp", "c2sc") for lookups in features.get(tag, []) for i in lookups
        }
        expected = dict(features)
        if merged:
            expected["ss20"] = [tuple(sorted(merged))]
        assert after[key] == expected


def test_merge_features_without_copy_removes_the_old_features(tmp_path: Path) -> None:
    font = _font(tmp_path)

    assert font.t_gsub.merge_features(["smcp", "c2sc"], "ss20")

    tags = {r.FeatureTag for r in _reload(font)["GSUB"].table.FeatureList.FeatureRecord}
    assert "ss20" in tags
    assert not tags & {"smcp", "c2sc"}


def test_merge_features_drops_params_not_valid_for_the_new_tag(tmp_path: Path) -> None:
    font = _font(tmp_path)
    records = font.ttfont["GSUB"].table.FeatureList.FeatureRecord
    assert any(r.FeatureTag == "cv01" and r.Feature.FeatureParams for r in records)

    assert font.t_gsub.rename_feature("cv01", "ss19")

    for record in _reload(font)["GSUB"].table.FeatureList.FeatureRecord:
        if record.FeatureTag == "ss19":
            assert record.Feature.FeatureParams is None


def test_merge_features_keeps_stylistic_set_names(tmp_path: Path) -> None:
    font = _font(tmp_path)
    names = {
        r.Feature.FeatureParams.UINameID
        for r in font.ttfont["GSUB"].table.FeatureList.FeatureRecord
        if r.FeatureTag == "ss01"
    }

    assert font.t_gsub.rename_feature("ss01", "ss11")

    saved = _reload(font)["GSUB"].table.FeatureList.FeatureRecord
    assert {r.Feature.FeatureParams.UINameID for r in saved if r.FeatureTag == "ss11"} == names


def test_merge_features_with_ui_name(tmp_path: Path) -> None:
    font = _font(tmp_path)
    name_id = font.t_name.add_ui_name("True Small Caps")

    assert font.t_gsub.merge_features(["smcp"], "ss20", ui_name_id=name_id)

    saved = _reload(font)
    ids = {
        r.Feature.FeatureParams.UINameID
        for r in saved["GSUB"].table.FeatureList.FeatureRecord
        if r.FeatureTag == "ss20"
    }
    assert ids == {name_id}
    assert name_id >= 256
    assert saved["name"].getDebugName(name_id) == "True Small Caps"


def test_ui_name_ignores_the_name_ids_that_are_not_valid(tmp_path: Path) -> None:
    # Font Squirrel adds a name with the ID 55555: a new name can't get the ID after it.
    font = _font(tmp_path)
    expected = font.t_name.add_ui_name("First")
    font.t_name.table.removeNames(nameID=expected)
    for name_id in (200, 55555):
        font.t_name.table.setName("Font Squirrel", name_id, 3, 1, 0x409)

    assert font.t_name.add_ui_name("True Small Caps") == expected
    assert _reload(font)["name"].getDebugName(55555) == "Font Squirrel"


def test_ui_name_takes_a_free_id_when_the_last_one_is_taken(tmp_path: Path) -> None:
    font = _font(tmp_path)
    table = font.t_name.table
    table.names = [name for name in table.names if name.nameID < 256]
    for name_id in (256, 258, 32767):
        table.setName("Taken", name_id, 3, 1, 0x409)

    assert font.t_name.add_ui_name("True Small Caps") == 257


def test_merge_features_errors(tmp_path: Path) -> None:
    font = _font(tmp_path)
    assert not font.t_gsub.merge_features(["xxxx"], "ss20")
    with pytest.raises(ValueError, match="already exists"):
        font.t_gsub.merge_features(["smcp"], "ss01")
    with pytest.raises(ValueError, match="stylistic set"):
        font.t_gsub.merge_features(["smcp"], "ss21", ui_name_id=300)


def test_first_free_stylistic_set() -> None:
    sets = {f"ss{number:02}" for number in range(1, 21)}
    assert first_free_stylistic_set(set()) == "ss01"
    assert first_free_stylistic_set({"ss01", "ss02", "ss04", "smcp"}) == "ss03"
    assert first_free_stylistic_set(sets - {"ss20"}) == "ss20"
    assert first_free_stylistic_set(sets) is None
