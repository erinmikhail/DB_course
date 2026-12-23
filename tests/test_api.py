from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def test_catalog_validation_and_crud():
    unique = uuid4().hex[:10] + "@test.example"
    data = {"full_name": "Тестовый клиент", "passport": "P" + unique[:10],
            "driver_license": "D" + unique[:10], "email": unique,
            "phone": "+7 (900) 000-14-12", "birth_date": "1991-04-04"}
    with TestClient(app) as client:
        assert client.get("/openapi.json").status_code == 200
        assert client.post("/api/clients", json={**data, "email": "invalid"}).status_code == 422
        created = client.post("/api/clients", json=data)
        assert created.status_code == 201, created.text
        path = "/api/clients/" + str(created.json()["client_id"])
        try:
            assert client.post("/api/clients", json=data).status_code == 409
            data["full_name"] = "Обновлённый клиент"
            assert client.put(path, json=data).json()["full_name"] == data["full_name"]
            assert client.get(path).json()["email"] == unique
            assert client.get("/api/fleet?limit=2").json()["total"] > 2
        finally:
            assert client.delete(path).status_code == 200
        assert client.get(path).status_code == 404


def test_application_rolls_back_new_client_and_serves_pdf():
    unique = uuid4().hex[:10] + "@test.example"
    with TestClient(app) as client:
        car = client.get("/api/fleet?status=available&limit=1").json()["items"][0]
        from datetime import date, timedelta
        end = date.fromisoformat(client.get("/api/today").json()["date"]) + timedelta(days=2)
        data = {"car_id": car["car_id"], "end_date": str(end), "options": {"2147483647": 1},
                "client": {"full_name": unique, "passport": "P" + unique[:10],
                           "driver_license": "D" + unique[:10], "email": unique,
                           "phone": "+79000000123", "birth_date": "1991-04-04"}}
        assert client.post("/api/rentals", json=data).status_code == 422
        assert client.get("/api/clients", params={"q": unique}).json()["total"] == 0
        active = client.get("/api/rentals/active").json()["items"][0]
        pdf = client.get(f"/api/rentals/{active['rental_id']}/contract.pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF-")
        assert pdf.headers["content-type"] == "application/pdf"
        assert client.get("/api/reports/utilization").status_code == 200
