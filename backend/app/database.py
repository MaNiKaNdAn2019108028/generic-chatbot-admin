import sqlite3
from pathlib import Path


# Keep the database inside the Admin backend project.
BACKEND_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BACKEND_DIR / "data"
DATABASE_PATH = DATA_DIR / "orchestrate.db"


def get_connection():
    """Open a database connection with dictionary-like rows."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    connection = sqlite3.connect(
        DATABASE_PATH,
        timeout=10,
    )
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")

    return connection


def init_db():
    """Create the configuration tables if they do not exist."""
    connection = get_connection()

    try:
        with connection:
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS applications (
                    application_id TEXT PRIMARY KEY,
                    draft_config_json TEXT NOT NULL DEFAULT '{}',
                    active_config_json TEXT,
                    active_version INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                )
                """
            )

            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS configuration_versions (
                    application_id TEXT NOT NULL,
                    version INTEGER NOT NULL,
                    configuration_json TEXT NOT NULL,
                    published_at TEXT NOT NULL,
                    PRIMARY KEY (application_id, version),
                    FOREIGN KEY (application_id)
                        REFERENCES applications(application_id)
                )
                """
            )
            connection.execute(
                """
                CREATE TABLE IF NOT EXISTS frontend_settings (
                    application_id TEXT PRIMARY KEY,
                    draft_json TEXT NOT NULL,
                    active_json TEXT,
                    updated_at TEXT NOT NULL
                )
                """
            )
    finally:
        connection.close()
