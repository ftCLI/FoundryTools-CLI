# Changelog

## Unreleased

### Changes

- `otf autohint`, `ttf autohint` and `otf subr` skip variable fonts, and say why for each one:
  - `otf autohint` and `otf subr`: `cffsubr` broke the glyphs of a hinted variable font (`CFF2`).
    `otf autohint` runs it by default: in Source Sans 3 VF 462 of the 532 glyphs could not be read.
  - `ttf autohint`: `ttfautohint` hints only the default instance, and at other weights the hints
    deformed the glyphs.
- In the lib `Font.subroutinize`, `otf_autohint.run` and `ttf_autohint.run` raise
  `NotImplementedError` on variable fonts, for the same reasons.
- `ttf autohint --ignore-restrictions` (`-ir`) also hints the fonts whose embedding is Restricted
  License (`OS/2.fsType`), which `ttfautohint` refuses. Use it only with the permission of the owner
  of the font. Without it, the error says what to do.

### Fixes

- `ttf autohint` failed ("No Unicode character map") on symbol fonts, whose characters are only in a
  (3, 0) `cmap` subtable.

## 3.12.0

### Changes

- `gsub rename-feature` is now `gsub copy-feature`, and keeps the old features: with
  `-old smcp -new ss20` Word gets the small caps as `ss20`, and the applications that support `smcp`
  still have it. `--copy`, which did this, is gone; the new `--remove-old` removes the old features.
  **Scripts must change**: `rename-feature` becomes `copy-feature --remove-old`, and
  `rename-feature --copy` becomes `copy-feature`.
- `gsub copy-feature --free-set` gives the new feature the first stylistic set (`ss01`-`ss20`) that
  none of the fonts has, in the place of `-new`: the same set in all of them. When no set is free in
  all the fonts nothing is written.

### Fixes

- `gsub copy-feature --ui-name` (it was `gsub rename-feature`): it failed ("nameID must be less than
  32768") on fonts with a name ID above 32767, such as the 55555 that Font Squirrel adds. The new
  name now gets the ID after the highest valid one.

## 3.11.0

### Changes

- `assistant commit`: no optical size is left out of the names by default. `Text` was: a font with
  the optical size `Text` is now in the family `Family Text`, as one with `Caption` is in
  `Family Caption`. The standard size is the font without an optical size. `--optical-elidable Text`
  gives the names of before. Options saved with `--save-options` keep the word they have.

## 3.10.0

### Changes

- `assistant commit`: the length limits of the names are those of today's applications and
  validators.
  - nameID 1 is shortened over 31 characters (it was 27), the most Word reads on Windows.
  - nameID 4 is shortened over 31 characters without counting Regular, Bold and Italic at its end:
    `Inter Condensed ExtraLight Italic` is no longer cut to `Inter Condensed ExtraLight It`.
  - nameID 6 is shortened over 63 characters (it was 29), the limit of the OpenType specification.
    **A font whose PostScript name was shortened gets a longer one when it is written again.**
- `assistant commit`: a font whose PostScript name would not be valid (over 63 characters also with
  the short words, or a family name without any character it can have) is not written, and the error
  says why. It was written with a warning.
- `assistant commit` and `name build-postscript-name` write letters with accents as plain letters in
  the PostScript name: `Café` gives `Cafe-Regular` (it gave `Caf-Regular`, or a name that is not
  valid), `Łódź` gives `Lodz-Regular`. `--cff` does the same in the names of the `CFF` table, which
  are ASCII: with `Łódź` the font could not be saved.
- `assistant commit` warns when the PostScript name has plain letters in place of others, when it
  leaves out characters that it can't have (brackets, Cyrillic), and when the nameID 16 and 17 of
  two fonts have the same first 31 characters, all that the font menu of Word shows on Windows.
- `name set-name -n 6` and `name build-postscript-name` refuse a PostScript name that is not valid
  (1 to 63 printable ASCII characters, without spaces and without `[](){}<>/%`), and the font is not
  changed. `name find-replace` warns when it leaves one.

### Fixes

- `fix italic-angle`: when it changes the caret slope it also recalculates the caret offset, as
  `hhea recalc-caret-offset` does. The offset kept its old value (often 0) under a new slope. A font
  whose slope is right keeps its offset.

## 3.9.1

### Fixes

- `assistant`: recalculating the styles from a name uses only the words of the styles mapping, as in
  1.x. What is left of the name without the family name, whatever its case and separators
  (`ExtraBold`, `Extra Bold`, `extra-bold`), must be made only of words of the mapping, or else the
  values are those of the font. In a PostScript name the style is also what follows the dash.
  `My Font Extra Bold` became Bold (700), and `Demi Bold`, which is not in the default mapping, too.

## 3.9.0

### Changes

- `font correct-contours`, `font set-production-names`, `font sort-glyphs`, `font rebuild`,
  `cmap rebuild` and `cmap drop-mac` are in the operations catalog, so `ftcli run` recipes can use
  them (`font.correct-contours`, `font.set-production-names`, `font.sort-glyphs`, `font.rebuild`,
  `cmap.rebuild`, `cmap.drop-mac`). Their options and output are unchanged, but for these details:
  `font correct-contours` lists the modified glyphs sorted by name, and the steps in its help are
  one per line; the help of `font rebuild` says why it can fix what opening and saving a font does
  not.

### Fixes

- `font rebuild` keeps a WOFF or WOFF2 font compressed: it was saved as a plain TTF or OTF under the
  web font's name.

- `font correct-contours` (and the contour correction of `otf2ttf` and `ttf2otf -m tx`) changes only
  the glyphs whose outline really changes, and a second run finds nothing to do. It compared the
  glyph with the raw result of skia, where a cubic curve may be quadratic and a contour may start
  elsewhere: glyphs that came out the same were listed and rewritten, and in a CFF font that also
  dropped the hints and the unused subroutines. The corrected glyph is now compared as the font
  stores it, with integer coordinates, whatever point its contours start at; and since rounding can
  make a new tiny overlap, the rounded glyph is corrected again, three times at most.

- `utils build-specimen`: the links of the web page to other sites (today the license, from name ID
  14\) open in a new tab (in FontThings, in the browser), instead of in the page itself, where an app
  that shows it in a frame (FontThings' preview) got a site that refuses to be framed. Only `http`
  and `https` addresses become links.

- Output file names. A font whose file name ends with a number (`Font#2.ttf`, as `-no-ow` names
  copies) was saved in place as `Font.ttf`, overwriting another font; the organizer also moved it to
  `Font.ttf`. A dot in a file name was taken as the start of the extension whenever a suffix was
  added: `ft2wf` and the conversions of web fonts turned `MyFont-v1.002 Regular.ttf` into
  `MyFont-v1.ttf.woff2`, `--suffix` turned `Font 1.5 Regular.ttf` into `Font 1_x.ttf`, and
  `ttc2sfnt` cut a PostScript name at its dot (`Plex-1.5Regular` into `Plex-1.ttf`). The extensions
  of earlier conversions were removed anywhere in the name (`My.ttfamily` became `Myamily`), now
  only at its end. A file saved in place keeps the case of its extension (`FONT.TTF`, which became a
  second file `FONT.ttf` on Linux).

- Two fonts of one run that would be saved to the same file, with `-out` from different folders or
  with names that differ only by case (one file on Windows and macOS), no longer overwrite each
  other even with `-ow`: the second gets a number (`A#1.ttf`) and a warning says so. The names come
  from `lib.utils.output_files` instead of fontTools' `makeOutputFileName`.

## 3.8.3

### Changes

- `utils build-specimen`: the controls of the web page follow GitHub's Primer, as its colors already
  did: buttons with corners of 6 px and their hover and pressed states, the features of the tester
  as small buttons pressed when on, Primer's small ToggleSwitch, boxes with corners of 6 px, a 2 px
  focus outline for the keyboard, and the anchors of the glyph view in Primer's pink (light and
  dark).
- `utils build-specimen`: the glyph view follows Primer too: previous, next and close are
  IconButtons with Octicons (close is invisible, as in Primer's Dialog), the style is a Label, "No
  Unicode" is muted text, and the switches say On or Off next to them, as do the switches of the
  features, which said "On" also when off.

### Bug fixes

- `utils build-specimen`: the type tester of the web page offers every feature of the font, as the
  features section does; it showed only the first 14, so that `smcp`, `sups`, `tnum` and others were
  missing in a font with more.
- `utils build-specimen -f pdf`: Typst writes the PDF in a temporary folder, and it takes the place
  of the old one only once it is complete. A PDF open in another program (a viewer on Windows locks
  it) is left as it was, and the error says so:
  `Sohne.pdf is open in another program: close it and try again`, instead of Typst's `os error 32`.

## 3.8.2

### Bug fixes

- `lib.specimen`: Hyperglot reads a temporary copy of the font to find its languages. It kept the
  font file open, and HarfBuzz mapped it in memory, so that on Windows a program that had made a
  specimen (FontThings) could no longer save over that font (`[Errno 22] Invalid argument`).

## 3.8.1

### Bug fixes

- `utils build-specimen`: the style chosen in the type tester of the web page (or with a click in
  Styles), and its axes, now set the whole page (name, waterfall, text, glyphs, features), not only
  the tester. The glyph view and the glyphs without Unicode follow it too: the outlines of each
  style but the reference one are saved next to the page, in `outlines/`, and read when the style is
  chosen.
- `utils build-specimen`: the glyph view of the web page shows the points of the components of a
  composite glyph too (in grey, where the components put them), with their count; before, a
  composite glyph had no points.

## 3.8.0

### New features

- `utils build-specimen`: a web specimen of each family, or of each font with `--per-font`: a folder
  with `index.html` and the fonts in WOFF2, ready to publish (by default `specimen/` next to the
  fonts, `-out` for another folder). The page has a type tester (editable text, size, leading,
  tracking, the axes and the named instances, the OpenType features), the styles, a waterfall,
  paragraphs, the glyphs by Unicode block, a sample of each feature, the languages and the
  information of the name table, in light and dark. A click on a glyph opens the glyph view: its
  points (corner, smooth, off-curve, start and direction), components, anchors, metrics and, in a
  variable font, a slider on the axis; the glyphs without Unicode are drawn from their outlines.
  `-t` sets the sample text, `-ngv` leaves out the outlines (a lighter page), `--subset` keeps in
  the web fonts only what the page shows, `--obfuscate-names` hides the names as `ft2wf` does.
- `utils build-specimen -f pdf` (or `-f web -f pdf` for both): a PDF specimen, a technical document
  of the family or of the font, typeset with Typst: the styles, each in its own font, the glyph map,
  the characters by Unicode block, the OpenType features (samples off and on, what each substitution
  replaces, `locl` by language), the languages, the character sets (Adobe Latin 1-5, ISO 8859,
  Windows and Mac encodings), the values of the tables and a drawing of the vertical metrics. The
  labels are in Mona Sans, which ships with the package (SIL Open Font License).
- The `specimen` extra (`pip install "foundrytools-cli[specimen]"`) adds Hyperglot, which finds the
  languages of the fonts (without it the page has no languages section), and Typst, which writes the
  PDF specimen.
- `lib.specimen`: `specimen_data()` (the names, styles, axes, characters, features with samples,
  outlines with points, components and anchors, and languages of a family or a font, as JSON),
  `build_web_specimen()` with `WebSpecimenOptions`, `build_pdf_specimen()` with
  `PdfSpecimenOptions`, `typst_available()` and `specimen_groups()`.

## 3.7.0

### New features

- `lib.files`: what `utils font-renamer`, `font-organizer` and `sync-timestamps` do, without
  logging, so that the new names, folders and dates can be shown before any file is moved:
  `file_stem()`, `renamed_file()`, `organized_dir()`, `organized_file()` (rename and organize in one
  move), `plan_moves()` (which moves of a batch can be done, in their order: `Move` with
  `MoveStatus` move / same / exists), `move_file()`, `remove_empty_dirs()`, `head_timestamps()`,
  `file_timestamps()`, `folder_timestamps()`, `set_created_timestamp()`, `set_modified_timestamp()`,
  `set_file_timestamps()`, `lwfn_name()` (the 5:3:3 rule) and `SimulatedFiles`. The three commands
  run on it; their output is unchanged.

### Bug fixes

- `utils font-renamer`: a dot in the name taken by `-s 2`, `-s 3` or `-s 5` no longer cuts the file
  name (`Font1.5-Regular` gave `Font1.ttf`, now `Font1.5-Regular.ttf`).

## 3.6.0

### New features

- `fix vertical-metrics` says where each value comes from, once per family: the glyph that gave the
  ascender, the descender, the top and the bottom of the family, its file and, in a variable font,
  its instance or location
  (`ascender Agrave in Font-Bold.ttf, ..., top Aring in Font-VF.ttf (Black)`). The values of each
  font are followed by the old ones where they change (`typo 1061/-212/0 (was 780/-220/300)`).
- `lib.app.fix_vertical_metrics`: `preview()` tells what `run()` would do without changing the font
  (new values, `current` values, `use_typo_metrics`, whether it would change); `notes()` gives the
  messages of a result (OS/2 upgrade, missing reference glyphs, MVAR, line height out of the
  recommended range), the family-wide ones marked; `FamilyMeasure` keeps the `Source` of each
  extreme (`sources()` describes them); `VerticalMetrics.of(font)` reads the current values.

## 3.5.1

### New features

- `converter otf2ttf --no-correct-contours` (`-no-cc`): keeps the converted contours as they are, as
  `ttf2otf` already allows. Until now `otf2ttf` always removed overlaps and tiny contours and
  corrected the direction. Also `lib.convert.otf_to_ttf(correct_contours=...)`, which now says
  "Correcting contours..." as a step of its own.

### Bug fixes

- `converter ttf2otf` and `otf2ttf`: `--tolerance` starts from 0.1. With 0, which was accepted,
  every conversion failed (`max_err must be greater than zero` in `ttf2otf`, no approximation found
  in `otf2ttf`). `lib.convert.ttf_to_otf` and `otf_to_ttf` raise a `ValueError` below
  `convert.MIN_TOLERANCE`.
- `converter ttf2otf -m tx` no longer fills the counters of glyphs with overlapping contours (the
  bowl and stem of b, d, g, often in instances of variable fonts): `tx` now runs without its own
  overlap removal (`-V`), and overlaps are removed by pathops with `--correct-contours`, as in the
  `qu2cu` mode.
- `converter ttf2otf --simplify` is no longer marked as experimental in its help.
- `converter wf2ft` gives back a web font named by `ft2wf` its own name: `font.ttf.woff2` becomes
  `font.ttf`, no longer `font.ttf.ttf` (`Font.get_file_path`).

## 3.5.0

### New features

- `cff set-names --unique-id`: sets the `UniqueID` of the `CFF` table, a number from 0 to 16777215,
  which until now could only be deleted (`cff del-names --unique-id`). Also
  `CFFTable.set_names(UniqueID=...)`.
- `cff del-names --xuid`, `--postscript` and `--base-font-name`: delete the `XUID`, `PostScript` and
  `BaseFontName` values of the `CFF` table, which fonts no longer need and no command could remove.

### Bug fixes

- `post set-attrs` (and the `post.set-attrs` step of `ftcli run`) also updates the `CFF` table of an
  OpenType-PS font, which kept its old values: `ItalicAngle`, `UnderlineThickness`, `isFixedPitch`
  and `UnderlinePosition`, which in `CFF` is the middle of the underline (the one of `post` less
  half the thickness). New: `CFFTable.set_post_values`.
- `ttf2otf` writes the `UnderlinePosition` of the `CFF` table as the middle of the underline: it
  copied the value of `post`, which is its top, so the two tables disagreed by half the thickness.
- `cff set-names` refuses a name that is empty or not ASCII, with a message that says why, before
  any font is touched. Until now `--weight ""` wrote an empty name, a name with accents made a font
  that fails the `opentype/cff_ascii_strings` check of the validators, and a character outside
  Latin-1 made the save fail with a `UnicodeEncodeError`. `CFFTable.set_names` raises a `ValueError`
  for the same values.
- `cff find-replace` changes only the values that contain the old string (the others were rewritten
  too, with their double spaces and the spaces at their ends removed), and leaves the font
  untouched, with an error, when the replacement would leave a name empty or not ASCII, or a font
  name that is not a valid PostScript name or is cut at its hyphen (`SourceSans3-`).
- CID-keyed fonts: `cff set-names --font-name`, `cff find-replace` and `name build-postscript-name`
  also rename the Font DICTs whose names begin with the old font name (`Family-Regular-Kana`), which
  kept it. `cff set-names --version` with a number sets `CIDFontVersion`, where those fonts keep
  their version, instead of adding a `version` name next to the old number.
- `otf autohint` no longer fails on CFF2 (variable) fonts: the hintmask fixes, on by default since
  3.4.5, work on the `CFF ` table only, so they are skipped for CFF2 fonts, with a message.
- `fix italic-angle` on a font without `H` (U+0048), such as a symbol font, now warns and leaves the
  font as it is, instead of failing. In `ftcli run`, the recipe goes on with the next step instead
  of stopping for that font.

## 3.4.5

### New features

- `otf fix-hintmasks`: fixes two hint replacement problems of hinted OpenType-PS fonts, which cause
  kinks and one-pixel steps on rasterizers that apply the hints in both directions (Windows):

  - near-identical overlapping stems, that autohinters put on slightly tapered stems (a right stem
    386-454 at the bottom and 386-458 at the top gets two stem hints, and the hints switch between
    them in the middle of the contour), are merged into one stem when all their edges are within
    `-t/--tolerance` units per 1000 units per em (default 10);
  - when the last segment of a contour ends on its start point under a hintmask that places that
    point with a different stem, the start hintmask is restored before that segment.

  The outlines are not changed. Useful for fonts hinted by other tools, such as FontLab.

### Removed

- `otf autohint -nh/--no-hint-sub`: it had no effect, because `afdko.otfautohint` never reads the
  option (in 4.0.3 and on afdko `develop`). Recipes that set `no_hint_sub` must drop it.

### Improvements

- `os2 fsselection -us/--underscore` and `-ol/--outline` also set the matching bits of
  `head.macStyle` (bit 2 Underline, bit 3 Outline), as `-bd` and `-it` already did for Bold and
  Italic: the OpenType spec wants `macStyle` to agree with `fsSelection`. `fix fs-selection` copies
  them from `fsSelection` too. Negative and strikeout have no `macStyle` bit.
- `otf autohint` applies the `otf fix-hintmasks` fixes after hinting (`-no-fh/--no-fix-hintmasks` to
  turn them off). `afdko.otfautohint` produces both problems: on Source Sans 3 Regular it merges
  stems in 68 glyphs (`m`, `n`, `u`...) and restores the start hintmask in 27.

## 3.4.4

### Bug fixes

- `name find-replace -x/--skip-name-ids` had no effect: the name IDs to skip were taken out of a
  copy of the list of IDs to process, which was then thrown away, so they were replaced too. Found
  while building the name tab of FontThings.

## 3.4.3

### Bug fixes

- TrueType fonts with a format 2 `post` table could be reported as modified, and saved, with no
  change: fontTools drops the glyph names that `post` keeps after decompiling (its `glyphOrder`
  attribute) once the glyph order is read, and the comparison counted that as a change. Seen with
  `ftcli run` and in FontThings, where `fix monospace` after `fix italic-angle` saved IBM Plex Sans
  unchanged. The comparison now leaves that attribute out, as the change reports already did.

## 3.4.2

### Improvements

- Faster start: about 100 ms less for every `ftcli` command and for `import foundrytools_cli.lib`
  (`ftcli --help` 417 -> 317 ms, `import foundrytools_cli.lib` 279 -> 178 ms). afdko, ttfautohint,
  defcon, ufo2ft, cffsubr and skia-pathops are now imported only by the functions that use them. A
  test checks that importing the library and the command line loads none of them.

### Bug fixes

- `fix italic-angle` no longer changes fonts whose angles are already right. The `post`, `hhea`
  caret and CFF angles were compared with the measured slant after rounding both to integers, so
  values on the two sides of a .5 boundary never matched (a caret of 259/1000 is -14.52°, a measured
  slant of -14.49° rounds to -14): the font was reported and saved again on every run, with the same
  values. An angle now matches when it is within 0.5° of the measured slant, so an angle between
  0.5° and 1° off, which rounding sometimes accepted, is now corrected.

## 3.4.1

### Bug fixes

- `ftcli assistant commit` no longer fails on fonts with an OS/2 table older than version 4 (for
  example Source Sans 3 and IBM Plex Sans). The bits 8 (WWS) and 9 (oblique) of fsSelection exist
  only in version 4 and later, so they are left untouched there; an oblique style logs a warning
  that the oblique bit was not set.

## 3.4.0

### Breaking changes

Library APIs added in 3.1.0 for a planned desktop app, which is no longer planned, were removed. The
`ftcli` commands never used them, and nothing changes for the command line.

- `foundrytools_cli.lib.utils.inspection` (`FontInfo`, `AxisInfo`, `NamedInstanceInfo`,
  `inspect_font`, `incompatibility`, `clear_cache`, `CONVERSIONS`).
- `convert.instance_at`, `convert.organized_output_dir`, `convert.organization_level_name` and
  `convert.ORGANIZATION_CRITERIA`.
- `afdko_tools.set_afdko_bin_dir`, `afdko_tools.hide_console_windows` and
  `afdko_tools.CREATE_NO_WINDOW`; the AFDKO tools are no longer looked for in a PyInstaller bundle.
- The `should_stop` parameter of `batch.run_batch` and `BatchResult.cancelled`.

`ftcli assistant commit` now links the regular (400) and bold (700) weights by default, as if
`-ls 400 700` were given. The regular weight gets the family name alone in nameID 1 (`My Font`, not
`My Font Regular`), and the bold weight joins its family with the bold flag and `Bold`/`Bold Italic`
in nameID 2; nameID 16/17 are then removed where they equal nameID 1/2. The other weights are
unchanged. `-ls` still links another pair (`-ls 300 600`); the new `--no-linked-styles` gives the
previous names. In the library, `NamingOptions.linked_styles` defaults to the new
`DEFAULT_LINKED_STYLES` (`(400, 700)`), and `None` links no weights. An `assistant_options.json`
saved by an earlier version without `-ls` holds `"linked_styles": null`, so it keeps linking no
weights.

### Changes

- New `font simplify-contours`: merges adjacent smooth curve segments when the result deviates from
  the outline by no more than `--tolerance` font units (default 1), keeping extrema and corners and
  adding the missing extrema (the merge of `ttf2otf --simplify`, for fonts that are already TrueType
  or PostScript). TrueType curves are converted to cubic curves for the merge and back to quadratic
  curves (1 more unit of deviation at most). A contour (TrueType) or glyph (PostScript) is replaced
  only if it gets fewer points or lacked extrema. Static fonts only; the modified glyphs lose their
  hinting, `--keep-hinting` keeps that of the others. Also `Font.simplify_contours`, `glyf`/`CFF`
  `simplify_contours` and `font.simplify-contours` in recipes. On IBM Plex Sans: 15,064 -> 14,054
  points (TTF), 31,647 -> 31,205 (OTF).
- `font add-extremes`, TrueType fonts:
  - Fixed: the `hmtx` left side bearings now follow the new `xMin` of the modified glyphs, and of
    the composite glyphs that use them. Before, the glyphs could be shifted horizontally when
    rendered.
  - The curves that are not split keep their implied on-curve points. Before, every implied point of
    a modified glyph became explicit: on a slanted IBM Plex Sans, 867 extrema added 4,314 points
    instead of about 2,600.
  - An implied on-curve point that is an extremum now becomes explicit, so that hinting can move it.
    Well-made fonts can now be modified (2 glyphs in IBM Plex Sans).
  - The off-curve points next to a new extremum stay level with it after rounding.
- `font add-extremes`: the modified glyphs always lose their hinting (TrueType instructions refer to
  the old point numbers). `--keep-hinting` now keeps the hinting of the other glyphs only, and a
  warning asks to hint the font again. The command is built from the operations catalog, so
  `ftcli run` recipes can use `font.add-extremes`.
- `ftcli run` recipes can use the 11 `os2` commands (`os2.set-attrs`, `os2.fsselection`,
  `os2.recalc-x-height`...). The `os2` commands are now built from the operations catalog, like the
  `fix` commands; their options, help and output are unchanged.
- Operations catalog: `Param` accepts integer `choices` and a `validate` callable, a `bool`
  parameter with default `None` means "leave as it is" (`--flag/--no-flag`), and
  `Operation(requires_any=True)` refuses a call that sets nothing. A required option built from the
  catalog is reported as missing by the command line again.
- `ftcli run` recipes can use the 12 `name` commands (`name.set-name`, `name.find-replace`,
  `name.del-names`, `name.build-full-name`...). The `name` commands are now built from the
  operations catalog; their options, help and output are unchanged. In a recipe, `name_ids` and
  `skip_name_ids` are lists, e.g. `{"op": "name.del-names", "params": {"name_ids": [13, 14]}}`.
- Operations catalog: `Param(multiple=True)` takes a list of values (a repeatable option on the
  command line). New `Font.postscript_name_mismatch()`.
- `ftcli run` recipes can use the `hhea` commands (`hhea.set-attrs`, `hhea.recalc-caret-offset`) and
  `post.set-attrs`. These commands are now built from the operations catalog; their options, help
  and output are unchanged.
- `ftcli run` recipes can use the `ttf` commands (`autohint`, `dehint`, `decompose`, `scale-upm`),
  the `otf` commands except `recalc-stems` and `recalc-zones` (`autohint`, `dehint`, `subr`,
  `desubr`, `check-outlines`, `round-coordinates`), and `font remove-glyphs`, `font rename-glyph`
  and `font rename-glyphs`. These commands are now built from the operations catalog; their options
  and help are unchanged. `ttf decompose` lists the decomposed glyphs in alphabetical order, and an
  unreadable `font rename-glyphs --source-file` is reported as
  `Invalid value for '-s' / '--source-file'`.
- Operations catalog: a `Path` parameter (an existing file; a string in a recipe), and
  `Operation(requires_any_message=...)`. `requires_any` also counts an empty list as not given.

## 3.3.0

### Breaking changes

- `fix unreachable-glyphs` was removed. Use `font remove-glyphs -u`, which removes the same glyphs
  but leaves the rest of the font as it is (`fix unreachable-glyphs` subset the whole font, and also
  dropped the Macintosh `cmap` subtable). The `fix.unreachable-glyphs` operation is no longer in the
  catalog, so `ftcli run` recipes cannot use it.

### Changes

- Fixed `gsub rename-feature` corrupting the `GSUB` table: after renaming, the feature records were
  sorted by tag without updating the indices that the script/language systems (and the feature
  variations) use to refer to them, so most languages ended up pointing at the wrong features (on
  Source Sans 3, `smcp` -> `ss20` lost `ss02`-`ss05` in the default language).

- `gsub rename-feature` can merge features (`-old smcp -old c2sc -new ss20`: Word applies one
  stylistic set at a time), keep the old features with `--copy`, and name a new stylistic set with
  `--ui-name`. The `FeatureParams` are kept only when they are valid for the new tag (for example,
  not the character variant data of `cvXX` on `ssXX`), and a missing old tag is reported. Library:
  new `GsubTable.merge_features()` and `NameTable.add_ui_name()`.

- New `fix invalid-values`: corrects the values out of the range allowed by the OpenType
  specification, which the OpenType Sanitizer (used by browsers) silently changes when it loads the
  font: `usWeightClass` limited to 1-1000, `usWidthClass` to 1-9, negative `sTypoLineGap`,
  `hhea`/`vhea` `lineGap`, `sxHeight` and `sCapHeight` set to 0, and `fsType` with at most one of
  bits 1-3 (the least restrictive one is kept, as the specification says applies) and no reserved
  bits.

- `fix fs-selection` also sets the bold and italic bits of `head.macStyle` as in `fsSelection`,
  clears the `fsSelection` bits 8-9 when the `OS/2` table is older than version 4 and the reserved
  bits of both fields, and logs the old and new values.

- `converter ft2wf --css-kit` writes better CSS:

  - Variable fonts get the `font-weight` range of their `wght` axis (for example `200 900`) instead
    of the `usWeightClass` value, and the `font-stretch` range of their `wdth` axis. Static fonts
    get `font-stretch` from `usWidthClass`.
  - The feature classes can be combined: `class="ft-smcp ft-onum"` turns on both features. Each
    class sets a custom property (`--ft-smcp: on`) and one rule builds `font-feature-settings` from
    all of them; before, the classes overrode each other and only one feature was applied.
  - Features with a `font-variant-*` equivalent (`smcp`, `onum`, `frac`, `sups`...) also set it.
  - No classes for features that browsers already apply (`kern`, `liga`, `calt`...), for the
    features that shaping engines apply where needed (`ccmp`, `locl`, `mark`, `init`...) or for
    `size`.

- `converter ft2wf --css-kit` also writes, for variable fonts, one custom property per axis
  (`--sourcesans3vf-wght`, with the default value in `:root`) and one class per named instance
  (`.sourcesans3vf-bold`), so that `class="sourcesans3vf-bold"` selects the instance. `wght` is
  applied as `font-weight`, `wdth` as `font-stretch`, the other axes with `font-variation-settings`;
  instances of italic fonts also set `font-style: italic`.

- `converter ft2wf --obfuscate-names` removes the names that identify the font (name IDs 1-6 and
  16-25) instead of replacing them with hashes, so that a web font converted back to TTF/OTF with
  `wf2ft` (or any other tool) has no family, style, full or PostScript name and cannot be installed
  as a desktop font. Browsers do not need these records. The legal records (copyright, trademark,
  license...) and the names referenced by other tables (IDs 256 and above) are kept; the files and
  the CSS `font-family` still use the hashes. Library: `Font.obfuscate_names()` changed in the same
  way.

- `converter ft2wf --remove-unused-glyphs` (and the library `Font.remove_unused_glyphs()`) removes
  only the unreachable glyphs, like `font remove-glyphs -u`: it no longer drops the Macintosh `cmap`
  subtable.

- `otf recalc-zones` and `otf recalc-stems` have `--dry-run` again: they only change values of the
  CFF Private dict, so a dry run logs the old and new values without saving the font.

## 3.2.0

### Breaking changes

- The `ttf` and `otf` commands no longer have `--dry-run`, like the `converter` commands.
- `assistant init -q` is now `-y`/`--yes` (overwrite existing files without asking), so it no longer
  clashes with `ftcli -q`. There is no alias for the old option.

### Glyph-name data

The data used by `cmap rebuild --from-glyph-names`, `cmap remap`, `set-production-names` and the
other glyph-name tools is now generated by `tools/build_glyph_names.py` from the Adobe Glyph List
(AGLFN and AGL, from fontTools), the Glyphs 3 data (from glyphsLib) and FontLab `standard.nam`
4.4.2. Name -> codepoint precedence: AGLFN, Glyphs, AGL, FontLab.

- Names with a variant suffix (such as `c.u`, which mapped `c.u` to U+0443, or `a.sc`) are no longer
  in the data: a variant is never mapped from its name. The suffixes that FontLab uses in names of
  characters are kept (1,716 names): superscripts and subscripts (`a.subs` U+2090, `two.sups`
  U+00B2), enclosed characters (`one.circled` U+2460, `one.paren` U+2474, `A.box`), fullwidth and
  halfwidth forms (`exclam.full` U+FF01), Roman numerals (`one.roman` U+2160) and Bamum
  (`.phaseA`-`.phaseF`). Arabic positional forms (`beh.init`) and vertical forms (`comma.vert`) are
  not mapped to presentation forms. `.sups`/`.superior` and `.subs`/`.inferior` are synonyms:
  `b.sups` is U+1D47 like `b.superior`, `i.subs` U+1D62 like `i.inferior` (FontLab has only one of
  the two). Letters that have no subscript in Unicode, such as `b.subs`, stay unmapped.
- 8 names changed codepoint to follow AGLFN/Glyphs over FontLab: `alef` U+05D0, `kaf` U+05DB,
  `gammasuperior` U+02E0, `Gha` U+01A2, `rtail` U+027D, `ustroke` U+A7B9, `ascript` U+0251,
  `twentyhangzhou` U+5344.
- 1,008 names were added (newer Glyphs 3 names and FontLab synonyms such as `exclamationmark`,
  `dollarsign`, `Dstroke`).
- `*small` and `*superior` names keep their non-PUA codepoints (`Asmall` U+1D00).
- Production names are unchanged. `unicodes_to_names.json` (12 MB) is replaced by
  `production_names.json` (12 KB): only names that are not `uniXXXX`/`uXXXXX` are stored.
- Library: both data files are versioned (`{"version": 1, "sources": ..., "names": ...}`);
  `foundrytools_cli.lib.utils.unicode.UNICODES_TO_NAMES` is replaced by `PRODUCTION_NAMES`
  (codepoint -> production name).

### Help: default values

- Every option with a default value now shows it in `--help` (`[default: ...]`): `-ow/-no-ow` and
  `-rbb/-no-rbb` of all commands, `converter ttf2otf`/`otf2ttf -t`, `font correct-contours -ma`,
  `os2 recalc-unicode-ranges -p`, `utils font-renamer -s`. Defaults written by hand in the help text
  were removed. A test checks that new options show their default.

### Fixes from Fontspector

New `fix` commands, ported from the Fontspector hotfixes:

- `fix unwanted-tables`: removes the tables that should not be in a released font: DSIG, FFTM, TTFA,
  Debg, the VTT and VOLT source tables (TSI0-TSI3, TSI5, TSIC, TSIV, TSIP, TSIS, TSID, TSIJ, TSIB)
  and the Apple AAT tables (morx, kerx, trak, feat, prop and the others in the Fontspector list).
- `fix control-chars`: removes U+0001-U+001F, except U+000D, from every cmap subtable. The glyphs
  stay in the font (`font remove-glyphs -u` removes them).
- `fix weight-class`: sets the `usWeightClass` of variable fonts to the default of the `wght` axis.
- `fix unhinted-gasp`: on TrueType fonts without hinting, sets `gasp` to one 0xFFFF range with value
  0x0F; `--dropout-control` also adds the `prep` program with smart dropout control used by Google
  Fonts.
- `ttf dehint` writes the same `gasp` (dehinter wrote 0x0A, without grid-fitting).
- `converter ttf2otf` no longer adds an empty DSIG table: the tables of the source font are kept as
  they are.
- Library: `CmapTable.remove_codepoints()`, `constants.UNWANTED_TABLES`,
  `lib.app.fix_unhinted_gasp`.

### `font remove-glyphs`

- `-gn` accepts glob patterns: `*` (any characters), `?` (one character), `[...]` (one of the
  characters). `-gn "*.varAlt*"` removes the `.varAlt` glyphs that a variable-to-static conversion
  leaves unreachable. Names and patterns that match nothing are listed.
- New `-u`/`--unreachable`: alone, removes every glyph that is not reachable from the cmap or from
  the OpenType features; with `-gn`/`-gid`, removes only the selected glyphs that are unreachable
  (the reachable ones are kept and listed).
- Library: `glyphs.match_glyph_names()`, `Font.find_unreachable_glyphs()` (without changing the
  font).

### Fixes from the bug reconnaissance

- `os2 recalc-x-height`, `os2 recalc-cap-height` and the flat edges of `otf recalc-zones` measure
  the straight horizontal segments at the top of the letters (the stem of `u`, the arms of `w`)
  instead of the bounding box, which includes the overshoot of round arches and ball terminals: in
  an italic whose `x` has round terminals, sxHeight was the overshoot (511) instead of the flat
  x-height (496), and the x-height zone was `[511, 511]` instead of `[496, 511]`. The bounding box
  is still used when no letter has a flat top, and with `--glyph-name`. Library:
  `Font.calc_x_height()`, `Font.calc_cap_height()`, `glyphs.measure_flat_edge()`.
- `fix monospace` no longer fails on symbol fonts (only a (3, 0) `cmap` subtable): their characters
  are read from U+F020-U+F0FF, and a font without characters is not taken for a monospaced one.
  `fix nbsp-width`, `fix nbsp-missing` and `otf recalc-stems` no longer fail on fonts without a
  Unicode `cmap`.
- CFF2 (variable PostScript) fonts: `cff set-names`, `cff del-names`, `cff find-replace` and
  `otf dehint` skip them ("this command does not apply") instead of failing with `KeyError: 'CFF '`;
  `fix italic-angle`, `fix monospace` and `print font-names` work on them; `fix empty-notdef` says
  that it cannot draw their `.notdef`.
- `os2 fsselection -it/-bd/-rg` keep `fsSelection` and `head.macStyle` consistent: `-it` and `-bd`
  clear the REGULAR bit and set the `macStyle` bits, `-rg` clears the bold and italic bits. Before,
  only the `OS/2` bit was set. `-ol` (outlined) had no effect and now works.
- `name build-full-name`, `build-postscript-name`, `build-unique-id`, `build-version-string` and
  `set-name` without `-p` write the Windows record, and the Macintosh one only if the font already
  has Macintosh names. Before, they added Macintosh records to fonts without them.
- `name build-postscript-name` sets the CFF `FontName` to the new PostScript name.
  `name find-replace`, `cff find-replace` and `cff set-names` warn when the PostScript name and the
  CFF `FontName` end up different.
- `font remove-glyphs` removes glyphs that GSUB rules reach from other glyphs (such as `a`, reached
  from `a.sc`): before, they were silently kept. Glyphs used as components are kept and listed, and
  unknown names and glyph IDs are reported.
- `fix monospace` removes the monospaced metadata of proportional fonts (`post.isFixedPitch`, CFF
  `isFixedPitch`, PANOSE proportion), as its help says.
- `ttf autohint` and `converter otf2ttf --autohint` set `head.flags` bit 3 (round ppem to integers),
  which hinted fonts need.
- `ttf dehint` sets `maxp.maxZones` to 1 instead of 0, and does not save fonts without hinting.
- The messages of the library (such as "Deslanting the glyphs by ... degrees" in `otf recalc-stems`)
  are shown in the `ftcli` format and follow `--debug` and `-q`. Before, the informative ones were
  lost and the warnings were printed as plain text.
- `fix italic-angle` measures the glyph mapped to U+0048, whatever its name.
- `fix empty-notdef` and `fix kern-table` no longer log a warning when there is nothing to fix.
- `cmap rebuild --from-glyph-names` keeps the mappings that no glyph name claims, such as U+00A0 on
  `space` and U+00AD on `hyphen`: only the codepoints that a glyph name stands for are moved to that
  glyph.
- The help of the `fix` commands shows bulleted lists one item per paragraph, without stray spaces.

### `--dry-run`

- A dry run now says where each font would be saved ("Dry run: would be saved to ...") and lists
  what would change, table by table (for example `OS/2 usWeightClass: 400 -> 500`, the `name` and
  `cmap` records added, removed or changed, the tables added or removed). The same list is logged at
  debug level by normal runs with `ftcli --debug`.
- The output folder given with `-out` is no longer created by a dry run.
- `utils font-renamer` and `utils font-organizer` with `--dry-run` now see the names taken by the
  earlier fonts of the same batch, so they report the same conflicts as a real run.
- New `utils sync-timestamps --dry-run`: log the current and the new timestamps without changing
  them.

### `ftcli run` (experimental)

- New `ftcli run RECIPE INPUT_PATH`: run several operations of the catalog on each font, which is
  opened and saved once. `RECIPE` is a JSON file,
  `{"version": 1, "steps": [{"op": "fix.empty-notdef"}, {"op": "fix.italic-angle", "params": {"mode": 3}}]}`,
  and the parameters have the names of the command line options. Steps that do not apply to a font
  are skipped. It takes the options shared by every command (`-out`, `--dry-run`, ...). The help
  lists the available operations. The recipe format may change in any release.

### `ftcli fix`

- Every `fix` command except `vertical-metrics` is now built from the operations catalog. The
  options and the help are unchanged.
- `fix monospace` no longer fails on fonts without a `GDEF` table.
- `fix empty-notdef` shows its warnings ("The '.notdef' glyph is not empty") through the `ftcli`
  logger, like the other commands, instead of as plain text.
- `fix unreachable-glyphs` and `fix transformed-components` list the glyphs sorted by name and
  highlighted, like the other `fix` commands. Before, the order changed from run to run.

### Library

- New `lib.operations` (provisional API, it may change without deprecation): a catalog of font
  operations. Each `Operation` has an id (`fix.overlaps-bit`), a description, typed parameters
  (`Param`), the fonts it applies to and the function that runs it, which returns an
  `OperationResult` (changed or not, and the messages) instead of logging. `get_operation()` and
  `all_operations()` read the catalog. `lib.operations.fix` has the `fix` operations (all but
  `vertical-metrics`, which works on whole families). A `Message` can report a checked value (`old`,
  and `new` when it was changed), as `fix italic-angle` does.
- New `Font.changes()` and `changes()` on the table wrappers: the changes made since the font was
  loaded, as readable lines, grouped by table.
- New `Font.is_cff` (the font has a `CFF ` table; `is_ps` is also true for CFF2 fonts),
  `NameTable.has_mac_names` and `OS2Table.clear_monospaced_panose()`.

## 3.1.0

### `hhea recalc-caret-offset`

- The caret offset is calculated in Python with the method of `makeotf`, instead of converting the
  font to Type 1 with `tx` and rebuilding it with `makeotf`: no AFDKO tools, no temporary files, and
  much faster. The italic angle is read from the `post` table (makeotf used the CFF `ItalicAngle` of
  PostScript fonts). On TrueType fonts the result can differ by 1 unit from the old one, because
  `tx` merged some quadratic curves and dropped implied on-curve points.

### `ftcli assistant`

- The fonts data is now saved as `ftCLI_files/fonts_data.json`, with a format version and real
  booleans and numbers, instead of `fonts_data.csv`. A `fonts_data.csv` written by earlier versions
  is still read: `commit` uses it as it is and says so, `ui` converts it to `fonts_data.json`, and
  `init` asks whether to convert it or rebuild the data from the fonts (`-q` rebuilds it). The CSV
  file is never deleted.
- New `assistant commit --save-options` flag: save the naming options of the run in
  `ftCLI_files/assistant_options.json`. When the file exists, `commit` says that it reads it and
  uses the saved value of each option not given on the command line. Without the file nothing
  changes.

### `converter otf2ttf`

- New `--autohint` flag: autohint the converted fonts with ttfautohint, as Fontvertx does. Off by
  default.

### `converter ttf2otf -m tx`

- `sfntedit` is no longer used: the CFF table written by `tx` is inserted with fontTools, and the
  temporary files go to a temporary folder instead of the output folder. The fonts written are the
  same, byte for byte.

### Library

- `HheaTable.calc_caret_offset(italic_angle=None)` calculates the caret offset without changing the
  font. The `lib.app.recalc_caret_offset` module and its `RecalcCaretOffsetError` were removed.
- `HheaTable.calc_caret_slope_run(italic_angle)` used the angle of the `post` table even when an
  angle was given.
- `lib.utils.css_kit` is renamed `lib.utils.css_builder`; the old name is not kept.
- AFDKO tools: `set_afdko_bin_dir()` names the folder of the AFDKO executables, which is searched
  first; applications frozen with PyInstaller are searched in their bundle folder.
- On Windows, `run_afdko_tool()` no longer opens a console window, and the new
  `hide_console_windows()` does the same for the tools that cffsubr and ttfautohint-py start. GUI
  applications call it once at startup.
- `Font.remove_non_windows_names()` is replaced by `NameTable.keep_platforms(platform_ids)`
  (`font.t_name.keep_platforms([3])`); the old method is not kept.
- `otf_dehint.has_hints(font)` is now `CFFTable.has_hints()`.
- New `OS2Table.set_monospaced_panose()`, used by `fix monospace`.
- `GsubTable.get_feature_tags()` returns an empty set when the table has no `FeatureList` (it
  raised). `Font.get_features()` uses it for GSUB.
- `Font.obfuscate_names()` writes through the `name` and `CFF` wrappers, so that their `is_modified`
  reports the change.
- `CFFTable.set_names()` and `del_names()` have correct type hints (`str` and `bool` values).
- New `lib.batch` module: the engine that runs a task on many fonts and saves them, without logging.
  `run_batch()` returns a `FontResult` per font (status, output file, error, time), takes progress
  callbacks and a `should_stop` callable; `process_font()`, `save_font()` and `output_path()` do the
  single steps. `SaveOptions` moved there from `cli.utils.task_runner`, and the commands'
  `TaskRunner` now runs on it, with the same output and exit codes.
- New `lib.convert` module with the conversions of the `converter` commands, which now run on it:
  `ttf_to_otf()`, `ttf_to_otf_tx()`, `otf_to_ttf()`, `sfnt_to_web()`, `export_instances()`,
  `extract_collection()` and `converted_file_path()`. They report their steps through an `on_log`
  callable instead of logging. `lib.batch.save_font()` and the `lib.convert` functions create a
  missing output folder.
- `lib.convert` also has `instance_at()` (an instance at any axis values, for `export_instances()`),
  `organized_output_dir()` and `organization_level_name()` (output subfolders by family, format,
  outlines, UPM, tolerance or simplification, from Fontvertx), and `otf_to_ttf(autohint=...)`.
- New `lib.utils.inspection`, from Fontvertx: `inspect_font()` reads the format, outlines, UPM,
  axes, named instances and names of a font or collection, and `incompatibility()` tells why a
  `converter` command does not apply to it.
- New `lib.assistant.session`: `AssistantProject` (styles mapping, fonts data and commit options of
  an `ftCLI_files` folder: scan, load, save, recalculate rows, name preview, collisions) and
  `commit_row()`. The `assistant` commands run on it.
- `lib.assistant.fonts_data`: `write_fonts_data()` writes JSON; `read_fonts_data()` reads JSON, or
  the old CSV when the file name ends with `.csv`. `FontRow.to_csv()` is replaced by `to_dict()` and
  `from_dict()`, which checks the type of each value.

## 3.0.1

### All commands

- `-h` shows the help of every group and command. Before, it worked only on the commands that take
  the shared options (`ftcli -h`, `ftcli fix -h`, `ftcli print font-info -h` failed).
- The AFDKO tools (`tx`, `sfntedit`, `makeotf`) are found next to the Python interpreter even when
  it is not on `PATH` (a virtual environment that is not activated, pipx, uv tool). Before,
  `ttf2otf -m tx` and `hhea recalc-caret-offset` failed there.
- `otf autohint` and `otf check-outlines` no longer leave temporary files behind (the UFO that
  `checkoutlinesufo` makes included), and keep the WOFF/WOFF2 flavor of web fonts (it was lost).
- The exit status is 1 when a font fails (the task raises or logs an error) or when no font is
  found, so that scripts and CI can tell. Fonts that a command does not apply to (`ttf dehint` on an
  OTF) are skipped with a warning, not counted as failures.
- Errors are logged on one line. `ftcli --debug` logs the traceback too, `ftcli -q/--quiet` only
  warnings and errors. Error messages containing `<` no longer break the colored log.
- With more than one font, a summary closes the log: "12 fonts: 9 saved, 3 unchanged, 0 failed".
- `print font-info`, `print font-names` and `print instances` have `-r/--recursive`, close the
  fonts, go on after a font that fails, and print names containing `[...]` (they stopped with a rich
  MarkupError). `print font-names` lists the platforms in order; `print instances` puts each
  coordinate under its axis.

### Bug fixes

- `otf autohint` set the `head.modified` timestamp to the current time even without
  `-rts/--recalc-timestamp`: the font hinted by `otfautohint` was copied in memory with the
  fontTools default `recalcTimestamp=True`. The timestamp is now set only on save and only with
  `-rts`. In the library, `Font(ttfont)` and `Font.reload()` no longer set the timestamp of the
  font, and a `TTFont` assigned to `Font.ttfont` takes the `recalcBBoxes`/`recalcTimestamp` options
  of the one it replaces (before, `-rts` worked after `ttf autohint` and `otf check-outlines` only
  by chance).

- `converter var2static`: the name records from ID 256 up (stylistic set and character variant
  names) are renumbered by name ID, so all the languages of a name keep the same ID. Before, each
  record got its own ID, in random order, and the `GSUB` feature names pointed to the wrong strings.
  The names of character variants (label, tooltip, sample text, parameters) are kept and remapped
  too.

- `converter ttf2otf -m tx --no-correct-contours` saved the `CFF` table built in memory over the one
  made by `tx`. With `-upm`, `tx` ran twice. A failure of `tx` or `sfntedit` is now an error.

- `font rename-glyph` saved the font even when the glyph did not exist.

- `name find-replace -p` was ignored: all the platforms were changed.

- `os2 upgrade`: `-t/--target-version` is required (it failed without it); a version not higher than
  the current one is logged and the font is not saved (it was an error).

- `gsub rename-feature` and `font del-table` check the tag (1-4 ASCII characters) and pad it:
  `-t CFF` finds the `CFF ` table. A tag of 5 or more characters made the save fail.

- `os2 set-attrs -vid` rejects vendor IDs that are not ASCII (the save failed).

- `ttf scale-upm` does not save fonts that already have the target UPM.

- `fix nbsp-width` logs a warning, instead of an error, when the font has no non-breaking space.

- `otf dehint` does not save fonts without hints; `otf check-outlines` does not save fonts whose
  outlines did not change.

- `otf round-coordinates` has the `-dh/--drop-hinting-data` option, as `otf dehint`.

- `print font-info` no longer counts `GlyphOrder` among the tables.

- `converter ttc2sfnt`: two fonts of a collection with the same PostScript name overwrote each
  other; the second one now gets a `#1` suffix. A font that fails no longer stops the collection,
  and "no font collections found" is an error.

- `utils font-organizer` failed when INPUT_PATH is a file; fonts without a family name go in an
  "Unknown family" folder.

- `fix vertical-metrics` and `otf recalc-zones --family`: a font that cannot be measured no longer
  stops the command before any font is saved.

- `font rename-glyphs` reads the source font once, and stops with an error when the fonts do not
  have the same number of glyphs (only the first glyphs were renamed).

- `utils sync-timestamps` opens one font at a time.

### Changed options

These changes break scripts that use the old options; the old spellings are not kept.

- `post`: is now a group like the other tables; `ftcli post INPUT_PATH` becomes
  `ftcli post set-attrs INPUT_PATH`.
- `otf autohint`: `-d/--decimal` keeps decimal coordinates, as in `otfautohint`; without it the
  coordinates are rounded. Before, `-d/--decimal` turned rounding on, the opposite of its name, and
  `-no-d` turned it off.
- `os2 upgrade`: `-v/--target-version` becomes `-t/--target-version`.
- `utils font-organizer`: `-v/--sort-by-font-revision` becomes `-rev`.
- `name find-replace`: `-s/--skip-name-ids` becomes `-x/--skip-name-ids` (`-s` is the string in the
  other `name` commands).
- `name del-names`: without `-l`, the names are deleted in all languages (it was English only).
- `font del-table`: deleting a table the font needs (`head`, `hhea`, `maxp`, `OS/2`, `name`, `cmap`,
  `post`, `hmtx`, `glyf`, `loca`, `CFF `, `CFF2`) needs `--force`.
- Boolean options have a short form for both sides: `-co/-no-co` (`--correct-contours`),
  `-subr/-no-subr` (`--subroutinize`).

### New options

- `--dry-run` on every command that saves fonts: the command runs and logs what it changes, but no
  font is saved. It replaces the `--dry-run` of `cmap rebuild`. `utils font-renamer` and
  `utils font-organizer` have `--dry-run` too: they log the old and new paths without moving files.
- `name set-name -l/--language-string` sets the name in a language other than English.
- `cff set-names --font-name` checks the PostScript name (at most 63 printable ASCII characters,
  without spaces and `[](){}<>/%`).
- `os2 recalc-x-height` and `os2 recalc-cap-height` find the glyph through the cmap (`x`, `H`)
  instead of by name, log the old and new values, and fail on fonts with `OS/2` version 1 or lower.
- `converter otf2ttf` and `converter var2static` honor `-rtb`; `var2static` also honors `-rbb` and
  `-rts`.
- The README explains how to enable shell completion.

### `fix nested-components` (new)

- Flattens nested components (fontbakery/fontspector `nested_components`): a component that
  references a composite glyph is replaced by that glyph's own components, with combined offsets and
  transformations. Glyphs stay composite, so outlines and point numbering do not change.
- Works on variable fonts: the `gvar` deltas of the flattened glyphs are rebuilt, so the outlines
  are the same at every location. Glyphs that cannot be flattened exactly (components positioned by
  point matching, Apple scaled offsets with a transformation) are left unchanged and reported.

### `fix overlaps-bit` (new)

- Sets the overlap flag (`OVERLAP_SIMPLE` on simple glyphs, `OVERLAP_COMPOUND` on composite glyphs)
  on the glyphs whose contours overlap and clears it on the others (fontbakery/fontspector
  `overlaps_bit`). A glyph overlaps when two contours wound in the same direction cover the same
  area, components included. Variable fonts are checked at the default location and at the peak of
  every `gvar` region. `-m/--mode set` and `-m/--mode clear` do half of the job.

### `font correct-contours`

- `--keep-hinting` and `--keep-unused-subroutines` had no effect with Click 8.5: hinting and unused
  subroutines were always removed.

### `fix duplicate-components`

- In variable fonts, the `gvar` deltas of the removed components are dropped too. Before, the point
  count of `gvar` no longer matched the glyph and the font could not be read back. A component is a
  duplicate only if it also moves the same way in every region.
- The log says which glyphs had duplicates removed (it said "Decomposed glyphs").

### `ttf decompose`

- Variable fonts are skipped: decomposing them left `gvar` out of step with the outlines.

### `converter ttf2otf`

- `--recalc-hinting-data` gives the converted fonts hinting zones and stems, as
  `otf recalc-zones --replace` and `otf recalc-stems` compute them. Without it, their Private dict
  is empty and `otf autohint` fails with "at least four values in its BlueValues array". In a test
  on Source Sans 3 and Roboto rendered with FreeType at 9-24 px, recalculating and autohinting
  aligned 100% of the x-height and cap height glyphs, as in the fonts hinted by Adobe; autohinting
  without zones (`-nzs`) aligned 80-93%.

### `otf recalc-zones`

- Zones are measured per category (descender, baseline, x-height, figures, cap height, ascender):
  the flat edge is the most common edge of glyphs such as H, x and n, the overshoot the median edge
  of round glyphs such as O and o. Before, a zone was made of the two most common heights, which
  could be two overshoots or the same value.
- Zones are no taller than BlueScale allows (BlueScale × zone height < 1). Fonts without BlueScale
  and BlueShift, such as fonts converted from TrueType, get the Type 1 defaults scaled to their
  units per em (0.019348 and 14 at 2048 UPM).
- The zones that are not measured (small caps, superior figures...) are kept. `--replace` replaces
  all the zones; `-z NAME=FLAT,OVERSHOOT` sets a zone by hand.
- Glyphs are found through the cmap: fonts without some letters, or with glyph names that are not
  the characters (CID-keyed fonts), no longer fail.
- The result no longer depends on the order of a set (it changed between runs), the first pair of
  BlueValues is always the baseline zone, and zones that are too close are merged or dropped without
  errors.
- `--family` also sets FamilyBlues and FamilyOtherBlues: the zones of the standard face of each
  family (the upright font with the weight closest to 400) go to the other fonts of the family,
  where they differ from their own zones, as Adobe does in Source Sans 3. Fonts are grouped by
  typographic family name, or all together with `--single-family`.

### `otf recalc-stems`

- Italic fonts are deslanted by their italic angle (`--italic-angle` to override) before measuring:
  StdVW of Source Sans 3 Italic was 60 and is now 76 (Adobe: 79). StemSnapV of italic fonts contains
  only StdVW.
- StemSnapH and StemSnapV always contain StdHW and StdVW, as the Type 1 specification requires.
- A width found in a single glyph, or wider than twice StdHW/StdVW, no longer gets into StemSnap.
  With `--max-h-stems` / `--max-v-stems` above 2, widths found in a single glyph fill the slots that
  the more frequent widths leave empty, so that these options take effect again.
- Width groups use the mean of their widths weighted by count instead of the most frequent one.
- `--max-h-stems 1` / `--max-v-stems 1` write `[StdHW]` / `[StdVW]` instead of removing the array.
- `--report` logs the most frequent stem widths and their glyphs without changing the fonts.

### `font set-production-names`, `font rename-glyph(s)`

- Renaming glyphs no longer rebuilds the cmap from glyph names: the existing mappings are renamed in
  place, in every subtable. Before, every mapping that the glyph names did not explain was lost and
  some wrong ones were added (on IBM Plex Sans: U+00B5, U+2126, U+2206, U+F6D7, U+F6D8 and U+0000
  lost, U+1FED and U+1FEE added), Unicode Variation Sequences (format 14) and Macintosh subtables
  were dropped and symbol fonts were turned into Unicode fonts.
- Production names come from the cmap first (`Delta` mapped to U+2206 becomes `uni2206`, not
  `uni0394`), then from the base glyph for suffixed names (`uni00E9.sc` → `eacute.sc`), from the
  glyph name (`uni00e8`, `u1F600`) and from the components of ligatures (`uni0066_uni0069` → `f_i`).
- Two glyphs no longer get the same name: a glyph whose production name is taken is left as it is,
  with a warning (if only one of the glyphs that want the name is mapped, that one gets it).
- Renaming no longer fails on save with `KeyError` when tables such as `hmtx`, `glyf`, `GSUB` or
  `GPOS` were loaded before.
- TrueType fonts with a format 3 `post` table, which do not store glyph names, are skipped with a
  warning.
- `--store-names` sets the `post` table of those fonts to format 2, so that the production names are
  saved.
- Glyph names `division` and `dash` no longer stand for U+2215 and U+00AD (a `division` glyph is
  more often ÷), and `nonmarkingreturn` stands for U+000D (the Macintosh name of the carriage
  return) instead of U+00AD. This affects `set-production-names` and `cmap rebuild` for unmapped
  glyphs with those names.

### `font sort-glyphs`

- The glyphs are sorted from the font in memory instead of the file on disk: changes made before
  sorting are taken into account, and fonts opened from a stream can be sorted. The `ufo-extractor`
  dependency was removed.

### `cmap`

- `cmap rebuild` no longer rewrites the cmap: the new mappings are added to the existing Unicode
  subtables, and the other subtables (Macintosh, Unicode Variation Sequences) are kept. Format 12
  subtables are created only when a codepoint above U+FFFF is added. Unmapped glyphs whose codepoint
  is already used by another glyph are listed (before, they were ignored silently).
- `cmap rebuild --dry-run` logs the changes without saving the fonts.
- `cmap rebuild --from-glyph-names` replaces `--remap-all` (still accepted, with a deprecation
  warning). It replaces the cmap with the mappings the glyph names stand for, and lists the mappings
  that are removed, changed and added.
- Symbol fonts (only a 3, 0 subtable) are skipped with a warning instead of failing.
- New `cmap check`: subtables, missing Windows Unicode subtables, legacy Macintosh subtables,
  Unicode subtables that disagree with each other, unmapped glyphs that `cmap rebuild` would map,
  unmapped glyphs whose codepoint is taken, glyph names that stand for another codepoint than the
  mapped one, glyphs mapped to several codepoints. The fonts are not changed.
- New `cmap drop-mac`: removes the legacy Macintosh (platform 1) subtables.

### Library

- `CmapTable.find_mappings_from_glyph_names()`, `add_mappings()`, `diff_from_glyph_names()`,
  `rebuild_from_glyph_names()` (returns a `CmapDiff`) and `remove_mac_subtables()`;
  `rebuild_character_map()` keeps the existing subtables, and its `remap_all` argument is
  deprecated. `get_unmapped_glyphs()` ignores symbol and Macintosh subtables. New
  `lib.app.cmap_check.run()` returns a `CmapReport`. `unicode.update_character_map()` was removed.
- `CmapTable.rename_glyphs()`, `is_symbol_only()`, `get_unicode_map()` and `get_glyph_codepoints()`;
  `CmapTable.table` stays the font's table after `rebuild_character_map()` (before, later changes
  went to a detached copy).
- `glyphs.store_glyph_names()` and `Font.set_production_names(store_names=...)`.
- `glyphs.has_stored_glyph_names()`, `unicode.codepoint_from_glyph_name()` and
  `unicode.production_name_from_codepoint()`. Unused helpers in `lib.utils.unicode` were removed
  (`unicode_from_glyph_name`, `friendly_name_from_uni_str`, `_cmap_from_reversed_cmap`,
  `_get_multi_mapped_glyphs` and private helpers).
- `Font.rename_glyphs()` raises `ValueError` if the new names are not unique.
- `otf_recalc_zones.run` returns a `ZonesResult` (BlueValues, OtherBlues, the measured zones, the
  kept zones and the Font DICT index) and takes `specs`, `keep_existing` and `overrides` instead of
  glyph name lists.
- `otf_recalc_stems.run` returns a `StemsResult`; it still unpacks as
  `std_hw, std_vw, stem_snap_h, stem_snap_v`, but StemSnap values are never `None`.
- `CFFTable` supports CID-keyed fonts: `is_cid`, `private_dicts`, `get_fd_index()`, and an
  `fd_index` argument for `get_hinting_data()` and `set_hinting_data()`. Opening a CID-keyed font no
  longer fails with `AttributeError: Private`.

## 3.0.0

FoundryTools, the font library that FoundryTools-CLI was built on, is now part of this package. The
library and the command line interface are released together as `foundrytools-cli`.

### Migrating from 2.x

The `foundrytools` dependency is gone: the library ships inside `foundrytools-cli` as
`foundrytools_cli.lib`. The `ftcli` command is unchanged.

Code that imports the library needs new import paths:

- `foundrytools.X` → `foundrytools_cli.lib.X`
- `foundrytools.lib.<module>` → `foundrytools_cli.lib.outlines.<module>`
- `foundrytools.lib.font_finder` → `foundrytools_cli.lib.utils.font_finder`
- `foundrytools.lib.unicode` → `foundrytools_cli.lib.utils.unicode`
- `foundrytools_cli.commands.X` → `foundrytools_cli.cli.commands.X`
- `foundrytools_cli.utils.X` → `foundrytools_cli.cli.utils.X`

For example, `from foundrytools import Font, FontFinder` becomes
`from foundrytools_cli.lib import Font, FontFinder`.

Other notes:

- The library never imports from the command line layer (click, rich, loguru); it logs with the
  standard `logging` module.
- afdko stays pinned to 4.0.3: installing 5.x requires native build tools (several GB).
- Python 3.11 or later is still supported.

### Conversions (improvements from Fontvertx)

- `ttf2otf`: the quadratic-to-cubic conversion handles contours without on-curve points exactly,
  decomposes composite glyphs in a single pass and lists the glyphs with such contours.
- `ttf2otf --simplify` (0-3, experimental): merges adjacent smooth curve segments to reduce the
  number of points. Extrema and corners are always kept.
- `ttf2otf` builds a missing PostScript name from the family and style names, and renames glyph 0 to
  `.notdef` when needed, as CFF requires.
- `otf2ttf` removes overlaps and fixes the contour direction after the conversion.
- Fixed: the minimum contour area was scaled linearly with unitsPerEm instead of quadratically, so
  fonts above 1000 UPM lost larger contours than intended.
- Fixed: the CFF version of a font at 1.010 was written as "1.10"; the italic angle in the `post`
  table is no longer rounded.
- Fixed: a failed TrueType autohint no longer turns a WOFF or WOFF2 font into an SFNT.
- Fonts are found before processing starts, so files saved into the input folder are not processed
  again; fonts are opened one at a time, and unreadable files and folders are skipped.
- `ft2wf`: new `--obfuscate-names`, `--remove-unused-glyphs`, `--remove-non-windows-names`,
  `--remove-dsig` and `--css-kit` (writes a `fonts.css` with `@font-face` rules and feature
  classes).
- `var2static` also converts CFF2 variable fonts, and rebuilds the names of an instance when the
  STAT table cannot provide them.
- `ttc2sfnt` builds a missing PostScript name before using it as file name.

### fix vertical-metrics

- New `--method`: `gf` (default, the Google Fonts scheme), `bbox` (the previous behaviour) and
  `keep-line-height`.
- With `gf`, a line height below `--min-line-height` (default 1.2 em, 0 disables it) is enlarged,
  splitting the extra space between ascender and descender.
- New `--ascender`, `--descender` and `--line-gap` overrides, and `--single-family`.
- Fonts are grouped by typographic family, and the glyphs are measured instead of trusting
  `head.yMin`/`yMax`; variable fonts are measured at their named instances and axis corners.
  Families with mixed unitsPerEm are supported.
- Fixed: with `-r`, fonts in subfolders were saved with metrics measured on the parent folder only.
- OS/2 is upgraded to version 4 when needed, so that USE_TYPO_METRICS can be set. Family-wide
  warnings are printed once per family.

### ftcli assistant

- `ftcli assistant` (`init`, `ui`, `commit`) is back, ported from version 1.
- Optical sizes (Caption, Text, Display...) are read from the STAT table, recognized in names and
  placed in the family names; new `--optical-elidable`, `-kopt` and `-sopt`.
- The WWS bit and nameID 21/22 are set from the optical size.
- `commit` stops without writing anything when two fonts would get the same names.
- Many bugs of version 1 are fixed; see [#447](https://github.com/ftCLI/FoundryTools-CLI/pull/447)
  for the list.
- Default widths now follow the OpenType specification; existing `styles_mapping.json` files keep
  working.

### Other changes

- Commands no longer save a font when nothing changed: they print "No changes made" (for example a
  repeated `os2 fsselection`, or `cff find-replace` with no match). Library: new `Font.is_modified`
  and `Font.mark_modified()`.
- Fixed: `cff set-names` without `--font-name` set the font name to "None".
- Fixed: `cff del-names` did not remove a name that had already been read.
- Fixed: `Font.del_table` did not remove a table that was already loaded.
- Fixed: `hhea recalc-caret-offset` saved WOFF and WOFF2 fonts without their flavor.
- The font operations of `hhea recalc-caret-offset` and `fix legacy-accents` moved to the library
  (`foundrytools_cli.lib.app`).
- Library: `Font` is split into the `conversion`, `glyphs` and `style_flags` modules;
  `foundrytools_cli.lib.core.font` still exports every name and `Font` keeps all its methods.
- The test suite runs in CI on Python 3.11 to 3.15.
