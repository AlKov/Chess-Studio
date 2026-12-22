from pathlib import Path
import pytest
from .test_reference import FIX, check_studio_exports as check_exports
from .test_catalog import client, upload


@pytest.mark.parametrize("source", ["multi", "second", "mixed", "demo"])
def test_live_exports(client, tmp_path, monkeypatch, source):
    path = (
        FIX.parent.parent / "demo.pgn" if source == "demo" else FIX / (source + ".pgn")
    )
    if not path.exists():
        pytest.skip("Optional demo.pgn missing")
    upload(client, path)
    for i, g in enumerate(client.get("/catalog").json["games"], 1):
        for fmt in ["json", "csv"]:
            response = client.get("/game/" + g["id"] + "." + fmt)
            assert response.status_code == 200
            (tmp_path / f"{source}-{i}.{fmt}").write_bytes(response.data)
    monkeypatch.setenv("EXPORTS", str(tmp_path))
    check_exports(source)
