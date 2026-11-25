"""Project and task persistence tests."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_project_and_task_lifecycle(client: AsyncClient) -> None:
    create_project = await client.post(
        "/api/v1/projects",
        json={
            "name": "Demo App",
            "description": "Phase 1 registration test",
            "git_url": "https://github.com/example/demo",
            "local_path": "/tmp/demo",
            "autonomy_level": "1",
        },
    )
    assert create_project.status_code == 201
    project = create_project.json()
    assert project["name"] == "Demo App"
    project_id = project["id"]

    listed = await client.get("/api/v1/projects")
    assert listed.status_code == 200
    assert any(item["id"] == project_id for item in listed.json())

    create_task = await client.post(
        "/api/v1/tasks",
        json={
            "project_id": project_id,
            "title": "Add authentication",
            "description": "Implement Google auth",
            "priority": "high",
            "assigned_agent": "planning",
        },
    )
    assert create_task.status_code == 201
    task = create_task.json()
    assert task["status"] == "pending"
    assert task["assigned_agent"] == "planning"
    task_id = task["id"]

    patched = await client.patch(
        f"/api/v1/tasks/{task_id}",
        json={"status": "running"},
    )
    assert patched.status_code == 200
    assert patched.json()["status"] == "running"
    assert patched.json()["started_at"] is not None

    tasks = await client.get("/api/v1/tasks", params={"project_id": project_id})
    assert tasks.status_code == 200
    assert len(tasks.json()) == 1

    overview = await client.get("/api/v1/overview")
    assert overview.status_code == 200
    data = overview.json()
    assert data["projects_total"] >= 1
    assert data["tasks_total"] >= 1
    assert data["agents_defined"] == 13
    assert data["database_ok"] is True


@pytest.mark.asyncio
async def test_ai_status_without_keys(client: AsyncClient) -> None:
    response = await client.get("/api/v1/ai/status")
    assert response.status_code == 200
    data = response.json()
    assert data["any_configured"] is False
    assert "OPENAI_API_KEY" in data["providers"][0]["message"]


@pytest.mark.asyncio
async def test_agents_catalog(client: AsyncClient) -> None:
    response = await client.get("/api/v1/agents")
    assert response.status_code == 200
    agents = response.json()
    assert len(agents) == 13
    assert any(a["id"] == "software_developer" for a in agents)
    ids = {a["id"] for a in agents}
    assert "backend_developer" in ids
    assert "code_reviewer" in ids


@pytest.mark.asyncio
async def test_memory_create(client: AsyncClient) -> None:
    project = (
        await client.post(
            "/api/v1/projects",
            json={"name": "Memory Project"},
        )
    ).json()

    response = await client.post(
        "/api/v1/memory",
        json={
            "project_id": project["id"],
            "category": "architecture",
            "title": "Use FastAPI",
            "content": "API layer is FastAPI with async SQLAlchemy.",
        },
    )
    assert response.status_code == 201
    listed = await client.get("/api/v1/memory", params={"project_id": project["id"]})
    assert listed.status_code == 200
    assert len(listed.json()) == 1
