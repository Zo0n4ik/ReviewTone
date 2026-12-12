"""Изолированная демонстрация без доступа к основной истории."""
from pathlib import Path
from tempfile import TemporaryDirectory
from app import create_app

if __name__ == "__main__":
    with TemporaryDirectory() as folder:
        create_app(Path(folder) / "demo.sqlite3").run(host="127.0.0.1", port=5050, debug=False)
