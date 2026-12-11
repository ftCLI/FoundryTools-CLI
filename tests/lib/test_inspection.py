import shutil
from pathlib import Path

import pytest
from fontTools.ttLib import TTFont

from foundrytools_cli.lib.utils import inspection
from foundrytools_cli.lib.utils.inspection import incompatibility, inspect_font


def test_inspect_static_fonts(ttf_path: Path, otf_path: Path) -> None:
    ttf = inspect_font(ttf_path)
    assert ttf is not None
    assert (ttf.format, ttf.outlines, ttf.upm, ttf.variable) == ("TTF", "TrueType", 1000, False)
    assert ttf.family == "IBM Plex Sans"
    assert ttf.style == "Regular"
    otf = inspect_font(otf_path)
    assert otf is not None
    assert (otf.format, otf.outlines) == ("OTF", "PostScript")


def test_inspect_web_font(ttf_path: Path, tmp_path: Path) -> None:
    font = TTFont(ttf_path)
    font.flavor = "woff2"
    font.save(tmp_path / "web.woff2")
    info = inspect_font(tmp_path / "web.woff2")
    assert info is not None
    assert (info.format, info.outlines) == ("WOFF2", "TrueType")


def test_inspect_variable_font(vf_path: Path) -> None:
    info = inspect_font(vf_path)
    assert info is not None
    assert info.variable
    assert [axis.tag for axis in info.axes] == ["wght"]
    assert info.instances[0].coordinates == (("wght", 700.0),)


def test_inspect_collection(fonts_dir: Path, tmp_path: Path) -> None:
    ttc = tmp_path / "fonts.ttc"
    shutil.copy(fonts_dir / "IBMPlexSans.ttc", ttc)
    info = inspect_font(ttc)
    assert info is not None
    assert info.collection
    assert info.num_fonts == 2
    assert info.format == "TTC"
    assert info.style == "Mixed"


def test_inspect_not_a_font(tmp_path: Path) -> None:
    path = tmp_path / "a.ttf"
    path.write_text("not a font")
    assert inspect_font(path) is None
    assert inspect_font(tmp_path / "missing.ttf") is None


def test_inspect_cache_follows_changes(ttf_path: Path, otf_path: Path) -> None:
    inspection.clear_cache()
    assert inspect_font(ttf_path) is inspect_font(ttf_path)
    shutil.copy(otf_path, ttf_path)  # same name, other content
    info = inspect_font(ttf_path)
    assert info is not None
    assert info.outlines == "PostScript"


def test_incompatibility(ttf_path: Path, otf_path: Path, vf_path: Path) -> None:
    ttf, otf, vf = (inspect_font(p) for p in (ttf_path, otf_path, vf_path))
    assert ttf is not None and otf is not None and vf is not None
    assert incompatibility(ttf, "ttf2otf") is None
    assert incompatibility(otf, "ttf2otf") == "Not a TrueType font"
    assert incompatibility(vf, "ttf2otf") == "Variable fonts are not supported"
    assert incompatibility(otf, "otf2ttf") is None
    assert incompatibility(ttf, "var2static") == "Not a variable font"
    assert incompatibility(vf, "var2static") is None
    assert incompatibility(ttf, "ft2wf") is None
    assert incompatibility(ttf, "wf2ft") == "Not a web font"
    assert incompatibility(ttf, "ttc2sfnt") == "Not a font collection"
    with pytest.raises(ValueError):
        incompatibility(ttf, "png2svg")


def test_incompatibility_web_format(ttf_path: Path, tmp_path: Path) -> None:
    font = TTFont(ttf_path)
    font.flavor = "woff"
    font.save(tmp_path / "web.woff")
    info = inspect_font(tmp_path / "web.woff")
    assert info is not None
    assert incompatibility(info, "ft2wf") == "Already a web font"
    assert incompatibility(info, "wf2ft") is None
    assert incompatibility(info, "wf2ft", web_format="woff") is None
    assert incompatibility(info, "wf2ft", web_format="woff2") == "Not a WOFF2 font"
