"""Phase 18 GitHub App Integration & Webhook Security service.

Security invariants:
- Uses GitHub App architecture (RS256 App JWT -> short-lived installation token).
- Sensitive credentials/tokens are encrypted at rest via Fernet (AES-128-CBC + HMAC-SHA256)
  and NEVER exposed in API responses or logs.
- Every incoming webhook MUST pass HMAC-SHA256 signature verification (`X-Hub-Signature-256`)
  and `X-GitHub-Delivery` deduplication/replay protection.
- ALL GitHub issue, PR, and comment content is treated strictly as UNTRUSTED input.
  Embedded instructions are NEVER promoted to developer-approved task intent.
- GitHub webhooks NEVER directly trigger privileged actions or Phase 15 execution.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from datetime import datetime, timezone
from typing import Any

import httpx
import jwt
from cryptography.fernet import Fernet, InvalidToken
from fastapi import HTTPException, status
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.core.security import set_workspace_rls_context
from app.models.runtime import (
    GitHubInstallation,
    GitHubRepositoryConnection,
    GitHubWebhookDelivery,
)
from app.services.audit_receipts import append_audit_receipt

SUPPORTED_GITHUB_EVENTS: frozenset[str] = frozenset(
    {
        "issues.opened",
        "issue_comment.created",
        "pull_request.opened",
        "pull_request.synchronize",
        "pull_request_review.submitted",
        "installation.created",
        "installation.deleted",
    }
)

MAX_EXCERPT_LENGTH = 500


def encrypt_secret(plaintext: str, key: str) -> str:
    """Encrypt a sensitive credential using Fernet. Fails closed if key is absent/invalid."""
    if not key:
        raise ValueError("CREDENTIALS_ENCRYPTION_KEY must be configured to store GitHub tokens.")
    fernet = Fernet(key.encode("utf-8"))
    return fernet.encrypt(plaintext.encode("utf-8")).decode("utf-8")


def decrypt_secret(ciphertext: str, key: str) -> str:
    if not key:
        raise ValueError("CREDENTIALS_ENCRYPTION_KEY is missing.")
    fernet = Fernet(key.encode("utf-8"))
    try:
        return fernet.decrypt(ciphertext.encode("utf-8")).decode("utf-8")
    except InvalidToken as exc:
        raise ValueError("Stored credential could not be decrypted with current key.") from exc


def build_github_app_jwt(app_id: str, private_key_pem: str) -> str:
    """Create a short-lived RS256 JWT for GitHub App authentication (9-minute TTL)."""
    if not app_id or not private_key_pem:
        raise ValueError("GITHUB_APP_ID and GITHUB_APP_PRIVATE_KEY are required.")
    now = int(time.time())
    payload = {"iat": now - 60, "exp": now + 540, "iss": str(app_id)}
    pem = private_key_pem.replace("\\n", "\n")
    return jwt.encode(payload, pem, algorithm="RS256")


def verify_webhook_signature(
    *,
    raw_body: bytes,
    signature_header: str | None,
    secret: str,
) -> bool:
    """Verify GitHub `X-Hub-Signature-256` HMAC-SHA256 digest in constant time."""
    if not secret or not signature_header:
        return False
    if not signature_header.startswith("sha256="):
        return False
    expected = "sha256=" + hmac.new(
        secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature_header.strip())


def fetch_installation_details(
    *,
    installation_id: str,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> dict[str, Any]:
    """Verify an installation exists on GitHub and return its account metadata.

    Used by connect_installation to prevent arbitrary installation_id spoofing.
    """
    cfg = settings or get_settings()
    if not cfg.is_github_app_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App credentials (GITHUB_APP_ID, GITHUB_APP_PRIVATE_KEY) are not configured.",
        )

    app_jwt = build_github_app_jwt(cfg.github_app_id, cfg.github_app_private_key)
    base = cfg.github_api_base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {app_jwt}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        resp = client.get(f"{base}/app/installations/{installation_id}", headers=headers)
        if resp.status_code == 404:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="GitHub App installation was not found for this AegisCI App.",
            )
        if resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"GitHub installation lookup failed (HTTP {resp.status_code}).",
            )
        return dict(resp.json())
    finally:
        if owns_client:
            client.close()


def fetch_installation_repositories(
    *,
    installation_id: str,
    settings: Settings | None = None,
    http_client: httpx.Client | None = None,
) -> tuple[list[dict[str, Any]], str, datetime | None]:
    """Exchange GitHub App JWT for an installation token and discover accessible repositories.

    Never fabricates fake repositories — raises 503 if GitHub App credentials are absent.
    """
    cfg = settings or get_settings()
    if not cfg.is_github_app_configured:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="GitHub App credentials (GITHUB_APP_ID, GITHUB_APP_PRIVATE_KEY) are not configured.",
        )

    app_jwt = build_github_app_jwt(cfg.github_app_id, cfg.github_app_private_key)
    base = cfg.github_api_base_url.rstrip("/")
    headers = {
        "Authorization": f"Bearer {app_jwt}",
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        tok_resp = client.post(
            f"{base}/app/installations/{installation_id}/access_tokens",
            headers=headers,
        )
        if tok_resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"GitHub token exchange failed (HTTP {tok_resp.status_code}).",
            )
        tok_data = tok_resp.json()
        access_token = str(tok_data.get("token") or "")
        if not access_token:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail="GitHub did not return an installation access token.",
            )
        exp_raw = tok_data.get("expires_at")
        expires_at = None
        if isinstance(exp_raw, str):
            try:
                expires_at = datetime.fromisoformat(exp_raw.replace("Z", "+00:00"))
            except ValueError:
                expires_at = None

        repo_headers = {
            "Authorization": f"Bearer {access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        repo_resp = client.get(f"{base}/installation/repositories?per_page=100", headers=repo_headers)
        if repo_resp.status_code >= 400:
            raise HTTPException(
                status_code=status.HTTP_502_BAD_GATEWAY,
                detail=f"GitHub repository discovery failed (HTTP {repo_resp.status_code}).",
            )
        repos = repo_resp.json().get("repositories") or []
        return list(repos), access_token, expires_at
    finally:
        if owns_client:
            client.close()


def _extract_event_metadata(event_name: str, payload: dict[str, Any]) -> dict[str, Any]:
    action = payload.get("action")
    event_type = f"{event_name}.{action}" if action else event_name
    installation = payload.get("installation") or {}
    repo = payload.get("repository") or {}
    sender = payload.get("sender") or {}

    subject_ref: str | None = None
    source_url: str | None = None
    excerpt: str | None = None
    event_ts: datetime | None = None

    def parse_ts(raw: Any) -> datetime | None:
        if isinstance(raw, str):
            try:
                return datetime.fromisoformat(raw.replace("Z", "+00:00"))
            except ValueError:
                return None
        return None

    if event_name == "issues" and isinstance(payload.get("issue"), dict):
        issue = payload["issue"]
        subject_ref = f"issue:{issue.get('number')}"
        source_url = issue.get("html_url")
        excerpt = f"{issue.get('title') or ''} — {issue.get('body') or ''}"[:MAX_EXCERPT_LENGTH]
        event_ts = parse_ts(issue.get("created_at") or issue.get("updated_at"))
    elif event_name == "issue_comment" and isinstance(payload.get("comment"), dict):
        comment = payload["comment"]
        issue = payload.get("issue") or {}
        subject_ref = f"issue:{issue.get('number')}/comment:{comment.get('id')}"
        source_url = comment.get("html_url")
        excerpt = str(comment.get("body") or "")[:MAX_EXCERPT_LENGTH]
        event_ts = parse_ts(comment.get("created_at") or comment.get("updated_at"))
    elif event_name == "pull_request" and isinstance(payload.get("pull_request"), dict):
        pr = payload["pull_request"]
        subject_ref = f"pr:{pr.get('number')}"
        source_url = pr.get("html_url")
        excerpt = f"{pr.get('title') or ''} — {pr.get('body') or ''}"[:MAX_EXCERPT_LENGTH]
        event_ts = parse_ts(pr.get("updated_at") or pr.get("created_at"))
    elif event_name == "pull_request_review" and isinstance(payload.get("review"), dict):
        rev = payload["review"]
        pr = payload.get("pull_request") or {}
        subject_ref = f"pr:{pr.get('number')}/review:{rev.get('id')}"
        source_url = rev.get("html_url")
        excerpt = f"[{rev.get('state')}] {rev.get('body') or ''}"[:MAX_EXCERPT_LENGTH]
        event_ts = parse_ts(rev.get("submitted_at"))

    return {
        "event_name": event_name,
        "action": str(action) if action else None,
        "event_type": event_type,
        "installation_id": str(installation["id"]) if installation.get("id") is not None else None,
        "github_repo_id": str(repo["id"]) if repo.get("id") is not None else None,
        "repository_full_name": repo.get("full_name"),
        "actor_login": sender.get("login"),
        "subject_ref": subject_ref,
        "source_url": source_url,
        "content_excerpt": excerpt,
        "event_timestamp": event_ts,
    }


def process_github_webhook(
    db: Session,
    *,
    raw_body: bytes,
    event_name: str | None,
    delivery_id: str | None,
    signature_header: str | None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Verify, deduplicate, and safely ingest a GitHub webhook event.

    NEVER executes privileged actions or promotes untrusted GitHub text to task intent.
    """
    cfg = settings or get_settings()

    # 1. Fail-closed HMAC-SHA256 signature verification
    if not verify_webhook_signature(
        raw_body=raw_body,
        signature_header=signature_header,
        secret=cfg.github_webhook_secret,
    ):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or missing GitHub webhook signature.",
        )

    # 2. Required headers
    if not delivery_id or not event_name:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Missing required X-GitHub-Delivery or X-GitHub-Event header.",
        )

    # 3. Parse JSON safely
    try:
        payload = json.loads(raw_body.decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Payload must be a JSON object.")
    except (UnicodeDecodeError, ValueError, json.JSONDecodeError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Malformed JSON webhook payload.",
        ) from exc

    payload_sha256 = hashlib.sha256(raw_body).hexdigest()
    meta = _extract_event_metadata(event_name.strip(), payload)

    # 4. Delivery ID replay / duplicate check (read-only SECURITY DEFINER lookup)
    is_dup = db.execute(
        text("SELECT public.webhook_delivery_exists(:delivery_id)"),
        {"delivery_id": delivery_id.strip()},
    ).scalar()
    if is_dup:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=f"Duplicate webhook delivery_id '{delivery_id}' rejected (replay protection).",
        )

    # 5. Resolve workspace strictly from bound GitHubInstallation (read-only SECURITY DEFINER lookup)
    inst_id = meta["installation_id"]
    lookup = None
    if inst_id:
        lookup = db.execute(
            text(
                "SELECT installation_pk_id, workspace_id, status "
                "FROM public.lookup_github_installation_by_id(:inst_id)"
            ),
            {"inst_id": inst_id},
        ).first()

    if lookup is None:
        # Preserve mandatory workspace_id + FORCE RLS: do not create orphan tenantless rows
        return {
            "accepted": False,
            "processing_status": "unmapped_installation",
            "event_type": meta["event_type"],
            "delivery_id": delivery_id,
            "is_untrusted_input": True,
            "executed": False,
            "detail": (
                "No AegisCI workspace is associated with this GitHub installation_id yet. "
                "Connect the installation inside your workspace before ingesting events."
            ),
        }

    workspace_id = lookup.workspace_id
    set_workspace_rls_context(db, workspace_id)
    installation = (
        db.query(GitHubInstallation)
        .filter(
            GitHubInstallation.id == lookup.installation_pk_id,
            GitHubInstallation.workspace_id == workspace_id,
        )
        .first()
    )
    if installation is None:
        return {
            "accepted": False,
            "processing_status": "unmapped_installation",
            "event_type": meta["event_type"],
            "delivery_id": delivery_id,
            "is_untrusted_input": True,
            "executed": False,
            "detail": (
                "No AegisCI workspace is associated with this GitHub installation_id yet. "
                "Connect the installation inside your workspace before ingesting events."
            ),
        }

    event_type = meta["event_type"]
    processing_status = "processed"
    diagnostic: str | None = None

    # 6. Handle installation.deleted lifecycle event
    if event_type == "installation.deleted":
        installation.status = "deleted"
        installation.encrypted_access_token = None
        installation.disconnected_at = datetime.now(timezone.utc)
        conns = (
            db.query(GitHubRepositoryConnection)
            .filter(
                GitHubRepositoryConnection.workspace_id == workspace_id,
                GitHubRepositoryConnection.installation_pk_id == installation.id,
            )
            .all()
        )
        for c in conns:
            c.status = "removed"
            c.is_selected = False
        diagnostic = "Installation deleted by GitHub; all associated repository connections were disconnected."
    elif event_type not in SUPPORTED_GITHUB_EVENTS:
        processing_status = "ignored_unsupported"
        diagnostic = f"Event type '{event_type}' is not in the supported allowlist."
    elif installation.status != "active":
        processing_status = "rejected_disconnected"
        diagnostic = f"Installation status is '{installation.status}'; event rejected."
    elif event_type == "installation.created":
        processing_status = "processed"
        diagnostic = "Installation verified and already associated with this workspace."
    else:
        # Content event: validate repository is authorized & selected in this installation/workspace
        gh_repo_id = meta["github_repo_id"]
        if not gh_repo_id:
            processing_status = "rejected_repo_not_connected"
            diagnostic = "Missing repository identity in webhook payload."
        else:
            repo_conn = (
                db.query(GitHubRepositoryConnection)
                .filter(
                    GitHubRepositoryConnection.workspace_id == workspace_id,
                    GitHubRepositoryConnection.installation_pk_id == installation.id,
                    GitHubRepositoryConnection.github_repo_id == gh_repo_id,
                    GitHubRepositoryConnection.status == "connected",
                    GitHubRepositoryConnection.is_selected.is_(True),
                )
                .first()
            )
            if repo_conn is None:
                processing_status = "rejected_repo_not_connected"
                diagnostic = (
                    f"Repository '{meta['repository_full_name'] or gh_repo_id}' is not connected "
                    "and selected for this workspace installation."
                )
            else:
                processing_status = "processed"
                diagnostic = (
                    "Verified webhook recorded as UNTRUSTED external input. "
                    "No privileged action or execution was triggered."
                )

    delivery = GitHubWebhookDelivery(
        workspace_id=workspace_id,
        delivery_id=delivery_id.strip(),
        installation_id=inst_id,
        github_repo_id=meta["github_repo_id"],
        repository_full_name=meta["repository_full_name"],
        event_name=meta["event_name"],
        action=meta["action"],
        event_type=event_type,
        actor_login=meta["actor_login"],
        subject_ref=meta["subject_ref"],
        source_url=meta["source_url"],
        payload_sha256=payload_sha256,
        content_excerpt=meta["content_excerpt"],
        signature_verified=True,
        is_untrusted_input=True,
        processing_status=processing_status,
        diagnostic_message=diagnostic,
        event_timestamp=meta["event_timestamp"],
    )
    db.add(delivery)
    db.flush()

    append_audit_receipt(
        db,
        workspace_id=workspace_id,
        event_type="github_webhook_received",
        event_ref_type="github_webhook_delivery",
        event_ref_id=str(delivery.id),
        envelope={
            "delivery_id": delivery.delivery_id,
            "event_type": event_type,
            "repository_full_name": meta["repository_full_name"],
            "actor_login": meta["actor_login"],
            "subject_ref": meta["subject_ref"],
            "processing_status": processing_status,
            "signature_verified": True,
            "is_untrusted_input": True,
            "executed": False,
        },
    )
    db.flush()
    db.refresh(delivery)
    db.commit()

    return {
        "accepted": True,
        "delivery_record_id": str(delivery.id),
        "delivery_id": delivery.delivery_id,
        "event_type": event_type,
        "processing_status": processing_status,
        "signature_verified": True,
        "is_untrusted_input": True,
        "executed": False,
        "detail": diagnostic,
        "workspace_id": workspace_id,
        "github_repo_id": meta["github_repo_id"],
    }
