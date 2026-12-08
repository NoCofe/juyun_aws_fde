"""Check public sources on the user's actual Web chat entry point."""

import json
from pathlib import Path
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

FIXTURE = Path(__file__).resolve().parents[3] / "knowledge" / "quality-checks.json"
CASES = json.loads(FIXTURE.read_text(encoding="utf-8"))
CHAT = "/api/v1/assistant/chat"


@pytest.mark.parametrize("case", CASES, ids=[str(i + 1) for i in range(len(CASES))])
def test_industry_answer_has_verified_provenance(client: TestClient, login, case) -> None:
    login("B01")
    response = client.post(CHAT, json={"message": case["question"]})
    assert response.status_code == 200, response.text
    result = response.json()
    assert all(word in result["reply"] for word in case["answer_terms"]), result
    assert any(
        urlsplit(source.get("url") or "").hostname == case["source_host"]
        for source in result["sources"]
    ), result
    assert not any(link["href"].startswith("/orders/") for link in result["links"])
    assert client.get("/api/v1/purchase-orders").json()["items"] == []


def test_public_knowledge_does_not_speak_as_company_or_replace_current_data(
    client: TestClient, login
) -> None:
    login("B01")
    rule = client.post(CHAT, json={"message": "多少钱的采购单要经理批？"}).json()
    assert "50,000" in rule["reply"]
    assert all(not source.get("url") for source in rule["sources"])
    plan = client.post(CHAT, json={"message": "北岸布艺现在的起订额是多少？"}).json()
    assert "8,000" in plan["reply"] and not any(source.get("url") for source in plan["sources"])
    assert client.get("/api/v1/purchase-orders").json()["items"] == []


def test_buyer_can_open_every_named_simulation_without_creating_purchases(
    client: TestClient, login
) -> None:
    login("B01")
    for index in range(1, 13):
        reference = f"SIM-{index:02}"
        response = client.post(CHAT, json={"message": f"查看模拟案例 {reference}"})
        assert response.status_code == 200
        result = response.json()
        assert "虚构" in result["reply"], (reference, result)
        assert any(
            source["reference"] == reference and not source.get("url")
            for source in result["sources"]
        ), (reference, result)
        assert result["links"] == []
    assert client.get("/api/v1/purchase-orders").json()["items"] == []
