from __future__ import annotations

import sys
from pathlib import Path

import pytest

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from fireline.data.pipeline import prepare_dataset  # noqa: E402


@pytest.fixture(scope="session")
def repo_root() -> Path:
    return PROJECT_ROOT


@pytest.fixture(scope="session")
def official_archive() -> Path:
    path = PROJECT_ROOT / "PS1_THE_BLACKOUT_Wind_Shift_Datasets.zip"
    if not path.exists():
        pytest.skip("official archive is not available")
    return path


@pytest.fixture(scope="session")
def prepared_root(tmp_path_factory: pytest.TempPathFactory, official_archive: Path) -> Path:
    root = tmp_path_factory.mktemp("prepared")
    prepare_dataset(official_archive, root)
    return root


@pytest.fixture(scope="session")
def trained_root(prepared_root: Path) -> Path:
    from fireline.intelligence.prediction import export_blind_predictions, train_models

    train_models(prepared_root)
    export_blind_predictions(prepared_root)
    return prepared_root
