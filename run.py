import argparse
from pathlib import Path
from waitress import serve
from app import create_app


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--database")
    parser.add_argument("--port", type=int, default=5050)
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Use a separate database of published food reviews for an educational demo",
    )
    args = parser.parse_args()
    root = Path(__file__).resolve().parent
    db = args.database or str(
        root / "instance" / ("agro-demo.db" if args.demo else "reviewtone.db")
    )
    app = create_app({"DATABASE": db})
    if args.demo:
        from app.db import get_db
        from app.services.imports import upload, map_import, batch, FIELDS

        with app.app_context():
            if not get_db().execute("SELECT 1 FROM reviews LIMIT 1").fetchone():
                iid = upload(
                    (root / "data/demo/reviews_agro.csv").read_bytes(),
                    "reviews_agro.csv",
                )
                map_import(iid, {k: k for k in FIELDS})
                batch(iid)
                get_db().execute(
                    "UPDATE settings SET value=? WHERE key=?",
                    ('"Agro · реальные отзывы WB"', "name"),
                )
                get_db().commit()
    print(f"ReviewTone: http://127.0.0.1:{args.port}", flush=True)
    serve(app, host="127.0.0.1", port=args.port, threads=4)


if __name__ == "__main__":
    main()
