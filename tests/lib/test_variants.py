"""New families where some features are always on, and fonts without some features."""

import shutil
from io import BytesIO
from pathlib import Path

import pytest
from fontTools.feaLib.builder import addOpenTypeFeaturesFromString
from fontTools.ttLib import TTFont

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.batch import SaveOptions
from foundrytools_cli.lib.variants import (
    append_family_suffix,
    file_stem_with_suffix,
    freeze_features,
    frozen_glyphs,
    remove_features,
    save_variant,
    unfreezable_lookups,
)

hb = pytest.importorskip("uharfbuzz")

FIXTURES = Path(__file__).parent.parent / "fixtures" / "fonts"
TEXT = "Hamburgefonstiv AVATAR Toy, difficile 0123456789 (àéîõü) Ça ŁÓDŹ Жизнь Ελλάδα & «quote»"


@pytest.fixture
def source_sans(tmp_path: Path) -> Path:
    return Path(shutil.copy(FIXTURES / "SourceSans3-Regular.otf", tmp_path))


def _shape(data: bytes, features: dict[str, bool], text: str = TEXT) -> list[tuple]:
    """The glyphs of a text, by name, with their positions."""
    font = hb.Font(hb.Face(data))
    order = TTFont(BytesIO(data)).getGlyphOrder()
    buffer = hb.Buffer()
    buffer.add_str(text)
    buffer.guess_segment_properties()
    hb.shape(font, buffer, features)
    return [
        (order[info.codepoint], pos.x_advance, pos.x_offset, pos.y_offset)
        for info, pos in zip(buffer.glyph_infos, buffer.glyph_positions, strict=True)
    ]


def _bytes(font: Font) -> bytes:
    buffer = BytesIO()
    font.ttfont.save(buffer)
    return buffer.getvalue()


@pytest.mark.parametrize("tags", [["smcp"], ["smcp", "c2sc"], ["onum"], ["zero", "onum"]])
@pytest.mark.parametrize("keep_glyphs", [True, False])
def test_text_is_the_one_with_the_features_on(
    source_sans: Path, tags: list[str], keep_glyphs: bool
) -> None:
    expected = _shape(source_sans.read_bytes(), dict.fromkeys(tags, True))
    plain = _shape(source_sans.read_bytes(), {})
    assert expected != plain
    font = Font(source_sans)
    glyphs = len(font.ttfont.getGlyphOrder())
    assert freeze_features(font, tags, keep_glyphs=keep_glyphs) > 0
    assert _shape(_bytes(font), {}) == expected
    assert (len(font.ttfont.getGlyphOrder()) == glyphs) is keep_glyphs
    assert not set(tags) & font.t_gsub.get_feature_tags()


def test_remove_features_keeps_the_text(source_sans: Path) -> None:
    font = Font(source_sans)
    assert remove_features(font, ["smcp", "c2sc"])
    order = font.ttfont.getGlyphOrder()
    assert "a" in order
    assert "a.sc" not in order
    data = _bytes(font)
    original = source_sans.read_bytes()
    assert _shape(data, {}) == _shape(original, {})
    assert _shape(data, {"onum": True}) == _shape(original, {"onum": True})
    assert _shape(data, {"smcp": True}) == _shape(original, {})
    assert not remove_features(font, ["smcp"])


def _with_features(source: Path, fea: str) -> TTFont:
    ttfont = TTFont(source)
    addOpenTypeFeaturesFromString(ttfont, fea)
    return ttfont


def test_features_together_are_applied_in_the_order_of_the_lookups(source_sans: Path) -> None:
    fea = """
    languagesystem DFLT dflt; languagesystem latn dflt; languagesystem latn TRK;
    feature smcp { sub a by b; script latn; language TRK exclude_dflt; sub a by d; } smcp;
    feature c2sc { sub b by c; } c2sc;
    feature salt { sub e from [f g]; } salt;
    feature frac { sub f g by h; } frac;
    """
    ttfont = _with_features(source_sans, fea)
    assert frozen_glyphs(ttfont, ["smcp"]) == {"a": "b"}
    assert frozen_glyphs(ttfont, ["c2sc", "smcp"]) == {"a": "c", "b": "c"}
    assert frozen_glyphs(ttfont, ["salt"]) == {"e": "f"}
    assert frozen_glyphs(ttfont, ["frac"]) == {}
    assert unfreezable_lookups(ttfont, ["frac", "salt"]) == 1


def test_a_font_without_the_features_is_not_changed(source_sans: Path) -> None:
    font = Font(source_sans)
    with pytest.raises(ValueError, match="Feature not found: xxxx"):
        freeze_features(font, ["smcp", "xxxx"])
    assert not font.is_modified


def _names(ttfont: TTFont) -> dict[int, str]:
    return {
        r.nameID: r.toUnicode() for r in ttfont["name"].names if r.nameID < 26 and r.platformID == 3
    }


def test_family_suffix(source_sans: Path) -> None:
    font = Font(source_sans)
    name = font.ttfont["name"]
    for name_id, value in {
        1: "Source Sans 3 Black", 2: "Regular", 3: "3.052;ADBO;SourceSans3-Black;ADOBE",
        4: "Source Sans 3 Black", 6: "SourceSans3-Black", 16: "Source Sans 3", 17: "Black",
    }.items():  # fmt: skip
        name.setName(value, name_id, 3, 1, 0x409)
    font.t_cff_.set_names(FullName="Source Sans 3 Black")
    append_family_suffix(font, "All SC")
    names = _names(TTFont(BytesIO(_bytes(font))))
    assert names[1] == "Source Sans 3 All SC Black"
    assert names[2] == "Regular"
    assert names[3] == "3.052;ADBO;SourceSans3AllSC-Black;ADOBE"
    assert names[4] == "Source Sans 3 All SC Black"
    assert names[6] == "SourceSans3AllSC-Black"
    assert (names[16], names[17]) == ("Source Sans 3 All SC", "Black")
    cff = font.ttfont["CFF "].cff
    assert cff.fontNames == ["SourceSans3AllSC-Regular"]
    assert cff.topDictIndex[0].FamilyName == "Source Sans 3 All SC"
    assert cff.topDictIndex[0].FullName == "Source Sans 3 All SC Black"


def test_family_suffix_of_a_variable_font() -> None:
    font = Font(FIXTURES / "SourceSans3VF-Upright.ttf")
    append_family_suffix(font, "SC")
    ttfont = TTFont(BytesIO(_bytes(font)))
    ids = {i.postscriptNameID for i in ttfont["fvar"].instances} - {0xFFFF}
    ps_names = [ttfont["name"].getDebugName(i) for i in ids]
    assert all("SC-" in name for name in ps_names if name)
    assert "SC" in ttfont["name"].getDebugName(6)


@pytest.mark.parametrize("suffix", ["", "  ", "()", "-"])
def test_a_suffix_needs_a_letter(source_sans: Path, suffix: str) -> None:
    font = Font(source_sans)
    before = _names(font.ttfont)
    with pytest.raises(ValueError, match="needs a letter"):
        append_family_suffix(font, suffix)
    assert _names(font.ttfont) == before


@pytest.mark.parametrize(
    ("stem", "expected"),
    [
        ("Haultin-Black", "HaultinAllSC-Black"),
        ("Haultin", "HaultinAllSC"),
        ("Haultin.otf", "HaultinAllSC.otf"),
        ("Haultin 1.5", "Haultin 1.5AllSC"),
    ],
)
def test_file_stem(stem: str, expected: str) -> None:
    assert file_stem_with_suffix(stem, "All SC") == expected


def test_the_original_is_never_overwritten(source_sans: Path) -> None:
    before = source_sans.read_bytes()
    font = Font(source_sans)
    remove_features(font, ["smcp"])
    for folder in (None, source_sans.parent / ".." / source_sans.parent.name):
        for overwrite in (True, False):
            with pytest.raises(ValueError, match="is the original font"):
                save_variant(font, SaveOptions(output_dir=folder, overwrite=overwrite))
    assert source_sans.read_bytes() == before
    assert save_variant(font, SaveOptions(), "SC").name == "SourceSans3SC-Regular.otf"
