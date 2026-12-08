import shutil
from pathlib import Path

import pytest

FONTS_DIR = Path(__file__).parent / "fixtures" / "fonts"


@pytest.fixture
def fonts_dir() -> Path:
    return FONTS_DIR


@pytest.fixture
def ttf_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.ttf"
    shutil.copy(FONTS_DIR / "IBMPlexSans-Regular.ttf", path)
    return path


@pytest.fixture
def otf_path(tmp_path: Path) -> Path:
    path = tmp_path / "test.otf"
    shutil.copy(FONTS_DIR / "IBMPlexSans-Regular.otf", path)
    return path


@pytest.fixture
def vf_path(tmp_path: Path) -> Path:
    path = tmp_path / "TestVF.ttf"
    shutil.copy(FONTS_DIR / "TestVF.ttf", path)
    return path
