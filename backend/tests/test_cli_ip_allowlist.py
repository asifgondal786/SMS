import json
import os
from datetime import datetime, timezone

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

os.environ.setdefault("DATABASE_URL", "sqlite:///:memory:")

from app.cli import selfhost as cli
from app.database import Base
from app.models.models import Tenant, TenantSettings
from app.modules.upgrade_models import AuditLog

engine = create_engine(
    "sqlite:///:memory:",
    connect_args={"check_same_thread": False},
    poolclass=StaticPool,
)
TestingSession = sessionmaker(bind=engine, autoflush=False, autocommit=False)


@pytest.fixture(autouse=True)
def db(monkeypatch):
    Base.metadata.drop_all(bind=engine)
    Base.metadata.create_all(bind=engine)
    monkeypatch.setattr(cli, "SessionLocal", TestingSession)
    with TestingSession() as session:
        yield session


def add_school(db, name, slug, enabled=True, entries=None):
    tenant = Tenant(name=name, slug=slug)
    db.add(tenant)
    db.flush()
    settings = TenantSettings(
        tenant_id=tenant.id,
        ip_allowlist_enabled=enabled,
        ip_allowlist_json=json.dumps(entries or ["203.0.113.10"]),
    )
    db.add(settings)
    db.commit()
    return tenant, settings


def run_cli(capsys, *args):
    code = cli.main(["disable-ip-allowlist", *args])
    output = json.loads(capsys.readouterr().out)
    return code, output


def test_disable_by_name_only_affects_target_and_audits(db, capsys):
    alpha, alpha_settings = add_school(
        db, "Alpha School", "alpha", entries=["203.0.113.10", "2001:db8::/32"]
    )
    beta, beta_settings = add_school(db, "Beta School", "beta")
    alpha_settings_id = alpha_settings.id

    code, output = run_cli(
        capsys, "--tenant-name", "  alpha school  "
    )
    assert code == 0
    assert output["disabled"] is True
    assert output["changed"] is True
    assert output["tenant_id"] == alpha.id
    assert output["entries_preserved"] == 2
    assert output["audited"] is True

    db.expire_all()
    assert db.get(TenantSettings, alpha_settings_id).ip_allowlist_enabled is False
    assert json.loads(
        db.get(TenantSettings, alpha_settings_id).ip_allowlist_json
    ) == ["203.0.113.10", "2001:db8::/32"]
    assert db.get(TenantSettings, beta_settings.id).ip_allowlist_enabled is True
    audit = db.query(AuditLog).filter(
        AuditLog.action == "security.ip_allowlist_disabled_by_operator"
    ).one()
    assert audit.tenant_id == alpha.id
    assert audit.actor_id is None
    assert audit.resource_id == alpha_settings_id
    assert audit.metadata_json["source"] == "operator_cli"
    assert audit.metadata_json["was_enabled"] is True

    # Re-running is idempotent and still audited.
    code, output = run_cli(capsys, "--tenant-id", alpha.id)
    assert code == 0
    assert output["changed"] is False
    assert db.query(AuditLog).filter(
        AuditLog.action == "security.ip_allowlist_disabled_by_operator"
    ).count() == 2


def test_disable_lookup_errors_and_ambiguous_name(db, capsys):
    add_school(db, "Same Name", "same-one")
    add_school(db, "Same Name", "same-two")

    code, output = run_cli(capsys, "--tenant-name", "Missing School")
    assert code == 2
    assert output["disabled"] is False
    assert "not found" in output["error"].lower()

    code, output = run_cli(capsys, "--tenant-name", "Same Name")
    assert code == 2
    assert output["disabled"] is False
    assert "tenant-id" in output["error"]
    assert len(output["matches"]) == 2

    with pytest.raises(SystemExit):
        cli.main(
            [
                "disable-ip-allowlist",
                "--tenant-id",
                "x",
                "--tenant-name",
                "y",
            ]
        )


def test_disable_reports_missing_migration(db, capsys):
    tenant, _ = add_school(db, "Legacy School", "legacy")
    db.execute(text("DROP TABLE tenant_settings"))
    db.commit()
    code, output = run_cli(capsys, "--tenant-id", tenant.id)
    assert code == 2
    assert output["disabled"] is False
    assert "migration 023" in output["error"]
    assert db.query(AuditLog).count() == 0
