from app.models.adventure import AdventureStatus
from app.services.adventure_service import AdventureService


def test_health(client):
    assert client.get("/health").get_json() == {"status": "ok"}


def test_start_and_get_adventure(client):
    response = client.post("/api/adventures/start", json={"phone_number": "+15550000010"})
    assert response.status_code == 201
    adventure_id = response.get_json()["id"]
    get_response = client.get(f"/api/adventures/{adventure_id}")
    assert get_response.status_code == 200
    assert get_response.get_json()["episode_id"] == "platform13_ep1"


def test_start_requires_phone(client):
    response = client.post("/api/adventures/start", json={})
    assert response.status_code == 400


def test_twilio_valid_reply(client, app):
    client.post("/api/adventures/start", json={"phone_number": "+15550000011"})
    response = client.post("/twilio/reply", data={"From": "+15550000011", "Body": "A"})
    assert response.status_code == 200
    assert response.get_json()["current_scene_id"] == "P13-E1-S2"


def test_twilio_unknown_phone(client):
    response = client.post("/twilio/reply", data={"From": "+15550009999", "Body": "A"})
    assert response.status_code == 404


def test_twilio_wrong_answer(client):
    client.post("/api/adventures/start", json={"phone_number": "+15550000012"})
    response = client.post("/twilio/reply", data={"From": "+15550000012", "Body": "C"})
    assert response.status_code == 200
    assert response.get_json()["status"] == AdventureStatus.PENALTY
