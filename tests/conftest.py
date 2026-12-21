from __future__ import annotations

from pathlib import Path

import pytest

from fireline.data.pipeline import prepare_dataset


@pytest.fixture(scope="session")
def official_archive() -> Path:
    path = Path(__file__).parents[1] / "PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip"
    if not path.exists():
        pytest.skip("official archive is not available")
    return path


@pytest.fixture(scope="session")
def prepared_root(tmp_path_factory: pytest.TempPathFactory, official_archive: Path) -> Path:
    root = tmp_path_factory.mktemp("prepared")
    prepare_dataset(official_archive, root)
    return root
