from fastapi.testclient import TestClient
from hardware_assistant.cli import Assistant
from hardware_assistant.web import create_app

def fake_inspect(name, args):
    assert args == {}
    return {"source": name, "data": None, "error": "Unavailable in test"}

def test_local_web_chat():
    app = create_app(assistant_factory=lambda model=None: Assistant(model=model, inspect=fake_inspect))
    with TestClient(app, base_url="http://127.0.0.1:8080", client=("127.0.0.1", 12345)) as c:
        assert c.get("/").status_code == 200
        assert "Device studio" in c.get("/").text
        token = c.get("/api/config").json()["token"]
        headers = {"X-Local-Token": token}
        assert c.post("/api/session", json={}).status_code == 403
        assert c.get("/api/config", headers={"host": "evil.example"}).status_code == 403
        assert c.post("/api/session", json={}, headers={**headers, "Origin": "https://evil.example"}).status_code == 403
        sid = c.post("/api/session", json={}, headers=headers).json()["session"]
        def ask(question, session=sid):
            return c.post("/api/chat", json={"session":session,"question":question}, headers=headers)
        response = ask("How much RAM do I have?")
        assert response.status_code == 200
        assert "memory" in response.json()["evidence"]
        assert "memory_slots" in ask("Can I add more?").json()["evidence"]
        assert "gpu" in ask("And what about the GPU?").json()["evidence"]
        assert ask("Tell me a joke").json()["evidence"] == {}
        new_sid = c.post("/api/session", json={"previous":sid}, headers=headers).json()["session"]
        assert ask("How much RAM?").status_code == 404
        assert ask("Can I add more?", new_sid).json()["evidence"] == {}
