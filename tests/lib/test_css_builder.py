from pathlib import Path

from foundrytools_cli.lib.utils.css_builder import (
    VariableAxis,
    VariableInstance,
    WebFontEntry,
    build_css,
    write_css_kits,
)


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


AXES = (
    VariableAxis("wght", 100, 400, 900),
    VariableAxis("wdth", 75, 100, 100),
    VariableAxis("opsz", 8, 14, 144),
)


def test_variable_font_gets_axis_properties_and_instance_classes(tmp_path: Path) -> None:
    instances = (
        VariableInstance("Bold Condensed", (("opsz", 14), ("wdth", 75), ("wght", 700))),
        VariableInstance("Regular", (("wght", 400),)),
    )
    css = build_css(
        [
            entry(tmp_path, "vf.woff2", family="Demo VF", axes=AXES, instances=instances),
            entry(tmp_path, "vf.woff", format="woff", family="Demo VF", axes=AXES,
                  instances=instances),
        ]
    )  # fmt: skip

    assert (
        ":root {\n  --demo-vf-wght: 400;\n  --demo-vf-wdth: 100;\n  --demo-vf-opsz: 14;\n}"
    ) in css
    assert (
        ".demo-vf-bold-condensed { --demo-vf-wght: 700; --demo-vf-wdth: 75; --demo-vf-opsz: 14; }"
    ) in css
    # Missing coordinates take the axis default; formats of the same font add no duplicates.
    assert css.count(".demo-vf-regular { --") == 1
    assert (
        ".demo-vf-regular { --demo-vf-wght: 400; --demo-vf-wdth: 100; --demo-vf-opsz: 14; }"
    ) in css
    assert (
        ".demo-vf-bold-condensed,\n.demo-vf-regular {\n"
        "  font-weight: var(--demo-vf-wght);\n"
        "  font-stretch: calc(var(--demo-vf-wdth) * 1%);\n"
        '  font-variation-settings: "opsz" var(--demo-vf-opsz);\n}'
    ) in css


BOLD = (("wght", 700.0),)


def test_variable_instance_classes_of_italic_fonts_set_the_style(tmp_path: Path) -> None:
    axes = (VariableAxis("wght", 200, 400, 900),)
    css = build_css(
        [
            entry(tmp_path, "r.woff2", axes=axes, instances=(VariableInstance("Bold", BOLD),)),
            entry(
                tmp_path,
                "i.woff2",
                italic=True,
                axes=axes,
                instances=(VariableInstance("Bold Italic", BOLD),),
            ),
        ]
    )

    assert ".demo-bold { --demo-wght: 700; }" in css
    assert ".demo-bold-italic { --demo-wght: 700; font-style: italic; }" in css
    assert css.count(":root {\n  --demo-wght") == 1
    assert "font-variation-settings" not in css


def test_variable_instances_without_a_usable_name_are_numbered(tmp_path: Path) -> None:
    axes = (VariableAxis("wght", 200, 400, 900),)
    instances = (
        VariableInstance("", (("wght", 300),)),
        VariableInstance("▲▼", (("wght", 500),)),
    )
    css = build_css([entry(tmp_path, "a.woff2", axes=axes, instances=instances)])

    assert ".demo-instance-1 { --demo-wght: 300; }" in css
    assert ".demo-instance-2 { --demo-wght: 500; }" in css


def test_static_fonts_get_no_variable_rules(tmp_path: Path) -> None:
    css = build_css([entry(tmp_path, "a.woff2")])

    assert ":root" not in css
    assert "font-variation-settings" not in css
