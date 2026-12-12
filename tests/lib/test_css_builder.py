from pathlib import Path

from foundrytools_cli.lib.utils.css_builder import WebFontEntry, build_css, write_css_kits


def entry(folder: Path, name: str, **kwargs: object) -> WebFontEntry:
    values: dict[str, object] = {"format": "woff2", "family": "Demo"}
    values.update(kwargs)
    return WebFontEntry(folder / name, **values)  # type: ignore[arg-type]


def test_build_css_has_font_faces_family_and_feature_classes(tmp_path: Path) -> None:
    css = build_css(
        [
            entry(tmp_path, "a.woff2", features=("liga", "ss01")),
            entry(tmp_path, "b.woff2", weight=700, italic=True, features=("kern", "liga")),
        ]
    )

    assert css.count("@font-face") == 2
    assert 'src: url("b.woff2") format("woff2");' in css
    assert "font-weight: 700;" in css
    assert "font-style: italic;" in css
    assert '.family-demo { font-family: "Demo", sans-serif; }' in css
    assert ".ft-ss01 { --ft-ss01: on; }" in css
    # Features that browsers apply by default get no class.
    assert ".ft-liga" not in css
    assert ".ft-kern" not in css


def test_build_css_merges_formats_of_the_same_font_into_one_rule(tmp_path: Path) -> None:
    css = build_css(
        [
            entry(tmp_path, "a.woff", format="woff"),
            entry(tmp_path, "a.woff2", format="woff2"),
        ]
    )

    assert css.count("@font-face") == 1
    assert css.index('format("woff2")') < css.index('format("woff")')
    assert 'url("a.woff2") format("woff2"),\n       url("a.woff") format("woff");' in css


def test_build_css_percent_encodes_reserved_characters_in_urls(tmp_path: Path) -> None:
    css = build_css([entry(tmp_path, "a#1.woff2")])

    assert 'url("a%231.woff2")' in css
    assert 'url("a#1.woff2")' not in css


def test_write_css_kits_writes_one_file_per_folder(tmp_path: Path) -> None:
    first, second = tmp_path / "one", tmp_path / "two"
    first.mkdir()
    second.mkdir()

    written = write_css_kits(
        [entry(first, "a.woff2"), entry(first, "b.woff"), entry(second, "c.woff2")]
    )

    assert sorted(written) == [first / "fonts.css", second / "fonts.css"]
    assert (first / "fonts.css").read_text(encoding="utf-8").count("@font-face") == 2


def test_write_css_kits_keeps_existing_file_without_overwrite(tmp_path: Path) -> None:
    (tmp_path / "fonts.css").write_text("old", encoding="utf-8")

    (written,) = write_css_kits([entry(tmp_path, "a.woff2")], overwrite=False)

    assert written.name == "fonts#1.css"
    assert (tmp_path / "fonts.css").read_text(encoding="utf-8") == "old"


def test_feature_classes_add_up_instead_of_overriding_each_other(tmp_path: Path) -> None:
    css = build_css([entry(tmp_path, "a.woff2", features=("onum", "ss01", "zero", "size"))])

    assert ":root {\n  --ft-onum: off;\n  --ft-ss01: off;\n  --ft-zero: off;\n}" in css
    assert ".ft-onum { --ft-onum: on; font-variant-numeric: oldstyle-nums; }" in css
    assert ".ft-zero { --ft-zero: on; font-variant-numeric: slashed-zero; }" in css
    # One rule sets font-feature-settings for every class, from the custom properties.
    assert css.count("font-feature-settings") == 1
    assert (
        ".ft-onum,\n.ft-ss01,\n.ft-zero {\n  font-feature-settings:\n"
        '    "onum" var(--ft-onum),\n    "ss01" var(--ft-ss01),\n    "zero" var(--ft-zero);\n}'
    ) in css
    assert ".ft-size" not in css


def test_build_css_writes_weight_and_stretch_ranges(tmp_path: Path) -> None:
    css = build_css(
        [
            entry(tmp_path, "vf.woff2", weight=(200, 900), stretch=(75.0, 100.0)),
            entry(tmp_path, "static.woff2", weight=700, stretch=87.5),
            entry(tmp_path, "nostretch.woff2"),
        ]
    )

    assert "font-weight: 200 900;\n  font-stretch: 75% 100%;" in css
    assert "font-weight: 700;\n  font-stretch: 87.5%;" in css
    assert css.count("font-stretch") == 2


def test_build_css_without_toggle_features_has_no_feature_rules(tmp_path: Path) -> None:
    css = build_css([entry(tmp_path, "a.woff2", features=("kern", "liga", "mark"))])

    assert ":root" not in css
    assert "font-feature-settings" not in css
