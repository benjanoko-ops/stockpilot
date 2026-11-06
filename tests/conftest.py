import pytest
from jarvis.config import Settings


@pytest.fixture
def settings(tmp_path):
    ws = tmp_path / "ws"
    s = Settings(data_dir=tmp_path / "data", allowed_roots=[ws])
    s.ensure_dirs()
    return s
