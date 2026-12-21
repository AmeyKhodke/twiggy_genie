import sys
from pathlib import Path

from sqlalchemy import text


def test_database_connection():
    from app.database import engine

    with engine.connect() as connection:
        result = connection.execute(text("SELECT 1"))
        assert result.scalar_one() == 1
        print("Database connected successfully!")


if __name__ == "__main__":
    backend_dir = str(Path(__file__).resolve().parents[1])
    if backend_dir not in sys.path:
        sys.path.insert(0, backend_dir)
    test_database_connection()
