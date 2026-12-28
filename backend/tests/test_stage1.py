from app.engine import Engine, risk, level, route, valid
from app.prediction_engine import forecast
from app.risk_engine import factors
from fastapi.testclient import TestClient
from app.main import app

def test_forecast_and_factors():
    assert forecast(1, 0, 0, 0, 0) == risk(1, 0, 0, 0, 0)
    assert forecast(1, .1, 0, 0, 0) > risk(1, 0, 0, .1, 0)
    assert sum(factors(1, 0, 0, 0, 0).values()) == 15

def test_blocked_and_validation():
    with TestClient(app) as client:
        client.post("/control", json={"action":"reset"})
        for i in range(3):
            assert client.post("/control", json={"action":"block","value":i}).status_code == 200
        assert client.post("/control", json={"action":"evacuate"}).status_code == 409
        assert client.get("/state").json()["routes"] == []
        assert client.post("/control", json={"action":"population","value":"bad"}).status_code == 400
        assert client.post("/control", json={"action":"block","value":9}).status_code == 400
        client.post("/control", json={"action":"reset"})

def test_exports():
    with TestClient(app) as client:
        assert client.get("/report?format=csv").status_code == 200
        pdf = client.get("/report?format=pdf")
        assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

def test_density_and_zone_bounds():
    e = Engine()
    try:
        assert sum(z["count"] for z in e.zones) == 100
        for z in e.zones:
            assert z["density"] == round(z["count"] / z["area"], 2)
            assert 0 <= z["risk"] <= 100
            assert 0 <= z["predicted"] <= 100
    finally:
        e.db.close()

def test_thresholds():
    from app.risk_engine import level
    assert [level(x) for x in (0,24,25,49,50,74,75,100)] == [
        "Low","Low","Moderate","Moderate","High","High","Critical","Critical"]
