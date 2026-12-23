"""Shared PostgreSQL-safe enumerations for AegisCI domain models."""

from __future__ import annotations

from enum import Enum


class WorkspaceRole(str, Enum):
    OWNER = "owner"
    ADMIN = "admin"
    DEVELOPER = "developer"
    REVIEWER = "reviewer"
    MEMBER = "member"
    VIEWER = "viewer"


class ContractStatus(str, Enum):
    DRAFT = "draft"
    ACTIVE = "active"
    SUPERSEDED = "superseded"
    SUSPENDED = "suspended"
    EXPIRED = "expired"
    REVOKED = "revoked"


class PolicyAction(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ESCALATE = "escalate"


class PolicySeverity(str, Enum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ProposalStatus(str, Enum):
    PENDING = "pending"
    VERIFIED = "verified"
    BLOCKED = "blocked"
    ESCALATED = "escalated"
    EXECUTED = "executed"


class VerdictType(str, Enum):
    ALLOW = "allow"
    DENY = "deny"
    ESCALATE = "escalate"


class ApprovalStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"
    EXPIRED = "expired"
    CANCELLED = "cancelled"


class ProvenanceSourceType(str, Enum):
    DEVELOPER_PROMPT = "developer_prompt"
    DEVELOPER_TASK = "developer_task"
    SIGNED_CONTRACT = "signed_contract"
    GITHUB_ISSUE = "github_issue"
    GITHUB_COMMENT = "github_comment"
    GITHUB_PR_COMMENT = "github_pr_comment"
    REPOSITORY_FILE = "repository_file"
    AGENT_INPUT = "agent_input"
    AGENT_OUTPUT = "agent_output"
    ACTION_PROPOSAL = "action_proposal"
    CONTRACT_EVALUATION = "contract_evaluation"
    MCP_TOOL_OUTPUT = "mcp_tool_output"
    EXTERNAL_URL = "external_url"
    SYSTEM_EVENT = "system_event"


class IntegrationProvider(str, Enum):
    GITHUB = "github"
    GITLAB = "gitlab"
    SLACK = "slack"
    WEBHOOK = "webhook"


class IntentVerificationOutcome(str, Enum):
    VERIFIED = "VERIFIED"
    UNJUSTIFIED = "UNJUSTIFIED"
    CONTRADICTED = "CONTRADICTED"
    UNVERIFIABLE = "UNVERIFIABLE"
    REVIEW_REQUIRED = "REVIEW_REQUIRED"
