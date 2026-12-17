"""Phase 4.5 API authentication and authorization tests."""

from __future__ import annotations

from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.core.config import get_settings
from app.core.security import generate_api_token, hash_api_token
from app.db.session import get_db
from app.main import app
from app.models.execution import ExecutionSession
from app.models.project import Project
from app.models.user import ApiToken, User


OPERATOR_TOKEN = "devos_test_operator_token_phase45"
VIEWER_TOKEN = "devos_test_viewer_token_phase45"


@pytest.fixture
def auth_settings(monkeypatch: pytest.MonkeyPatch):
    monkeypatch.setenv("DEVOS_AUTH_REQUIRED", "true")
    monkeypatch.setenv(
        "DEVOS_API_TOKENS",
        f"{OPERATOR_TOKEN}:operator,{VIEWER_TOKEN}:viewer",
    )
    monkeypatch.setenv("DEVOS_SECRET_KEY", "phase45-test-secret")
    get_settings.cache_clear()
    yield get_settings()
    get_settings.cache_clear()


@pytest.fixture
async def auth_client(db_engine, auth_settings):
    session_factory = async_sessionmaker(db_engine, class_=AsyncSession, expire_on_commit=False)

    async def override_get_db():
        async with session_factory() as session:
            try:
                yield session
                await session.commit()
            except Exception:
                await session.rollback()
                raise

    app.dependency_overrides[get_db] = override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest.mark.asyncio
async def test_missing_auth_returns_401(auth_client: AsyncClient):
    response = await auth_client.post(
        "/api/v1/executions",
        json={"project_id": str(uuid4()), "request_text": "x", "mode": "analyze"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_invalid_token_returns_401(auth_client: AsyncClient):
    response = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": "Bearer totally-invalid"},
    )
    assert response.status_code == 401


@pytest.mark.asyncio
async def test_valid_operator_token(auth_client: AsyncClient):
    response = await auth_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {OPERATOR_TOKEN}"},
    )
    assert response.status_code == 200
    body = response.json()
    assert body["role"] == "operator"
    assert body["auth_required"] is True
    assert "token" not in body


@pytest.mark.asyncio
async def test_viewer_cannot_invoke_tools(auth_client: AsyncClient):
    response = await auth_client.post(
        "/api/v1/tools/invoke",
        headers={"Authorization": f"Bearer {VIEWER_TOKEN}"},
        json={"tool_id": "fs.read_file", "arguments": {}, "dry_run": True},
    )
    assert response.status_code == 403


@pytest.mark.asyncio
async def test_unauthorized_project_access(
    auth_client: AsyncClient, db_session: AsyncSession, auth_settings
):
    owner = User(username="owner1", role="operator")
    stranger = User(username="stranger1", role="viewer")
    db_session.add_all([owner, stranger])
    await db_session.flush()

    raw = generate_api_token()
    db_session.add(
        ApiToken(
            user_id=stranger.id,
            name="stranger",
            token_hash=hash_api_token(raw, secret_key=auth_settings.secret_key),
            token_prefix=raw[:10],
        )
    )
    project = Project(name="Secret", owner_id=owner.id)
    db_session.add(project)
    await db_session.flush()
    await db_session.commit()

    denied = await auth_client.get(
        f"/api/v1/projects/{project.id}",
        headers={"Authorization": f"Bearer {raw}"},
    )
    assert denied.status_code == 403

    allowed = await auth_client.get(
        f"/api/v1/projects/{project.id}",
        headers={"Authorization": f"Bearer {OPERATOR_TOKEN}"},
    )
    assert allowed.status_code == 200


@pytest.mark.asyncio
async def test_unauthorized_rollback_and_approval(
    auth_client: AsyncClient, db_session: AsyncSession, auth_settings
):
    owner = User(username="owner2", role="operator")
    viewer = User(username="viewer2", role="viewer")
    db_session.add_all([owner, viewer])
    await db_session.flush()
    raw = generate_api_token()
    db_session.add(
        ApiToken(
            user_id=viewer.id,
            name="v",
            token_hash=hash_api_token(raw, secret_key=auth_settings.secret_key),
            token_prefix=raw[:10],
        )
    )
    project = Project(name="Owned", owner_id=owner.id)
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        project_id=project.id,
        request_text="do stuff",
        mode="full",
        status="awaiting_change_review",
        plan_json={"summary": "x", "tasks": []},
    )
    db_session.add(session)
    await db_session.flush()
    await db_session.commit()

    for path in (
        f"/api/v1/executions/{session.id}/approve",
        f"/api/v1/executions/{session.id}/rollback",
        f"/api/v1/executions/{session.id}/approve-changes",
    ):
        resp = await auth_client.post(path, headers={"Authorization": f"Bearer {raw}"})
        assert resp.status_code == 403, path


@pytest.mark.asyncio
async def test_sse_requires_auth(auth_client: AsyncClient, db_session: AsyncSession):
    project = Project(name="SSE")
    db_session.add(project)
    await db_session.flush()
    session = ExecutionSession(
        project_id=project.id,
        request_text="stream",
        mode="analyze",
        status="completed",
        plan_json={"summary": "x", "tasks": []},
    )
    db_session.add(session)
    await db_session.flush()
    await db_session.commit()

    missing = await auth_client.get(f"/api/v1/executions/{session.id}/stream")
    assert missing.status_code == 401

    # EventSource-compatible query token
    ok = await auth_client.get(
        f"/api/v1/executions/{session.id}/stream",
        params={"access_token": OPERATOR_TOKEN},
    )
    assert ok.status_code == 200
    assert "text/event-stream" in ok.headers.get("content-type", "")
