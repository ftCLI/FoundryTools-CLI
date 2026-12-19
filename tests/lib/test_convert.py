import shutil
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from fontTools.ttLib import TTCollection, TTFont
from fontTools.ttLib.tables._f_v_a_r import NamedInstance

from foundrytools_cli.lib import Font, convert
from foundrytools_cli.lib.app.var2static import Var2StaticError


class Log(list[tuple[str, str]]):
    def __call__(self, level: str, message: str) -> None:
        self.append((level, message))

    def messages(self) -> list[str]:
        return [message for _, message in self]


def _web(path: Path, flavor: str, tmp_path: Path) -> Path:
    font = TTFont(path)
    font.flavor = flavor
    out = tmp_path / f"web.{flavor}"
    font.save(out)
    return out


def test_converted_file_path(ttf_path: Path, tmp_path: Path) -> None:
    with Font(ttf_path) as font:
        assert convert.converted_file_path(font, ".otf") == ttf_path.with_suffix(".otf")
        out = convert.converted_file_path(font, ".otf", output_dir=tmp_path / "o")
        assert out == tmp_path / "o" / f"{ttf_path.stem}.otf"
    with Font(_web(ttf_path, "woff2", tmp_path)) as font:
        assert convert.converted_file_path(font, ".otf").name == "web.otf.woff2"


def test_ttf_to_otf_in_memory(ttf_path: Path, tmp_path: Path) -> None:
    log = Log()
    with Font(_web(ttf_path, "woff2", tmp_path)) as font:
        before = sorted(tmp_path.iterdir())
        convert.ttf_to_otf(font, target_upm=2048, subroutinize=False, on_log=log)
        assert sorted(tmp_path.iterdir()) == before  # nothing written
        assert font.is_ps
        assert font.ttfont.flavor == "woff2"
        assert font.t_head.units_per_em == 2048
    assert log.messages() == ["Scaling UPM to 2048...", "Converting to OTF..."]


def test_ttf_to_otf_tx_in_memory(ttf_path: Path, tmp_path: Path) -> None:
    log = Log()
    with Font(_web(ttf_path, "woff", tmp_path)) as font:
        before = sorted(tmp_path.iterdir())
        convert.ttf_to_otf_tx(font, correct_contours=False, subroutinize=False, on_log=log)
        assert sorted(tmp_path.iterdir()) == before  # the tx files are temporary
        assert font.is_ps
        assert font.ttfont.flavor == "woff"
        assert font.is_modified
        glyph_set = font.ttfont.getGlyphSet()
        assert len(glyph_set) == len(font.ttfont.getGlyphOrder())
    assert log.messages() == ["Dumping the CFF table...", "Building OTF..."]


def _area(glyph_set: Any, name: str) -> float:
    import pathops
    from fontTools.pens.areaPen import AreaPen

    path = pathops.Path()
    glyph_set[name].draw(path.getPen(glyphSet=glyph_set))
    path.simplify(fix_winding=True)
    pen = AreaPen()
    path.draw(pen)
    return abs(pen.value)


def test_ttf_to_otf_tx_keeps_counters(fonts_dir: Path, tmp_path: Path) -> None:
    # The Regular instance of Source Sans 3 VF has overlapping contours: tx's own overlap removal
    # (+V) filled the counter of R and Q.
    from fontTools.varLib.instancer import instantiateVariableFont

    source = tmp_path / "instance.ttf"
    instantiateVariableFont(TTFont(fonts_dir / "SourceSans3VF-Upright.ttf"), {"wght": 400}).save(
        source
    )
    glyphs = ["R", "Q"]
    with TTFont(source) as original:
        before = {g: _area(original.getGlyphSet(), g) for g in glyphs}
    with Font(source) as font:
        convert.ttf_to_otf_tx(font, correct_contours=False, subroutinize=False)
        glyph_set = font.ttfont.getGlyphSet()
        for g in glyphs:
            assert _area(glyph_set, g) == pytest.approx(before[g], rel=0.01)


def test_replace_cff_copies_raw_data(otf_path: Path) -> None:
    original = otf_path.read_bytes()
    with TTFont(otf_path) as font:
        raw = font.reader["CFF "]
    replaced = convert._replace_cff(BytesIO(original), raw)
    with TTFont(replaced) as font:
        assert font.reader["CFF "] == raw
        assert font["CFF "].cff.fontNames == TTFont(otf_path)["CFF "].cff.fontNames


def test_ttf_to_otf_hinting_data_warning(ttf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    def fail(_font: Font) -> dict:
        raise ValueError("no glyphs")

    monkeypatch.setattr(convert, "otf_recalc_hinting_data", fail)
    log = Log()
    with Font(ttf_path) as font:
        convert.ttf_to_otf(font, recalc_hinting_data=True, subroutinize=False, on_log=log)
        assert font.is_ps  # converted anyway
    assert ("WARNING", "Zones and stems not recalculated: no glyphs") in log


def test_otf_to_ttf(otf_path: Path) -> None:
    with Font(otf_path) as font:
        convert.otf_to_ttf(font, target_upm=2048)
        assert font.is_tt
        assert font.t_head.units_per_em == 2048


@pytest.mark.parametrize("correct", [True, False])
def test_otf_to_ttf_correct_contours(otf_path: Path, correct: bool) -> None:
    log = Log()
    with Font(otf_path) as font:
        convert.otf_to_ttf(font, correct_contours=correct, on_log=log)
        assert font.is_tt
    assert (("INFO", "Correcting contours...") in log) is correct


def test_sfnt_to_web(ttf_path: Path, tmp_path: Path) -> None:
    out = tmp_path / "out"
    log = Log()
    with Font(ttf_path) as font:
        entries = convert.sfnt_to_web(font, output_dir=out, obfuscate_names=True, on_log=log)
    assert [entry.format for entry in entries] == ["woff", "woff2"]
    assert all(entry.file.exists() and entry.file.parent == out for entry in entries)
    assert all(entry.family.startswith("f") and "IBM" not in entry.family for entry in entries)
    assert "kern" in entries[0].features
    assert [m for level, m in log if level == "SUCCESS"] == [
        f"File saved to {entry.file}" for entry in entries
    ]


def test_export_instances(vf_path: Path, tmp_path: Path) -> None:
    with Font(vf_path) as font:
        written = convert.export_instances(font, output_dir=tmp_path / "o")
    assert len(written) == 1
    with TTFont(written[0]) as static:
        assert "fvar" not in static


def test_export_instances_errors(vf_path: Path, tmp_path: Path) -> None:
    bad = NamedInstance()
    bad.coordinates = {"wght": 5000.0}
    good = NamedInstance()
    good.coordinates = {"wght": 400.0}
    errors: list[BaseException] = []
    with Font(vf_path) as font:
        written = convert.export_instances(
            font, [bad, good], output_dir=tmp_path / "o", on_error=errors.append
        )
        assert len(written) == 1
        assert len(errors) == 1
        with pytest.raises(Var2StaticError, match="out of bounds"):
            convert.export_instances(font, [bad], output_dir=tmp_path / "o")
        with pytest.raises(ValueError, match="No instances"):
            convert.export_instances(font, [], output_dir=tmp_path / "o")


def test_extract_collection(fonts_dir: Path, tmp_path: Path) -> None:
    ttc = tmp_path / "fonts.ttc"
    shutil.copy(fonts_dir / "IBMPlexSans.ttc", ttc)
    log = Log()
    with TTCollection(ttc) as collection:
        written = convert.extract_collection(collection, output_dir=tmp_path / "o", on_log=log)
    assert len(written) == 2
    assert all(path.exists() for path in written)
    assert len(log) == 2


def test_otf_to_ttf_autohint(otf_path: Path) -> None:
    log = Log()
    with Font(otf_path) as font:
        convert.otf_to_ttf(font, autohint=True, on_log=log)
        assert "fpgm" in font.ttfont
        assert "prep" in font.ttfont
    assert log.messages() == ["Converting to TTF...", "Correcting contours...", "Autohinting..."]


def test_tolerance_below_minimum(ttf_path: Path, otf_path: Path) -> None:
    # With 0 both conversions fail inside fontTools: the lib says why before it starts.
    with Font(ttf_path) as font, pytest.raises(ValueError, match="at least 0.1"):
        convert.ttf_to_otf(font, tolerance=0)
    with Font(otf_path) as font, pytest.raises(ValueError, match="at least 0.1"):
        convert.otf_to_ttf(font, tolerance=0.05)
    with Font(otf_path) as font:
        convert.otf_to_ttf(font, tolerance=convert.MIN_TOLERANCE)
        assert "glyf" in font.ttfont
