from pathlib import Path

import pytest

from foundrytools_cli.lib import Font
from foundrytools_cli.lib.batch import (
    FontStatus,
    SaveOptions,
    SavePolicy,
    output_path,
    process_font,
    run_batch,
    save_font,
)


def _set_weight(font: Font, weight: int = 500) -> bool:
    font.t_os_2.weight_class = weight
    return font.t_os_2.is_modified


def _fonts(*paths: Path) -> list[Font]:
    return [Font(path) for path in paths]


def test_output_path_follows_options(ttf_path: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    with Font(ttf_path) as font:
        path = output_path(font, SaveOptions(output_dir=out_dir, suffix="_new"))
        assert path == out_dir / f"{ttf_path.stem}_new.ttf"
        font.to_woff2()
        assert output_path(font, SaveOptions(output_dir=out_dir)).suffix == ".woff2"


def test_output_path_numbers_existing_file(ttf_path: Path) -> None:
    with Font(ttf_path) as font:
        assert output_path(font, SaveOptions(overwrite=True)) == ttf_path
        assert output_path(font, SaveOptions()).name == f"{ttf_path.stem}#1.ttf"


def test_save_font_dry_run_writes_nothing(ttf_path: Path, tmp_path: Path) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    with Font(ttf_path) as font:
        path = save_font(font, SaveOptions(output_dir=out_dir, dry_run=True))
        assert path.parent == out_dir
        assert not path.exists()
        path = save_font(font, SaveOptions(output_dir=out_dir))
        assert path.exists()


def test_process_font_saves_when_changed(ttf_path: Path, tmp_path: Path) -> None:
    with Font(ttf_path) as font:
        result = process_font(font, _set_weight, SaveOptions(output_dir=tmp_path))
    assert result.status is FontStatus.SAVED
    assert result.out_file is not None and result.out_file.exists()
    assert result.file == ttf_path
    assert result.elapsed >= 0
    with Font(result.out_file) as saved:
        assert saved.t_os_2.weight_class == 500


def test_process_font_task_options(ttf_path: Path, tmp_path: Path) -> None:
    with Font(ttf_path) as font:
        result = process_font(
            font, _set_weight, SaveOptions(output_dir=tmp_path), task_options={"weight": 300}
        )
    assert result.out_file is not None
    with Font(result.out_file) as saved:
        assert saved.t_os_2.weight_class == 300


@pytest.mark.parametrize(
    ("policy", "task_result", "status"),
    [
        (SavePolicy.IF_CHANGED, False, FontStatus.UNCHANGED),
        (SavePolicy.IF_CHANGED, True, FontStatus.SAVED),
        (SavePolicy.ALWAYS, False, FontStatus.SAVED),
        (SavePolicy.NEVER, True, FontStatus.UNCHANGED),
    ],
)
def test_process_font_policy(
    ttf_path: Path, tmp_path: Path, policy: SavePolicy, task_result: bool, status: FontStatus
) -> None:
    out_dir = tmp_path / "out"
    out_dir.mkdir()
    with Font(ttf_path) as font:
        result = process_font(
            font, lambda _: task_result, SaveOptions(output_dir=out_dir), policy=policy
        )
    assert result.status is status
    assert list(out_dir.iterdir()) == ([result.out_file] if status is FontStatus.SAVED else [])


def test_process_font_dry_run(ttf_path: Path, tmp_path: Path) -> None:
    with Font(ttf_path) as font:
        result = process_font(font, _set_weight, SaveOptions(output_dir=tmp_path, dry_run=True))
    assert result.status is FontStatus.SAVED
    assert result.dry_run
    assert result.out_file is not None and not result.out_file.exists()


def test_process_font_task_error_is_stored(ttf_path: Path, tmp_path: Path) -> None:
    def boom(font: Font) -> bool:
        font.t_os_2.weight_class = 900
        raise ValueError("boom")

    out_dir = tmp_path / "out"
    out_dir.mkdir()
    with Font(ttf_path) as font:
        result = process_font(font, boom, SaveOptions(output_dir=out_dir), SavePolicy.ALWAYS)
    assert result.status is FontStatus.FAILED
    assert isinstance(result.error, ValueError)
    assert not list(out_dir.iterdir())  # a failed task is never saved


def test_process_font_save_error_is_stored(
    ttf_path: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken_save(*_args: object, **_kwargs: object) -> None:
        raise OSError("disk full")

    with Font(ttf_path) as font:
        monkeypatch.setattr(font, "save", broken_save)
        result = process_font(font, _set_weight, SaveOptions(output_dir=tmp_path))
    assert result.status is FontStatus.FAILED
    assert isinstance(result.error, OSError)
    assert result.out_file is None


def test_process_font_reraise(ttf_path: Path) -> None:
    class Stop(Exception):
        pass

    def stop(_font: Font) -> bool:
        raise Stop

    with Font(ttf_path) as font, pytest.raises(Stop):
        process_font(font, stop, reraise=(Stop,))


def test_run_batch_counts_and_callbacks(ttf_path: Path, otf_path: Path, tmp_path: Path) -> None:
    started: list[Path | None] = []
    finished: list[FontStatus] = []
    fonts = _fonts(ttf_path, otf_path)

    def task(font: Font) -> bool:
        if font.is_ps:
            raise ValueError("no CFF here")
        return _set_weight(font)

    batch = run_batch(
        fonts,
        task,
        SaveOptions(output_dir=tmp_path),
        on_start=lambda font: started.append(font.file),
        on_result=lambda _font, result: finished.append(result.status),
    )
    assert started == [ttf_path, otf_path]
    assert finished == [FontStatus.SAVED, FontStatus.FAILED]
    assert (batch.saved, batch.unchanged, batch.failed) == (1, 0, 1)
    assert not batch.cancelled


def test_run_batch_closes_fonts(ttf_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    font = Font(ttf_path)
    closed: list[bool] = []
    monkeypatch.setattr(font, "close", lambda: closed.append(True))
    run_batch([font], lambda _: False)
    assert closed == [True]


def test_run_batch_should_stop(ttf_path: Path, otf_path: Path) -> None:
    done: list[Path | None] = []
    batch = run_batch(
        _fonts(ttf_path, otf_path),
        lambda _: False,
        on_result=lambda font, _result: done.append(font.file),
        should_stop=lambda: len(done) == 1,
    )
    assert done == [ttf_path]
    assert batch.cancelled
    assert len(batch.results) == 1
