from pathlib import Path


def test_tenant_tables_force_row_level_security() -> None:
    migration = Path("migrations/versions/0002_identity_multitenancy.py").read_text()

    for table in ("organizations", "memberships", "refresh_sessions", "audit_logs"):
        assert table in migration
    assert "ALTER TABLE {table} ENABLE ROW LEVEL SECURITY" in migration
    assert "ALTER TABLE {table} FORCE ROW LEVEL SECURITY" in migration
    assert "tenant_id = app.current_tenant_id()" in migration
    assert "audit_logs_append_only" in migration
