"""Opens a connection to the SQLite database."""
import sqlite3
from pathlib import Path

from app.config import DB_PATH


def connect(db_path: Path = DB_PATH, any_thread: bool = False) -> sqlite3.Connection:
    """any_thread=True lets a web server use the connection from its worker threads
    (the caller must make sure only one thread uses it at a time)."""
    conn = sqlite3.connect(db_path, check_same_thread=not any_thread)
    conn.row_factory = sqlite3.Row  # rows behave like dicts: row["retailer_id"]
    return conn
