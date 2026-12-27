from pathlib import Path

from src import importers
from src.database import get_database_stats, init_db
from src.importers import run_all_open_imports


def test_open_import_bootstraps_licensed_zenodo_and_reports_missing_smta(
    tmp_path: Path,
    monkeypatch,
) -> None:
    db_file = tmp_path / "imports.db"
    init_db(db_path=db_file, seed_demo=False)
    monkeypatch.setattr(importers, "SMTA_DIR", tmp_path / "smta-not-bundled")

    first = run_all_open_imports(db_path=db_file)
    second = run_all_open_imports(db_path=db_file)
    stats = get_database_stats(db_path=db_file)

    assert first["zenodo"]["routes_imported"] == 81
    assert second["zenodo"]["routes_imported"] == 81
    assert first["smta"]["status"] == "not imported"
    assert "license" in first["smta"]["warning"]
    assert stats["real_routes"] == 81
