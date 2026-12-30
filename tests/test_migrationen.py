"""Die Migrationen bauen eine leere Datenbank vollständig auf."""
import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from flask_migrate import downgrade, upgrade

from tennis import create_app
from tennis.extensions import db
from tennis.models import Turnier
from tests.conftest import TEST_CONFIG


@pytest.fixture()
def leere_app(tmp_path):
    app = create_app({**TEST_CONFIG, "SQLALCHEMY_DATABASE_URI": f"sqlite:///{tmp_path}/leer.db"})
    with app.app_context():
        yield app
        db.session.remove()
        db.engine.dispose()


def _abweichungen():
    with db.engine.connect() as verbindung:
        return compare_metadata(MigrationContext.configure(verbindung), db.metadata)


def test_leere_datenbank_entspricht_den_modellen_und_hat_ein_turnier(leere_app):
    upgrade()
    assert _abweichungen() == []
    erstellt = Turnier.query.one().erstellt_am
    db.session.remove()
    upgrade()
    assert Turnier.query.one().erstellt_am == erstellt


def test_startseite_laeuft_nach_der_migration(leere_app):
    upgrade()
    assert leere_app.test_client().get("/").status_code == 200


def test_downgrade_entfernt_alle_tabellen(leere_app):
    upgrade()
    downgrade(revision="base")
    assert db.inspect(db.engine).get_table_names() == ["alembic_version"]
