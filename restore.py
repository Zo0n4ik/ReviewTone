"""Restore a ReviewTone 2 schema backup. Stop the server first."""

import argparse, sqlite3, shutil, time
from pathlib import Path


def restore(source, target):
    source = Path(source).resolve()
    target = Path(target).resolve()
    if source == target:
        raise ValueError("Источник совпадает с назначением.")
    db = sqlite3.connect(source.as_uri() + "?mode=ro", uri=True)
    try:
        if db.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Повреждённая SQLite.")
        if db.execute("SELECT MAX(version) FROM schema_versions").fetchone()[0] != 1:
            raise ValueError("Неподдерживаемая версия схемы.")
        for table in [
            "reviews",
            "predictions",
            "corrections",
            "products",
            "settings",
            "imports",
        ]:
            if not db.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
            ).fetchone():
                raise ValueError("Неполная резервная копия.")
        target.parent.mkdir(parents=True, exist_ok=True)
        if target.exists():
            shutil.copy2(
                target,
                target.with_name(
                    target.name + ".before-restore-" + str(time.time_ns())
                ),
            )
        temp = target.with_name(target.name + ".restore.tmp")
        dest = sqlite3.connect(temp)
        try:
            db.backup(dest)
        finally:
            dest.close()
        temp.replace(target)
    finally:
        db.close()


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("backup")
    p.add_argument("--database", default="instance/reviewtone.db")
    p.add_argument("--confirm", action="store_true")
    a = p.parse_args()
    if not a.confirm:
        p.error(
            "Остановите сервер и добавьте --confirm. Текущая БД будет сохранена перед восстановлением."
        )
    restore(a.backup, a.database)
    print("База восстановлена.")
