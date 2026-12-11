from sqlalchemy import func, select

from app.db.models import Content, ContentIdea, OutboxEvent, WorkflowRun


def valid_payload():
    return {
        "spreadsheet_id": "sheet-for-tests",
        "sheet_id": 12,
        "row_id": 4,
        "idea_id": "IDEA-004",
        "idea": "A useful educational content idea",
        "category": "Education",
        "target_audience": "General audience",
        "domain_knowledge": "Reviewed by a subject expert",
    }


def post_idea(client, payload, secret="test-webhook-secret"):
    return client.post(
        "/webhooks/ideas",
        json=payload,
        headers={"X-Webhook-Secret": secret},
    )


def test_accepts_idea_and_writes_outbox_atomically(client, db_session_factory):
    response = post_idea(client, valid_payload())
    assert response.status_code == 202
    body = response.json()
    assert body["status"] == "IDEA_RECEIVED"
    assert body["idempotent"] is False

    with db_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ContentIdea)) == 1
        assert session.scalar(select(func.count()).select_from(Content)) == 1
        assert session.scalar(select(func.count()).select_from(WorkflowRun)) == 1
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 1


def test_identical_source_retry_returns_existing_ids(client, db_session_factory):
    first = post_idea(client, valid_payload())
    retry = post_idea(client, valid_payload())

    assert first.status_code == 202
    assert retry.status_code == 200
    assert retry.json()["idempotent"] is True
    assert retry.json()["content_id"] == first.json()["content_id"]
    assert retry.json()["workflow_id"] == first.json()["workflow_id"]
    with db_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ContentIdea)) == 1
        assert session.scalar(select(func.count()).select_from(OutboxEvent)) == 1


def test_changed_payload_for_same_source_returns_conflict(client, db_session_factory):
    post_idea(client, valid_payload())
    changed = valid_payload()
    changed["idea"] = "Different idea in the already accepted row"

    response = post_idea(client, changed)

    assert response.status_code == 409
    with db_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ContentIdea)) == 1


def test_invalid_secret_is_rejected_without_writes(client, db_session_factory):
    response = post_idea(client, valid_payload(), secret="wrong-secret")

    assert response.status_code == 401
    with db_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ContentIdea)) == 0


def test_missing_required_field_is_rejected(client, db_session_factory):
    payload = valid_payload()
    payload.pop("category")

    response = post_idea(client, payload)

    assert response.status_code == 422
    with db_session_factory() as session:
        assert session.scalar(select(func.count()).select_from(ContentIdea)) == 0


def test_missing_spreadsheet_identity_is_rejected(client):
    payload = valid_payload()
    payload.pop("spreadsheet_id")
    response = post_idea(client, payload)
    assert response.status_code == 422
