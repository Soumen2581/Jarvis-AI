"""GitHub integration adapter — read by default; writes require approval."""

from __future__ import annotations

from typing import Any
from uuid import UUID

import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import Settings, get_settings
from app.interfaces.integrations import (
    CapabilityRisk,
    IntegrationAdapter,
    IntegrationCapability,
    IntegrationInvokeRequest,
    IntegrationInvokeResult,
    IntegrationKind,
    IntegrationStatus,
)
from app.services.credentials import EnvCredentialStore, get_integration_credential_store

READ_CAPS = [
    IntegrationCapability(
        id="list_repos",
        name="List repositories",
        description="List repositories accessible to the authenticated user",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="get_repo",
        name="Get repository",
        description="Inspect repository metadata",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="list_branches",
        name="List branches",
        description="List branches for a repository",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="list_commits",
        name="List commits",
        description="List recent commits",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="get_contents",
        name="Read contents",
        description="Read file or directory contents (untrusted data)",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="list_issues",
        name="List issues",
        description="List repository issues",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="list_pulls",
        name="List pull requests",
        description="List pull requests",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
    IntegrationCapability(
        id="list_workflows",
        name="List workflow runs",
        description="Inspect GitHub Actions workflow runs",
        read_only=True,
        permission_scopes=["github_read"],
        risk=CapabilityRisk.LOW,
    ),
]

WRITE_CAPS = [
    IntegrationCapability(
        id="create_issue",
        name="Create issue",
        description="Create a GitHub issue",
        read_only=False,
        permission_scopes=["github_write"],
        risk=CapabilityRisk.HIGH,
        requires_approval=True,
        idempotent=False,
    ),
    IntegrationCapability(
        id="add_comment",
        name="Add comment",
        description="Comment on an issue or pull request",
        read_only=False,
        permission_scopes=["github_write"],
        risk=CapabilityRisk.HIGH,
        requires_approval=True,
        idempotent=False,
    ),
    IntegrationCapability(
        id="create_branch",
        name="Create branch",
        description="Create a branch from a SHA",
        read_only=False,
        permission_scopes=["github_write"],
        risk=CapabilityRisk.HIGH,
        requires_approval=True,
        idempotent=False,
    ),
    IntegrationCapability(
        id="create_pull_request",
        name="Open pull request",
        description="Open a pull request (never merge/push)",
        read_only=False,
        permission_scopes=["github_write"],
        risk=CapabilityRisk.HIGH,
        requires_approval=True,
        idempotent=False,
    ),
]


class GitHubAdapter(IntegrationAdapter):
    id = "github"
    kind = IntegrationKind.GITHUB
    display_name = "GitHub"

    def __init__(
        self,
        db: AsyncSession | None = None,
        settings: Settings | None = None,
        *,
        http_client: httpx.AsyncClient | None = None,
    ) -> None:
        self.db = db
        self.settings = settings or get_settings()
        self._http = http_client

    def list_capabilities(self) -> list[IntegrationCapability]:
        return [*READ_CAPS, *WRITE_CAPS]

    async def _resolve_token(self, *, user_id: UUID | None = None) -> str | None:
        if self.db is not None:
            store = get_integration_credential_store(self.db)
            secret = await store.get_secret(integration_id=self.id, user_id=user_id)
            if secret:
                return secret
        if self.settings.integrations_allow_env_tokens:
            return await EnvCredentialStore().get("GITHUB_TOKEN")
        return None

    async def status(self, *, user_id: UUID | None = None) -> IntegrationStatus:
        token = await self._resolve_token(user_id=user_id)
        auth = bool(token)
        return IntegrationStatus(
            integration_id=self.id,
            kind=self.kind,
            display_name=self.display_name,
            enabled=True,
            connected=auth,
            auth_configured=auth,
            message=(
                "GitHub token configured (encrypted vault and/or env bootstrap)."
                if auth
                else "Not connected. Store an encrypted GitHub token or set GITHUB_TOKEN."
            ),
            capabilities=self.list_capabilities(),
            permission_scopes=["github_read", "github_write"],
        )

    async def invoke(self, request: IntegrationInvokeRequest) -> IntegrationInvokeResult:
        caps = {c.id: c for c in self.list_capabilities()}
        cap = caps.get(request.capability_id)
        if cap is None:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=request.capability_id,
                error="unknown_capability",
                message=f"Unknown GitHub capability '{request.capability_id}'",
            )

        if not cap.read_only and not request.approved and not request.dry_run:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=cap.id,
                error="approval_required",
                requires_approval=True,
                message=(
                    "Write capability requires explicit approval. "
                    "A model plan is not user authorization."
                ),
            )

        if request.dry_run:
            return IntegrationInvokeResult(
                ok=True,
                executed=False,
                integration_id=self.id,
                capability_id=cap.id,
                output={"dry_run": True, "arguments": _redact(request.arguments)},
                message=f"GitHub {cap.id} validated (dry_run). No API call made.",
                requires_approval=cap.requires_approval,
            )

        token = await self._resolve_token(user_id=request.user_id)
        if not token:
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=cap.id,
                error="not_authenticated",
                message="GitHub authentication missing. No request was sent.",
            )

        try:
            output = await self._dispatch(cap.id, request.arguments, token)
        except httpx.HTTPStatusError as exc:
            return IntegrationInvokeResult(
                ok=False,
                executed=True,
                integration_id=self.id,
                capability_id=cap.id,
                error=f"http_{exc.response.status_code}",
                message=f"GitHub API error: {exc.response.status_code}",
                output={"status_code": exc.response.status_code},
            )
        except Exception as exc:  # noqa: BLE001
            return IntegrationInvokeResult(
                ok=False,
                executed=False,
                integration_id=self.id,
                capability_id=cap.id,
                error=type(exc).__name__,
                message=f"GitHub call failed: {exc}",
            )

        return IntegrationInvokeResult(
            ok=True,
            executed=True,
            integration_id=self.id,
            capability_id=cap.id,
            output=output,
            message=f"GitHub {cap.id} completed",
            untrusted_content=cap.id in {"get_contents", "list_issues", "list_pulls"},
        )

    async def _client(self) -> httpx.AsyncClient:
        if self._http is not None:
            return self._http
        return httpx.AsyncClient(
            base_url=self.settings.github_api_base.rstrip("/"),
            timeout=30.0,
            headers={
                "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28",
            },
        )

    async def _dispatch(self, capability_id: str, args: dict[str, Any], token: str) -> dict:
        headers = {"Authorization": f"Bearer {token}"}
        owns_client = self._http is None
        client = await self._client()
        try:
            if capability_id == "list_repos":
                r = await client.get("/user/repos", headers=headers, params={"per_page": args.get("per_page", 30)})
                r.raise_for_status()
                repos = r.json()
                return {
                    "repos": [
                        {
                            "full_name": x.get("full_name"),
                            "private": x.get("private"),
                            "default_branch": x.get("default_branch"),
                            "html_url": x.get("html_url"),
                        }
                        for x in repos
                    ]
                }

            owner, repo = _owner_repo(args)
            if capability_id == "get_repo":
                r = await client.get(f"/repos/{owner}/{repo}", headers=headers)
                r.raise_for_status()
                x = r.json()
                return {
                    "full_name": x.get("full_name"),
                    "description": x.get("description"),
                    "default_branch": x.get("default_branch"),
                    "private": x.get("private"),
                    "html_url": x.get("html_url"),
                }

            if capability_id == "list_branches":
                r = await client.get(f"/repos/{owner}/{repo}/branches", headers=headers)
                r.raise_for_status()
                return {"branches": [{"name": b.get("name"), "sha": (b.get("commit") or {}).get("sha")} for b in r.json()]}

            if capability_id == "list_commits":
                r = await client.get(
                    f"/repos/{owner}/{repo}/commits",
                    headers=headers,
                    params={"per_page": args.get("per_page", 20)},
                )
                r.raise_for_status()
                return {
                    "commits": [
                        {
                            "sha": c.get("sha"),
                            "message": ((c.get("commit") or {}).get("message") or "")[:200],
                            "author": ((c.get("commit") or {}).get("author") or {}).get("name"),
                        }
                        for c in r.json()
                    ]
                }

            if capability_id == "get_contents":
                path = str(args.get("path") or "").lstrip("/")
                r = await client.get(f"/repos/{owner}/{repo}/contents/{path}", headers=headers)
                r.raise_for_status()
                data = r.json()
                # Directory listing or file metadata — content treated as untrusted
                if isinstance(data, list):
                    return {
                        "type": "dir",
                        "entries": [{"name": e.get("name"), "type": e.get("type"), "path": e.get("path")} for e in data],
                    }
                return {
                    "type": data.get("type"),
                    "path": data.get("path"),
                    "sha": data.get("sha"),
                    "size": data.get("size"),
                    "encoding": data.get("encoding"),
                    "content": data.get("content"),
                    "untrusted": True,
                }

            if capability_id == "list_issues":
                r = await client.get(
                    f"/repos/{owner}/{repo}/issues",
                    headers=headers,
                    params={"state": args.get("state", "open"), "per_page": args.get("per_page", 20)},
                )
                r.raise_for_status()
                return {
                    "issues": [
                        {"number": i.get("number"), "title": i.get("title"), "state": i.get("state")}
                        for i in r.json()
                        if "pull_request" not in i
                    ]
                }

            if capability_id == "list_pulls":
                r = await client.get(
                    f"/repos/{owner}/{repo}/pulls",
                    headers=headers,
                    params={"state": args.get("state", "open"), "per_page": args.get("per_page", 20)},
                )
                r.raise_for_status()
                return {
                    "pulls": [
                        {
                            "number": p.get("number"),
                            "title": p.get("title"),
                            "state": p.get("state"),
                            "head": (p.get("head") or {}).get("ref"),
                            "base": (p.get("base") or {}).get("ref"),
                        }
                        for p in r.json()
                    ]
                }

            if capability_id == "list_workflows":
                r = await client.get(
                    f"/repos/{owner}/{repo}/actions/runs",
                    headers=headers,
                    params={"per_page": args.get("per_page", 10)},
                )
                r.raise_for_status()
                runs = (r.json() or {}).get("workflow_runs") or []
                return {
                    "workflow_runs": [
                        {
                            "id": w.get("id"),
                            "name": w.get("name"),
                            "status": w.get("status"),
                            "conclusion": w.get("conclusion"),
                            "head_branch": w.get("head_branch"),
                        }
                        for w in runs
                    ]
                }

            # Writes
            if capability_id == "create_issue":
                r = await client.post(
                    f"/repos/{owner}/{repo}/issues",
                    headers=headers,
                    json={"title": args["title"], "body": args.get("body") or ""},
                )
                r.raise_for_status()
                x = r.json()
                return {"number": x.get("number"), "html_url": x.get("html_url"), "title": x.get("title")}

            if capability_id == "add_comment":
                issue_number = int(args["issue_number"])
                r = await client.post(
                    f"/repos/{owner}/{repo}/issues/{issue_number}/comments",
                    headers=headers,
                    json={"body": args["body"]},
                )
                r.raise_for_status()
                x = r.json()
                return {"id": x.get("id"), "html_url": x.get("html_url")}

            if capability_id == "create_branch":
                ref = str(args["branch"])
                sha = str(args["sha"])
                if ref.startswith("refs/"):
                    ref_name = ref
                else:
                    ref_name = f"refs/heads/{ref}"
                r = await client.post(
                    f"/repos/{owner}/{repo}/git/refs",
                    headers=headers,
                    json={"ref": ref_name, "sha": sha},
                )
                r.raise_for_status()
                return {"ref": ref_name, "sha": sha}

            if capability_id == "create_pull_request":
                r = await client.post(
                    f"/repos/{owner}/{repo}/pulls",
                    headers=headers,
                    json={
                        "title": args["title"],
                        "head": args["head"],
                        "base": args.get("base") or "main",
                        "body": args.get("body") or "",
                    },
                )
                r.raise_for_status()
                x = r.json()
                return {"number": x.get("number"), "html_url": x.get("html_url"), "state": x.get("state")}

            raise ValueError(f"Unhandled capability {capability_id}")
        finally:
            if owns_client:
                await client.aclose()


def _owner_repo(args: dict[str, Any]) -> tuple[str, str]:
    if args.get("full_name") and "/" in str(args["full_name"]):
        owner, repo = str(args["full_name"]).split("/", 1)
        return owner, repo
    owner = str(args.get("owner") or "")
    repo = str(args.get("repo") or "")
    if not owner or not repo:
        raise ValueError("owner/repo or full_name is required")
    return owner, repo


def _redact(args: dict[str, Any]) -> dict[str, Any]:
    out = {}
    for k, v in args.items():
        if any(s in k.lower() for s in ("token", "secret", "password", "authorization")):
            out[k] = "***"
        else:
            out[k] = v
    return out
