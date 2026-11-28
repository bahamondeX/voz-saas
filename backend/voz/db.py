import time
import uuid

from sqlalchemy import Boolean, ForeignKey, Integer, String, Text, UniqueConstraint, create_engine
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker

from .config import settings


def uid():
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    name: Mapped[str] = mapped_column(String(120))
    password_hash: Mapped[str | None] = mapped_column(Text)
    google_sub: Mapped[str | None] = mapped_column(String(255), unique=True)
    mcp_subject: Mapped[str | None] = mapped_column(String(255), unique=True)
    # Never merge a Google identity into an unverified password account by email alone.
    email_verified: Mapped[bool] = mapped_column(Boolean, default=False)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class Workspace(Base):
    __tablename__ = "workspaces"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    profile: Mapped[str] = mapped_column(Text, default="{}")
    agent_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    knowledge_id: Mapped[str | None] = mapped_column(String(120))
    twilio_sid: Mapped[str | None] = mapped_column(String(40), unique=True)
    twilio_token: Mapped[str | None] = mapped_column(Text)
    purchase_enabled: Mapped[bool] = mapped_column(Boolean, default=False)
    # Service credit in USD cents, independent of the PEN checkout charge.
    balance_cents: Mapped[int] = mapped_column(Integer, default=0)


class ObAuthIdentity(Base):
    __tablename__ = "ob_auth_identities"
    issuer: Mapped[str] = mapped_column(String(255), primary_key=True)
    subject: Mapped[str] = mapped_column(String(255), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"), unique=True)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class Session(Base):
    __tablename__ = "sessions"
    token_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    user_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    csrf_hash: Mapped[str] = mapped_column(String(64))
    expires: Mapped[int] = mapped_column(Integer)


class OAuthState(Base):
    __tablename__ = "oauth_states"
    state_hash: Mapped[str] = mapped_column(String(64), primary_key=True)
    browser_hash: Mapped[str] = mapped_column(String(64))
    provider: Mapped[str] = mapped_column(String(30))
    user_id: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    verifier: Mapped[str] = mapped_column(Text)
    nonce: Mapped[str] = mapped_column(String(100))
    expires: Mapped[int] = mapped_column(Integer)


class Connection(Base):
    __tablename__ = "connections"
    __table_args__ = (UniqueConstraint("workspace_id", "provider"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    provider: Mapped[str] = mapped_column(String(30))
    tokens: Mapped[str] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(Text)
    expires: Mapped[int] = mapped_column(Integer, default=0)


class Number(Base):
    __tablename__ = "numbers"
    sid: Mapped[str] = mapped_column(String(40), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    number: Mapped[str] = mapped_column(String(20), unique=True)
    eleven_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    status: Mapped[str] = mapped_column(String(40), default="purchased")
    monthly_cents: Mapped[int] = mapped_column(Integer)


class ToolCredential(Base):
    __tablename__ = "tool_credentials"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    token_hash: Mapped[str] = mapped_column(String(64))
    token: Mapped[str] = mapped_column(Text)
    secret_id: Mapped[str | None] = mapped_column(String(120))
    tool_id: Mapped[str | None] = mapped_column(String(120))


class BillingOrder(Base):
    __tablename__ = "billing_orders"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    sku: Mapped[str] = mapped_column(String(60))
    title: Mapped[str] = mapped_column(String(120))
    price_cents: Mapped[int] = mapped_column(Integer)
    credit_cents: Mapped[int] = mapped_column(Integer)
    currency: Mapped[str] = mapped_column(String(3), default="PEN")
    status: Mapped[str] = mapped_column(String(30), default="creating")
    preference_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    checkout_url: Mapped[str | None] = mapped_column(Text)
    paid_payment_id: Mapped[str | None] = mapped_column(String(80), unique=True)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    expires: Mapped[int] = mapped_column(Integer)


class BillingPayment(Base):
    __tablename__ = "billing_payments"
    id: Mapped[str] = mapped_column(String(80), primary_key=True)
    order_id: Mapped[str] = mapped_column(ForeignKey("billing_orders.id"), index=True)
    status: Mapped[str] = mapped_column(String(30))
    granted_cents: Mapped[int] = mapped_column(Integer, default=0)
    reversed_cents: Mapped[int] = mapped_column(Integer, default=0)


class Operation(Base):
    __tablename__ = "operations"
    id: Mapped[str] = mapped_column(String(100), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    kind: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(30), default="pending")
    data: Mapped[str] = mapped_column(Text, default="{}")
    expires: Mapped[int] = mapped_column(Integer, default=0)


class Call(Base):
    __tablename__ = "calls"
    id: Mapped[str] = mapped_column(String(120), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    summary: Mapped[str] = mapped_column(Text)
    duration: Mapped[int] = mapped_column(Integer, default=0)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class Lead(Base):
    __tablename__ = "leads"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"))
    name: Mapped[str] = mapped_column(String(120))
    contact: Mapped[str] = mapped_column(String(320))
    reason: Mapped[str] = mapped_column(Text)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class Throttle(Base):
    __tablename__ = "throttle"
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    count: Mapped[int] = mapped_column(Integer, default=1)
    expires: Mapped[int] = mapped_column(Integer)


engine = create_engine(
    settings().database_url,
    **(
        {"connect_args": {"check_same_thread": False}} if settings().database_url.startswith("sqlite") else {}
    ),
    pool_pre_ping=True,
)
SessionLocal = sessionmaker(engine, expire_on_commit=False)


def get_db():
    with SessionLocal() as db:
        yield db


class MicrosoftAccount(Base):
    __tablename__ = "microsoft_accounts"
    __table_args__ = (UniqueConstraint("workspace_id", "tenant_id", "object_id"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    owner_id: Mapped[str] = mapped_column(ForeignKey("users.id"))
    tenant_id: Mapped[str] = mapped_column(String(36))
    object_id: Mapped[str] = mapped_column(String(36))
    label: Mapped[str] = mapped_column(String(320))
    tokens: Mapped[str | None] = mapped_column(Text)
    scopes: Mapped[str] = mapped_column(Text, default="")
    expires: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="connected")


class CommercePolicy(Base):
    __tablename__ = "commerce_policies"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=True)
    daily_limit: Mapped[int] = mapped_column(Integer, default=40)
    premium_units: Mapped[int] = mapped_column(Integer, default=0)
    published_id: Mapped[str | None] = mapped_column(String(36))
    agent_id: Mapped[str | None] = mapped_column(String(120))
    tool_ids: Mapped[str | None] = mapped_column(Text)


class CommerceRecipe(Base):
    __tablename__ = "commerce_recipes"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    account_id: Mapped[str] = mapped_column(ForeignKey("microsoft_accounts.id"), index=True)
    status: Mapped[str] = mapped_column(String(20), default="draft")
    config: Mapped[str] = mapped_column(Text)
    template_hash: Mapped[str | None] = mapped_column(String(64))
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class CommerceJob(Base):
    __tablename__ = "commerce_jobs"
    __table_args__ = (UniqueConstraint("workspace_id", "request_key"),)
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    recipe_id: Mapped[str] = mapped_column(ForeignKey("commerce_recipes.id"), index=True)
    request_key: Mapped[str] = mapped_column(String(100))
    input_hash: Mapped[str] = mapped_column(String(64))
    kind: Mapped[str] = mapped_column(String(24))
    input: Mapped[str] = mapped_column(Text)
    result: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_at: Mapped[int] = mapped_column(Integer, default=0)
    lease: Mapped[str | None] = mapped_column(String(36))
    lease_until: Mapped[int] = mapped_column(Integer, default=0)
    effect: Mapped[str | None] = mapped_column(String(40))
    error: Mapped[str | None] = mapped_column(String(80))
    agent_id: Mapped[str | None] = mapped_column(String(120))
    call_id: Mapped[str | None] = mapped_column(String(120))
    approved_by: Mapped[str | None] = mapped_column(ForeignKey("users.id"))
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    expires: Mapped[int] = mapped_column(Integer)
    updated: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))
    finished: Mapped[int | None] = mapped_column(Integer)


class CommerceAudit(Base):
    __tablename__ = "commerce_audit"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("commerce_jobs.id"), index=True)
    event: Mapped[str] = mapped_column(String(80))
    time: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class CommerceDocument(Base):
    __tablename__ = "commerce_documents"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    job_id: Mapped[str] = mapped_column(ForeignKey("commerce_jobs.id"), primary_key=True)
    format: Mapped[str] = mapped_column(String(4), primary_key=True)
    content: Mapped[str] = mapped_column(Text)


class CommerceUsage(Base):
    __tablename__ = "commerce_usage"
    job_id: Mapped[str] = mapped_column(ForeignKey("commerce_jobs.id"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    call_id: Mapped[str | None] = mapped_column(String(120))
    category: Mapped[str] = mapped_column(String(24), default="premium_action")
    units: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(20), default="reserved")


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_documents"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    name: Mapped[str] = mapped_column(String(160))
    markdown: Mapped[str] = mapped_column(Text)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class NumberTariff(Base):
    __tablename__ = "number_tariffs"
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"), primary_key=True)
    country: Mapped[str] = mapped_column(String(2))
    minute_usd: Mapped[str] = mapped_column(String(30))


class WalletEntry(Base):
    __tablename__ = "wallet_entries"
    id: Mapped[str] = mapped_column(String(180), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    kind: Mapped[str] = mapped_column(String(30))
    description: Mapped[str] = mapped_column(String(240))
    amount_cents: Mapped[int] = mapped_column(Integer)
    seconds: Mapped[int] = mapped_column(Integer, default=0)
    rate: Mapped[str] = mapped_column(String(30), default="0")
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class NumberRenewal(Base):
    __tablename__ = "number_renewals"
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"), primary_key=True)
    due: Mapped[int] = mapped_column(Integer)


class WelcomeCampaign(Base):
    __tablename__ = "welcome_campaigns"
    id: Mapped[str] = mapped_column(String(60), primary_key=True)
    allocated_cost_cents: Mapped[int] = mapped_column(Integer, default=0)
    grant_count: Mapped[int] = mapped_column(Integer, default=0)


class WelcomeGrant(Base):
    __tablename__ = "welcome_grants"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    identity_key: Mapped[str] = mapped_column(String(64), unique=True)
    campaign_id: Mapped[str] = mapped_column(ForeignKey("welcome_campaigns.id"), index=True)
    cost_cents: Mapped[int] = mapped_column(Integer)
    credit_units: Mapped[int] = mapped_column(Integer)
    remaining_seconds: Mapped[int] = mapped_column(Integer, default=180)
    phone_quote_id: Mapped[str | None] = mapped_column(String(36))
    phone_sid: Mapped[str | None] = mapped_column(ForeignKey("numbers.sid"), unique=True)
    release_at: Mapped[int | None] = mapped_column(Integer)
    released_at: Mapped[int | None] = mapped_column(Integer)
    expires: Mapped[int] = mapped_column(Integer)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class AppResource(Base):
    __tablename__ = "app_resources"
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), primary_key=True)
    app: Mapped[str] = mapped_column(String(40), primary_key=True)
    resource_id: Mapped[str] = mapped_column(String(120), primary_key=True)
    label: Mapped[str] = mapped_column(String(240))


class WelcomeCall(Base):
    __tablename__ = "welcome_calls"
    sid: Mapped[str] = mapped_column(String(40), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("welcome_grants.workspace_id"), index=True)
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"))
    status: Mapped[str] = mapped_column(String(20), default="reserved", index=True)
    reserved_seconds: Mapped[int] = mapped_column(Integer)
    billed_seconds: Mapped[int] = mapped_column(Integer, default=0)
    twiml: Mapped[str | None] = mapped_column(Text)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class CallCorrelation(Base):
    __tablename__ = "call_correlations"
    provider_sid: Mapped[str] = mapped_column(String(40), primary_key=True)
    conversation_id: Mapped[str] = mapped_column(String(120), unique=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"))
    billed_seconds: Mapped[int] = mapped_column(Integer)


class CreditRenewal(Base):
    __tablename__ = "credit_renewals"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    sku: Mapped[str] = mapped_column(String(60))
    price_cents: Mapped[int] = mapped_column(Integer)
    credit_cents: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(30), default="creating")
    checkout_url: Mapped[str | None] = mapped_column(Text)
    consent_at: Mapped[int] = mapped_column(Integer)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class NumberContinuity(Base):
    """Routing and billing state for numbers originally provisioned through the VOZ relay."""
    __tablename__ = "number_continuity"
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"), primary_key=True)
    state: Mapped[str] = mapped_column(String(20), default="promotional", index=True)
    covered_from: Mapped[int] = mapped_column(Integer)
    covered_until: Mapped[int] = mapped_column(Integer)
    retain_until: Mapped[int] = mapped_column(Integer)
    converted_at: Mapped[int | None] = mapped_column(Integer)
    conversion_order_id: Mapped[str | None] = mapped_column(ForeignKey("billing_orders.id"))
    release_started_at: Mapped[int | None] = mapped_column(Integer)


class RelayCharge(Base):
    __tablename__ = "relay_charges"
    call_sid: Mapped[str] = mapped_column(ForeignKey("welcome_calls.sid"), primary_key=True)
    reserved_cents: Mapped[int] = mapped_column(Integer)
    minute_rate: Mapped[str] = mapped_column(String(30))


class PreviewBudgetLock(Base):
    __tablename__ = "preview_budget_lock"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)


class PreviewSession(Base):
    __tablename__ = "preview_sessions"
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=uid)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    ticket_hash: Mapped[str] = mapped_column(String(64))
    status: Mapped[str] = mapped_column(String(20), default="preparing", index=True)
    max_seconds: Mapped[int] = mapped_column(Integer)
    cost_cents: Mapped[int] = mapped_column(Integer)
    per_minute: Mapped[str] = mapped_column(String(30))
    fixed_cents: Mapped[int] = mapped_column(Integer)
    expires: Mapped[int] = mapped_column(Integer)
    started: Mapped[int | None] = mapped_column(Integer)
    seconds: Mapped[int | None] = mapped_column(Integer)
    agent_id: Mapped[str | None] = mapped_column(String(120))
    conversation_id: Mapped[str | None] = mapped_column(String(120), unique=True)
    plan: Mapped[str] = mapped_column(Text)


class NumberRentalPeriod(Base):
    __tablename__ = "number_rental_periods"
    number_sid: Mapped[str] = mapped_column(ForeignKey("numbers.sid"), primary_key=True)
    starts: Mapped[int] = mapped_column(Integer, primary_key=True)
    ends: Mapped[int] = mapped_column(Integer)
    amount_cents: Mapped[int] = mapped_column(Integer)
    funding: Mapped[str] = mapped_column(String(20))


class StudioEvent(Base):
    __tablename__ = "studio_preview_events"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    session_id: Mapped[str] = mapped_column(ForeignKey("preview_sessions.id"), index=True)
    kind: Mapped[str] = mapped_column(String(24))
    summary: Mapped[str] = mapped_column(String(320))
    elapsed_ms: Mapped[int | None] = mapped_column(Integer)
    created: Mapped[int] = mapped_column(Integer, default=lambda: int(time.time()))


class MeetingClaim(Base):
    __tablename__ = "studio_meeting_claims"
    action_id: Mapped[str] = mapped_column(ForeignKey("operations.id"), primary_key=True)
    workspace_id: Mapped[str] = mapped_column(ForeignKey("workspaces.id"), index=True)
    provider: Mapped[str] = mapped_column(String(24))
    starts: Mapped[int] = mapped_column(Integer)
    ends: Mapped[int] = mapped_column(Integer)
