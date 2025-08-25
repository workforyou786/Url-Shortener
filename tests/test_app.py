from fastapi.testclient import TestClient
from app.main import app

client = TestClient(app)

def test_shorten_and_resolve():
    # Create a short URL
    r = client.post("/api/v1/shorten", json={"long_url":"https://example.com"})
    assert r.status_code == 201
    data = r.json()
    code = data["code"]

    # Resolve (should redirect)
    r2 = client.get(f"/{code}", allow_redirects=False)
    assert r2.status_code in (307, 308)
    assert r2.headers["location"] == "https://example.com"

    # Info endpoint
    r3 = client.get(f"/api/v1/info/{code}")
    assert r3.status_code == 200
    assert r3.json()["code"] == code
