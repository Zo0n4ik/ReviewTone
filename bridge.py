import json
from pathlib import Path
from app import create_app
from app.db import get_db
from app.services.imports import upload, map_import, batch, FIELDS

app = create_app()
client = app.test_client()

def seed(demo):
    with app.app_context():
        if demo:
            data = Path("data/demo/reviews_agro.csv").read_bytes()
            iid = upload(data, "reviews_agro.csv")
            map_import(iid, {key:key for key in FIELDS})
            batch(iid)
        name = "Демо · 60 отзывов WB" if demo else "Мои отзывы"
        get_db().execute("UPDATE settings SET value=? WHERE key='name'", (json.dumps(name),))
        get_db().commit()

def dispatch(path,method,content_type,csrf,body):
    response = client.open(path,method=method,content_type=content_type or None,
                           headers={"X-CSRF-Token":csrf},data=bytes(body.to_py()))
    try:
        response.direct_passthrough=False
        return [response.status_code,response.content_type,
                response.headers.get("Content-Disposition",""),response.get_data()]
    finally:
        response.close()
