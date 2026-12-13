from fastapi.testclient import TestClient
from agent_network.hosted_demo import app

def test_public_preview():
    client = TestClient(app)
    assert client.get("/").status_code == 200
    assert client.get("/health").json() == {"status": "ok"}
    result = client.post("/preview", json={"company":"Swiggy","body":"5% off all deliveries on Diwali."})
    assert result.status_code == 200
    assert {r["company"] for r in result.json()["routed"]} == {"PhonePe", "HDFC Bank"}
    assert client.post("/preview", json={"company":"unknown","body":"offer"}).status_code == 422
    assert client.post("/posts",json={}).status_code == 404
