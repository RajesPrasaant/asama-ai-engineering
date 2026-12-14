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


def test_public_hardware_preview(monkeypatch):
    from hardware_assistant import tools
    def forbidden(*args, **kwargs):
        raise AssertionError("Hosted demo must never run hardware commands")
    monkeypatch.setattr(tools, "run", forbidden)
    client = TestClient(app)
    assert "Demo mode · sample hardware" in client.get("/hardware").text
    assert "/hardware" in client.get("/").text
    result = client.post("/hardware/preview", json={"question":"How much RAM do I have?"})
    assert result.status_code == 200
    data = result.json()
    assert data["demo"] is True
    assert data["evidence"]["memory"]["source"].startswith("sample:")
    assert "15.50 GiB" in data["answer"]
    follow = client.post("/hardware/preview", json={"question":"Can I add more?", "previous":data["previous"]}).json()
    assert follow["evidence"]["memory_slots"]["data"]["empty_slots"] == 1
    assert client.post("/hardware/preview", json={"question":"hello", "previous":["shell"]}).status_code == 422
    assert client.post("/hardware/preview", json={"question":" "}).status_code == 422
    assert client.post("/hardware/preview", json={"question":"Tell me a joke"}).json()["evidence"] == {}
