from sqlalchemy import BigInteger, Column, Integer, String, Boolean, DateTime, ForeignKey, Text, Float, JSON, Index, UniqueConstraint, text, false
from sqlalchemy.orm import relationship
from database import Base
from datetime import datetime, timezone

def utc_now():
    return datetime.now(timezone.utc)

class Tenant(Base):
    __tablename__ = "tenants"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String, index=True, nullable=False)
    website = Column(String, nullable=True)
    industry = Column(String, nullable=True)
    address = Column(String, nullable=True)
    plan = Column(String(50), default="Starter")
    created_at = Column(DateTime, default=utc_now)
    # FE-0.1-A-T01: Platform governance kill-switch state (active | suspended)
    status = Column(String(24), default="active", server_default="active", nullable=False, index=True)
    suspended_at = Column(DateTime, nullable=True)
    suspended_reason = Column(Text, nullable=True)
    # GR-1.1-A-T01: First-touch acquisition attribution (nullable, never overwritten by invites)
    acquisition_source = Column(String(120), nullable=True)
    acquisition_medium = Column(String(120), nullable=True)
    acquisition_campaign = Column(String(160), nullable=True)
    acquisition_referrer = Column(String(255), nullable=True)
    acquisition_landing_path = Column(String(255), nullable=True)

    users = relationship("User", back_populates="tenant")
    settings = relationship("TenantSettings", back_populates="tenant", uselist=False, cascade="all, delete-orphan")
    memberships = relationship("Membership", back_populates="tenant", cascade="all, delete-orphan")
    collections = relationship("Collection", back_populates="tenant", cascade="all, delete-orphan")
    query_templates = relationship("QueryTemplate", back_populates="tenant", cascade="all, delete-orphan")
    dashboards = relationship("Dashboard", back_populates="tenant", cascade="all, delete-orphan")
    subscriptions = relationship("Subscription", back_populates="tenant", cascade="all, delete-orphan")
    metered_usages = relationship("MeteredUsage", back_populates="tenant", cascade="all, delete-orphan")
    rate_limits = relationship("RateLimit", back_populates="tenant", cascade="all, delete-orphan")
    security_policy = relationship("SecurityPolicy", back_populates="tenant", uselist=False, cascade="all, delete-orphan")
    audit_logs = relationship("AuditLog", back_populates="tenant", cascade="all, delete-orphan")
    llm_providers = relationship(
        "TenantLLMProvider",
        back_populates="tenant",
        cascade="all, delete-orphan",
        order_by="TenantLLMProvider.priority.asc()",
    )

class TenantSettings(Base):
    __tablename__ = "tenant_settings"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False)
    theme_mode = Column(String(20), default="light")
    custom_domain = Column(String(255), nullable=True)
    notifications_enabled = Column(Boolean, default=True)
    branding_logo_url = Column(String(500), nullable=True)
    strict_privacy_mode = Column(Boolean, default=False, nullable=False)
    byok_fallback_to_system = Column(Boolean, default=False, nullable=False)
    # Which keys power this organization's AI: "system" (platform-managed, default)
    # or "own" (the organization's BYOK keys in tenant_llm_providers with user_id NULL).
    llm_key_mode = Column(String(20), default="system", nullable=False, server_default="system")
    embedding_provider_override = Column(String(64), nullable=True)
    embedding_model_override = Column(String(128), nullable=True)
    embedding_dimensions = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="settings")


class TenantLLMProvider(Base):
    """Encrypted per-tenant Bring-Your-Own-Key (BYOK) LLM provider configuration."""
    __tablename__ = "tenant_llm_providers"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(50), nullable=False)  # gemini | groq | openai | openrouter | cloudflare | sambanova | mistral | custom
    label = Column(String(100), nullable=True)
    api_key_encrypted = Column(Text, nullable=False)
    base_url = Column(String(500), nullable=True)
    model = Column(String(150), nullable=True)
    priority = Column(Integer, default=1, nullable=False)
    is_enabled = Column(Boolean, default=True, nullable=False)  # False = paused
    # NULL = organization key; set = a member's personal key (used only for that member).
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=True, index=True)
    status = Column(String(20), default="active", nullable=False, server_default="active")  # active | invalid
    is_default = Column(Boolean, default=False, nullable=False, server_default=false())
    fingerprint = Column(String(64), nullable=True, index=True)
    suffix = Column(String(8), nullable=True)
    last_validated_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    cooldown_until = Column(DateTime, nullable=True)
    last_error = Column(String(300), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant", back_populates="llm_providers")


class LlmRequestUsage(Base):
    """Append-only record of one LLM provider attempt. Never stores prompts, answers or secrets."""
    __tablename__ = "llm_request_usage"
    __table_args__ = (
        Index("ix_llm_usage_tenant_created", "tenant_id", "created_at"),
        Index("ix_llm_usage_user_created", "user_id", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(64), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    credential_id = Column(Integer, ForeignKey("tenant_llm_providers.id", ondelete="SET NULL"), nullable=True, index=True)
    credential_label = Column(String(100), nullable=True)
    credential_suffix = Column(String(8), nullable=True)
    key_source = Column(String(20), nullable=False, default="system")  # system | organization | personal
    provider = Column(String(50), nullable=False)
    feature = Column(String(100), nullable=False, default="general")
    requested_model = Column(String(150), nullable=True)
    status = Column(String(20), nullable=False, default="success")  # success | failed
    http_status = Column(Integer, nullable=True)
    error_code = Column(String(50), nullable=True)
    input_tokens = Column(Integer, nullable=False, default=0)
    output_tokens = Column(Integer, nullable=False, default=0)
    total_tokens = Column(Integer, nullable=False, default=0)
    latency_ms = Column(Integer, nullable=False, default=0)
    created_at = Column(DateTime, default=utc_now, nullable=False, index=True)

class User(Base):
    __tablename__ = "users"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, unique=True, index=True, nullable=False)
    hashed_password = Column(String, nullable=False)
    full_name = Column(String)
    role = Column(String, default="Admin") # Admin, Business Owner, Developer
    is_platform_admin = Column(Boolean, default=False, nullable=False)
    platform_role = Column(String(24), nullable=True, index=True)
    # Personal AI key choice: "inherit" (follow the organization, default) or "own" (use my BYOK keys first).
    llm_key_mode = Column(String(20), default="inherit", nullable=False, server_default="inherit")
    token_version = Column(Integer, default=1, nullable=False)
    is_active = Column(Boolean, default=True)
    is_verified = Column(Boolean, default=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    avatar_url = Column(String(500), nullable=True)
    phone = Column(String(50), nullable=True)
    scim_external_id = Column(String(255), nullable=True, index=True)
    rls_attributes_json = Column(JSON, nullable=True)
    walkthrough_completed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="users")
    memberships = relationship("Membership", back_populates="user", cascade="all, delete-orphan")

class Role(Base):
    __tablename__ = "roles"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(50), unique=True, index=True, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    permissions = relationship("Permission", back_populates="role", cascade="all, delete-orphan")
    memberships = relationship("Membership", back_populates="role")

class Permission(Base):
    __tablename__ = "permissions"

    id = Column(Integer, primary_key=True, index=True)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="CASCADE"), nullable=False)
    action = Column(String(50), nullable=False)    # read, write, delete, execute, manage
    resource = Column(String(50), nullable=False)  # databases, documents, queries, api_keys, users, all
    created_at = Column(DateTime, default=utc_now)

    role = relationship("Role", back_populates="permissions")

class Membership(Base):
    __tablename__ = "memberships"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    role_id = Column(Integer, ForeignKey("roles.id", ondelete="SET NULL"), nullable=True)
    is_owner = Column(Boolean, default=False)
    joined_at = Column(DateTime, default=utc_now)

    user = relationship("User", back_populates="memberships")
    tenant = relationship("Tenant", back_populates="memberships")
    role = relationship("Role", back_populates="memberships")

class UserDatabaseAccess(Base):
    __tablename__ = "user_database_access"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=False)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)

class TenantInvite(Base):
    __tablename__ = "tenant_invites"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True, nullable=False)
    token = Column(String, unique=True, index=True, nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    role = Column(String, default="Team Member")
    database_ids = Column(String, nullable=True) # Comma-separated list of database IDs
    expires_at = Column(DateTime, nullable=False)
    is_accepted = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")

class DatabaseConnection(Base):
    __tablename__ = "database_connections"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String, nullable=False)
    db_type = Column(String, nullable=False)
    host = Column(String, nullable=True)
    username = Column(String, nullable=True)
    password = Column(String, nullable=True) # Encrypted at rest using Fernet
    database = Column(String, nullable=True)
    port = Column(Integer, nullable=True)
    connection_string = Column(String, nullable=True)
    tables_metadata = Column(JSON, nullable=True)
    insights_cache = Column(JSON, nullable=True)
    insights_cached_at = Column(DateTime, nullable=True)
    insights_cache_version = Column(Integer, nullable=False, default=0, server_default=text("0"))
    description = Column(String, nullable=True)
    max_bytes_scanned = Column(BigInteger, nullable=True)
    warehouse_auth_json_encrypted = Column(Text, nullable=True)
    status = Column(String, default="connected")
    created_at = Column(DateTime, default=utc_now)
    
    tenant = relationship("Tenant")
    secrets = relationship("Secret", back_populates="connection", cascade="all, delete-orphan")
    schemas = relationship("DatabaseSchema", back_populates="connection", cascade="all, delete-orphan")
    system_metrics = relationship("SystemMetric", back_populates="connection", cascade="all, delete-orphan")

class Secret(Base):
    __tablename__ = "secrets"

    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    provider = Column(String(50), default="local")
    encrypted_credentials = Column(Text, nullable=False)
    key_version = Column(String(50), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    connection = relationship("DatabaseConnection", back_populates="secrets")

class DatabaseSchema(Base):
    __tablename__ = "database_schemas"

    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    schema_name = Column(String(255), nullable=False, default="public")
    last_sync = Column(DateTime, default=utc_now)

    connection = relationship("DatabaseConnection", back_populates="schemas")
    tables = relationship("TableMetadata", back_populates="schema", cascade="all, delete-orphan")
    relationships = relationship("TableRelationship", back_populates="schema", cascade="all, delete-orphan")

class TableMetadata(Base):
    __tablename__ = "table_metadata"

    id = Column(Integer, primary_key=True, index=True)
    schema_id = Column(Integer, ForeignKey("database_schemas.id", ondelete="CASCADE"), nullable=False)
    table_name = Column(String(255), nullable=False, index=True)
    semantic_description = Column(Text, nullable=True)
    is_fact_table = Column(Boolean, default=False)
    kind = Column(String(50), default="table")  # "table" or "view"
    row_count_estimate = Column(Integer, default=0)

    schema = relationship("DatabaseSchema", back_populates="tables")
    columns = relationship("ColumnMetadata", back_populates="table", cascade="all, delete-orphan")

class ColumnMetadata(Base):
    __tablename__ = "column_metadata"

    id = Column(Integer, primary_key=True, index=True)
    table_id = Column(Integer, ForeignKey("table_metadata.id", ondelete="CASCADE"), nullable=False)
    column_name = Column(String(255), nullable=False, index=True)
    data_type = Column(String(100), nullable=False)
    is_pii = Column(Boolean, default=False)
    is_primary_key = Column(Boolean, default=False)
    is_foreign_key = Column(Boolean, default=False)
    foreign_key_target = Column(String(255), nullable=True)
    is_nullable = Column(Boolean, default=True)
    is_unique = Column(Boolean, default=False)
    sample_data = Column(JSON, nullable=True)
    unit_type = Column(String(50), nullable=True)

    table = relationship("TableMetadata", back_populates="columns")

class TableRelationship(Base):
    __tablename__ = "table_relationships"

    id = Column(Integer, primary_key=True, index=True)
    schema_id = Column(Integer, ForeignKey("database_schemas.id", ondelete="CASCADE"), nullable=False, index=True)
    kind = Column(String(50), default="foreign_key")  # "foreign_key" | "inferred"
    constraint_name = Column(String(255), nullable=True)
    source_table = Column(String(255), nullable=False)
    source_schema = Column(String(255), nullable=True)
    source_columns = Column(JSON, nullable=False)
    target_table = Column(String(255), nullable=False)
    target_schema = Column(String(255), nullable=True)
    target_columns = Column(JSON, nullable=False)

    __table_args__ = (
        Index("idx_table_relationships_schema_id", "schema_id"),
    )

    schema = relationship("DatabaseSchema", back_populates="relationships")

class ApiKey(Base):
    __tablename__ = "api_keys"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String, nullable=False)
    description = Column(String, nullable=True)
    key = Column(String, unique=True, index=True, nullable=True)
    key_prefix = Column(String(16), nullable=True)
    hashed_key = Column(String(64), unique=True, index=True, nullable=True)
    status = Column(String, default="active") # active, revoked
    total_requests = Column(Integer, default=0)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    
    tenant = relationship("Tenant")

class WidgetKey(Base):
    __tablename__ = "widget_keys"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    public_key = Column(String(64), unique=True, index=True, nullable=False)
    name = Column(String(100), default="Default Widget")
    allowed_origins = Column(JSON, nullable=False, default=list) # e.g. ["https://example.com"]
    enabled = Column(Boolean, default=True)
    monthly_message_cap = Column(Integer, default=1000)
    allow_sql = Column(Boolean, default=False)
    allow_connector_tools = Column(Boolean, default=False, nullable=False)
    allowed_database_ids = Column(JSON, nullable=True, default=list)
    allowed_tables = Column(JSON, nullable=True, default=list)
    previous_key = Column(String(64), nullable=True)
    previous_key_expires_at = Column(DateTime, nullable=True)
    # A widget's own look (migration 030). NULL = follows the organization's ChatbotConfig.
    appearance_json = Column(JSON, nullable=True)
    widget_title = Column(String(80), nullable=True)
    greeting_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    document_associations = relationship("WidgetKeyDocument", back_populates="widget_key", cascade="all, delete-orphan")

    @property
    def uses_own_look(self) -> bool:
        return self.appearance_json is not None

class WidgetKeyDocument(Base):
    __tablename__ = "widget_key_documents"

    id = Column(Integer, primary_key=True, index=True)
    widget_key_id = Column(Integer, ForeignKey("widget_keys.id", ondelete="CASCADE"), nullable=False, index=True)
    document_id = Column(Integer, ForeignKey("documents.id", ondelete="CASCADE"), nullable=False, index=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        UniqueConstraint("widget_key_id", "document_id", name="uq_widget_key_document"),
    )

    widget_key = relationship("WidgetKey", back_populates="document_associations")
    document = relationship("Document", backref="widget_key_associations")

class ChatbotConfig(Base):
    __tablename__ = "chatbot_configs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), unique=True, nullable=False)
    theme_color = Column(String, default="#3b82f6")
    widget_title = Column(String, default="AI Assistant")
    greeting_message = Column(String, default="Hi! I'm your AI assistant. Ask me anything about your data.")
    position = Column(String, default="bottom-right")
    welcome_delay = Column(Integer, default=3)
    max_history = Column(Integer, default=10)
    sound_enabled = Column(Boolean, default=True)
    # Full widget look (schemas.WidgetAppearance); NULL = defaults derived from theme_color.
    appearance_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")

class Document(Base):
    __tablename__ = "documents"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    name = Column(String, nullable=False)
    file_type = Column(String, nullable=False)
    size = Column(Integer, default=0)
    status = Column(String, default="Processing") # Completed, Processing, Failed
    embeddings_count = Column(Integer, default=0)
    line_count = Column(Integer, default=0)
    paragraph_count = Column(Integer, default=0)
    table_count = Column(Integer, default=0)
    image_count = Column(Integer, default=0)
    progress = Column(Float, default=0.0)         # 0.0 to 1.0 processing progress
    error_message = Column(Text, nullable=True)    # Diagnostic info on failure
    total_pages = Column(Integer, default=0)       # Total pages in document
    pages_processed = Column(Integer, default=0)   # Pages completed so far
    visual_pages = Column(Integer, default=0)      # Pages that required VLM processing
    celery_task_id = Column(String, nullable=True)
    embedding_model = Column(String, default="all-MiniLM-L6-v2")
    storage_key = Column(String(512), nullable=True)
    content_sha256 = Column(String(64), nullable=True)
    version = Column(Integer, default=1, nullable=False)
    ingestion_job_id = Column(String(64), nullable=True)
    progress_step = Column(String(64), default="queued", nullable=True)
    last_heartbeat_at = Column(DateTime, nullable=True)
    is_deleted = Column(Boolean, default=False, nullable=False, server_default=text("false"))
    source_connection_id = Column(Integer, nullable=True, index=True)
    external_source_id = Column(String(512), nullable=True, index=True)
    external_version = Column(String(255), nullable=True)
    acl_principals_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    tenant = relationship("Tenant")
    chunks = relationship("DocumentChunk", back_populates="document", cascade="all, delete-orphan")

class DocumentChunk(Base):
    __tablename__ = "document_chunks"

    id = Column(Integer, primary_key=True, index=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=False)
    content = Column(String, nullable=False)
    overlap_chars = Column(Integer, default=0)
    chunk_index = Column(Integer, nullable=False)
    page_number = Column(Integer, nullable=True)
    content_type = Column(String, default="text")       # "text" | "table" | "image"
    section_heading = Column(String, nullable=True)
    reference_id = Column(String, nullable=True)
    parent_chunk_id = Column(Integer, ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=True)
    hierarchy_level = Column(Integer, default=1, nullable=False)  # 0 = parent (section/table), 1 = child (paragraph/leaf)
    acl_principals_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    
    document = relationship("Document", back_populates="chunks")
    parent_chunk = relationship("DocumentChunk", remote_side=[id], backref="child_chunks")

class PasswordResetOTP(Base):
    __tablename__ = "password_reset_otps"

    id = Column(Integer, primary_key=True, index=True)
    email = Column(String, index=True, nullable=False)
    otp_code = Column(String, nullable=False)
    expires_at = Column(DateTime, nullable=False)
    created_at = Column(DateTime, default=utc_now)

class SchemaRegistry(Base):
    __tablename__ = "schema_registry"

    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)
    table_name = Column(String, nullable=False, index=True)
    column_name = Column(String, nullable=False, index=True)
    data_type = Column(String, nullable=False)
    semantic_type = Column(String, default="UNKNOWN", nullable=True) # ID, UUID, DATE, DATETIME, NUMERIC_MEASURE, CURRENCY/AMOUNT, CATEGORY, TEXT, BOOLEAN, UNKNOWN
    is_primary_key = Column(Boolean, default=False)
    is_foreign_key = Column(Boolean, default=False)
    foreign_key_target = Column(String, nullable=True) # e.g. "customers.id"
    is_measure = Column(Boolean, default=False)
    is_dimension = Column(Boolean, default=False)
    is_time_axis = Column(Boolean, default=False)
    cardinality = Column(Integer, nullable=True)
    min_value = Column(Float, nullable=True)
    max_value = Column(Float, nullable=True)
    mean_value = Column(Float, nullable=True)
    null_percentage = Column(Float, default=0.0)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class KpiDefinition(Base):
    __tablename__ = "kpi_definitions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    connection_id = Column(Integer, ForeignKey("database_connections.id"), nullable=False)
    kpi_title = Column(String, nullable=False)
    aggregation_function = Column(String, nullable=True) # SUM, AVG, COUNT, MAX, MIN, COUNT_DISTINCT
    target_column = Column(String, nullable=False)
    dimension_column = Column(String, nullable=True)
    time_column = Column(String, nullable=True)
    default_chart_type = Column(String, default="Line") # Line, Bar, Donut, Scatter, Funnel, etc.
    priority = Column(Integer, default=1)
    reasoning = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

class DashboardLayout(Base):
    __tablename__ = "dashboard_layouts"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    connection_id = Column(Integer, ForeignKey("database_connections.id"), nullable=True)
    document_id = Column(Integer, ForeignKey("documents.id"), nullable=True)
    source_type = Column(String, default="database") # database, document
    source_archetype = Column(String, default="relational_sql") # relational_timeseries, relational_categorical, tabular_spreadsheet, document_knowledge
    layout_name = Column(String, default="Default Layout")
    business_domain = Column(String, nullable=True)
    domain_mapping = Column(JSON, nullable=True) # Confirmed variable-to-column mappings
    widget_positions = Column(JSON, nullable=True)
    charts_config = Column(JSON, nullable=True)
    filters_config = Column(JSON, nullable=True)
    validation_warnings = Column(JSON, nullable=True)
    used_fallback = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

class AiInsight(Base):
    __tablename__ = "ai_insights"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    category = Column(String, default="General") # Sales, Revenue, Customer, Support, Inventory
    title = Column(String, nullable=False)
    description = Column(Text, nullable=False)
    severity = Column(String, default="warning") # warning, alert, critical, success, opportunity
    confidence_score = Column(Integer, default=90)
    trend = Column(String, default="up") # up, down, neutral
    sparkline_values = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

class ExecutedQuery(Base):
    __tablename__ = "executed_queries"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False)
    database_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=True)
    raw_query = Column(Text, nullable=True)
    sql_generated = Column(Text, nullable=True)
    execution_time_ms = Column(Float, default=0.0)
    rows_returned = Column(Integer, default=0)
    status = Column(String, default="success") # success, failed, blocked
    was_successful = Column(Boolean, default=True)
    error_message = Column(Text, nullable=True)
    executed_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    user = relationship("User")
    database = relationship("DatabaseConnection")
    message = relationship("Message", back_populates="executed_queries")
    safety_logs = relationship("QuerySafetyLog", back_populates="executed_query", cascade="all, delete-orphan")

class QueryTemplate(Base):
    __tablename__ = "query_templates"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False)
    sql_template = Column(Text, nullable=False)
    description = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="query_templates")

class QuerySafetyLog(Base):
    __tablename__ = "query_safety_logs"

    id = Column(Integer, primary_key=True, index=True)
    query_id = Column(Integer, ForeignKey("executed_queries.id", ondelete="CASCADE"), nullable=False)
    passed_validation = Column(Boolean, nullable=False, default=True)
    violation_details = Column(Text, nullable=True)
    checked_at = Column(DateTime, default=utc_now)

    executed_query = relationship("ExecutedQuery", back_populates="safety_logs")

class Intent(Base):
    __tablename__ = "intents"

    id = Column(Integer, primary_key=True, index=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False)
    intent_name = Column(String(255), nullable=False)
    confidence = Column(Float, default=1.0)
    created_at = Column(DateTime, default=utc_now)

    message = relationship("Message", back_populates="intents")

class Collection(Base):
    __tablename__ = "collections"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(255), nullable=False, index=True)
    description = Column(Text, nullable=True)
    vector_provider = Column(String(50), default="faiss")
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="collections")
    vector_records = relationship("VectorRecord", back_populates="collection", cascade="all, delete-orphan")

class VectorRecord(Base):
    __tablename__ = "vector_records"

    id = Column(Integer, primary_key=True, index=True)
    chunk_id = Column(Integer, ForeignKey("document_chunks.id", ondelete="CASCADE"), nullable=False)
    collection_id = Column(Integer, ForeignKey("collections.id", ondelete="CASCADE"), nullable=False)
    vector_external_id = Column(String(255), nullable=False, index=True)
    created_at = Column(DateTime, default=utc_now)

    chunk = relationship("DocumentChunk")
    collection = relationship("Collection", back_populates="vector_records")

class QueryLog(Base):
    __tablename__ = "query_logs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    widget_key_id = Column(Integer, ForeignKey("widget_keys.id"), nullable=True, index=True)
    database_id = Column(Integer, ForeignKey("database_connections.id"), nullable=True)
    natural_query = Column(Text, nullable=True)
    generated_sql = Column(Text, nullable=True)
    status = Column(String(50), default="success")
    execution_time_ms = Column(Float, default=0.0)
    rows_returned = Column(Integer, default=0)
    tokens_used = Column(Integer, default=0)
    error_message = Column(Text, nullable=True)
    source = Column(String(50), default="web")
    widget_key_id = Column(Integer, ForeignKey("widget_keys.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        Index("idx_query_logs_widget_key_created", "widget_key_id", "created_at"),
    )

    tenant = relationship("Tenant")
    user = relationship("User")
    database = relationship("DatabaseConnection")
    widget_key = relationship("WidgetKey")

class Conversation(Base):
    __tablename__ = "conversations"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    title = Column(String, default="New Conversation")
    platform = Column(String, default="web")
    summary_text = Column(Text, nullable=True)
    summary_turn_count = Column(Integer, default=0, nullable=False)
    is_custom_title = Column(Boolean, default=False, nullable=False, server_default=text("false"))
    context_state = Column(JSON, nullable=True)
    context_version = Column(Integer, default=0, nullable=False, server_default="0")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    user = relationship("User")
    messages = relationship("Message", back_populates="conversation", cascade="all, delete-orphan")
    shares = relationship("ConversationShare", back_populates="conversation", cascade="all, delete-orphan")

class ConversationShare(Base):
    __tablename__ = "conversation_shares"
    __table_args__ = (
        UniqueConstraint("conversation_id", "shared_with_user_id", name="uq_conversation_shares_conv_user"),
    )

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    shared_with_user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    granted_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)

    conversation = relationship("Conversation", back_populates="shares")
    shared_with_user = relationship("User", foreign_keys=[shared_with_user_id])
    granted_by_user = relationship("User", foreign_keys=[granted_by_user_id])

class Message(Base):
    __tablename__ = "messages"

    id = Column(Integer, primary_key=True, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id"), nullable=False)
    sender_role = Column(String(20), nullable=False)
    content = Column(Text, nullable=False)
    sanitized_content = Column(Text, nullable=True)
    query_type = Column(String(20), default="rag")
    metadata_json = Column(JSON, nullable=True)
    grounding_data = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    conversation = relationship("Conversation", back_populates="messages")
    intents = relationship("Intent", back_populates="message", cascade="all, delete-orphan")
    executed_queries = relationship("ExecutedQuery", back_populates="message", cascade="all, delete-orphan")

class Dataset(Base):
    __tablename__ = "datasets"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    name = Column(String, nullable=False)
    file_type = Column(String, nullable=False)  # csv, xlsx, etc.
    file_path = Column(String, nullable=False)
    file_size = Column(String, nullable=False)
    columns = Column(JSON, nullable=False)
    row_count = Column(Integer, nullable=False)
    analysis_results = Column(JSON, nullable=True)
    indexing_status = Column(String, default="ready")
    ml_insights_cache = Column(JSON, nullable=True)
    ml_insights_cached_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    owner = relationship("User")


class GeneratedInsight(Base):
    __tablename__ = "generated_insights"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    database_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True)
    title = Column(String(255), nullable=False)
    category = Column(String(100), default="Operational")  # Revenue, Performance, Customer Success, Operational
    severity = Column(String(50), default="opportunity")   # critical, warning, alert, opportunity
    summary = Column(Text, nullable=False)
    impact_score = Column(Float, default=0.0)
    confidence_score = Column(Float, default=1.0)
    status = Column(String(50), default="active")          # active, dismissed, actioned, archived
    batch_id = Column(String(64), nullable=True, index=True)
    chart_json = Column(JSON, nullable=True)
    sources_json = Column(JSON, nullable=True)
    evidence_json = Column(JSON, nullable=True)
    generation_mode = Column(String(32), nullable=True)
    llm_provider = Column(String(64), nullable=True)
    helpful_vote = Column(Integer, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    database = relationship("DatabaseConnection")
    recommendations = relationship("Recommendation", back_populates="insight", cascade="all, delete-orphan")


class Recommendation(Base):
    __tablename__ = "recommendations"

    id = Column(Integer, primary_key=True, index=True)
    insight_id = Column(Integer, ForeignKey("generated_insights.id", ondelete="CASCADE"), nullable=False)
    action_step = Column(Text, nullable=False)
    priority = Column(String(20), default="medium")        # high, medium, low
    action_type = Column(String(50), default="general")    # navigate_logs, navigate_databases, navigate_analytics, general
    action_url = Column(String(255), nullable=True)
    status = Column(String(50), default="pending")         # pending, completed
    action_payload_json = Column(JSON, nullable=True)
    executed_resource_type = Column(String(50), nullable=True)
    executed_resource_id = Column(Integer, nullable=True)
    executed_resource_url = Column(String(255), nullable=True)
    executed_at = Column(DateTime, nullable=True)

    insight = relationship("GeneratedInsight", back_populates="recommendations")


class Dashboard(Base):
    __tablename__ = "dashboards"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    title = Column(String(255), nullable=False)
    layout_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant", back_populates="dashboards")
    widgets = relationship("Widget", back_populates="dashboard", cascade="all, delete-orphan")

class Widget(Base):
    __tablename__ = "widgets"

    id = Column(Integer, primary_key=True, index=True)
    dashboard_id = Column(Integer, ForeignKey("dashboards.id", ondelete="CASCADE"), nullable=False)
    type = Column(String(50), nullable=False)
    config_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    dashboard = relationship("Dashboard", back_populates="widgets")

class Subscription(Base):
    __tablename__ = "subscriptions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    stripe_id = Column(String(255), unique=True, index=True, nullable=True)
    stripe_customer_id = Column(String(255), nullable=True, index=True)
    stripe_price_id = Column(String(255), nullable=True)
    plan_tier = Column(String(50), default="free")
    plan_version = Column(Integer, default=1, nullable=False)
    status = Column(String(50), default="active")
    checkout_mode = Column(String(32), nullable=True, default="stripe")
    currency = Column(String(10), default="usd", nullable=False)
    unit_amount_minor = Column(Integer, default=0, nullable=False)
    cancel_at_period_end = Column(Boolean, default=False, nullable=False)
    current_period_end = Column(DateTime, nullable=True)
    grace_period_ends_at = Column(DateTime, nullable=True)
    last_event_created = Column(Integer, default=0, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant", back_populates="subscriptions")
    invoices = relationship("Invoice", back_populates="subscription", cascade="all, delete-orphan")

class Invoice(Base):
    __tablename__ = "invoices"

    id = Column(Integer, primary_key=True, index=True)
    subscription_id = Column(Integer, ForeignKey("subscriptions.id", ondelete="CASCADE"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    stripe_invoice_id = Column(String(255), unique=True, nullable=True, index=True)
    receipt_number = Column(String(64), nullable=True, index=True)
    amount_due = Column(Float, nullable=False, default=0.0)
    amount_due_minor = Column(Integer, default=0, nullable=False)
    amount_paid_minor = Column(Integer, default=0, nullable=False)
    currency = Column(String(10), default="usd", nullable=False)
    billing_period_start = Column(DateTime, nullable=True)
    billing_period_end = Column(DateTime, nullable=True)
    status = Column(String(50), default="pending")
    hosted_invoice_url = Column(String(500), nullable=True)
    failure_reason = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    subscription = relationship("Subscription", back_populates="invoices")
    payments = relationship("Payment", back_populates="invoice", cascade="all, delete-orphan")

class Payment(Base):
    __tablename__ = "payments"

    id = Column(Integer, primary_key=True, index=True)
    invoice_id = Column(Integer, ForeignKey("invoices.id", ondelete="CASCADE"), nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    stripe_payment_intent_id = Column(String(255), unique=True, nullable=True, index=True)
    payment_method = Column(String(50), default="stripe")
    status = Column(String(50), default="succeeded")
    amount_minor = Column(Integer, default=0, nullable=False)
    currency = Column(String(10), default="usd", nullable=False)
    transaction_id = Column(String(255), nullable=True)
    failure_message = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    invoice = relationship("Invoice", back_populates="payments")

class MeteredUsage(Base):
    __tablename__ = "metered_usage"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    feature = Column(String(100), nullable=False)
    quantity = Column(Integer, default=0)
    recorded_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="metered_usages")

class RateLimit(Base):
    __tablename__ = "rate_limits"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    endpoint_group = Column(String(100), nullable=False)
    max_requests_per_min = Column(Integer, default=60)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant", back_populates="rate_limits")

class SecurityPolicy(Base):
    __tablename__ = "security_policies"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False)
    enforce_2fa = Column(Boolean, default=False)
    allowed_ip_ranges = Column(Text, nullable=True)
    pii_redaction_rules = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant", back_populates="security_policy")

class AuditLog(Base):
    __tablename__ = "audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    actor_email = Column(String(255), nullable=True)
    action = Column(String(255), nullable=False)
    target_type = Column(String(64), nullable=True, index=True)
    target_id = Column(String(128), nullable=True)
    ip_address = Column(String(50), nullable=True)
    details = Column(JSON, nullable=True)
    timestamp = Column(DateTime, default=utc_now)

    __table_args__ = (
        Index("idx_audit_tenant_ts", "tenant_id", "timestamp"),
        Index("idx_audit_tenant_action", "tenant_id", "action"),
    )

    tenant = relationship("Tenant", back_populates="audit_logs")
    user = relationship("User")


class TenantQuotaOverride(Base):
    """Platform-operator quota overrides for a single tenant (FE-0.1-A-T01)."""
    __tablename__ = "tenant_quota_overrides"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    monthly_query_limit = Column(Integer, nullable=True)
    monthly_voice_minutes_limit = Column(Integer, nullable=True)
    max_databases = Column(Integer, nullable=True)
    reason = Column(Text, nullable=False)
    updated_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class PlatformAuditLog(Base):
    """
    Immutable cross-tenant Superadmin operator audit trail (FE-0.1-A-T01).

    Privacy boundary: stores operator accountability metadata only. It must
    never carry tenant chat messages, SQL result rows, document content, or
    BYOK/OAuth secrets. ``target_tenant_id`` is SET NULL so operator records
    survive tenant purges.
    """
    __tablename__ = "platform_audit_logs"

    id = Column(Integer, primary_key=True, index=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    actor_email = Column(String(255), nullable=True)
    action = Column(String(120), nullable=False, index=True)
    target_tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True)
    target_resource = Column(String(255), nullable=True)
    reason = Column(Text, nullable=False)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class KnowledgeGap(Base):
    """PII-scrubbed, clustered unanswered-question record for the self-improving support loop (FE-0.1-A-T01)."""
    __tablename__ = "knowledge_gaps"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    normalized_hash = Column(String(64), nullable=False)
    scrubbed_question = Column(Text, nullable=False)
    source_channel = Column(String(30), default="dashboard", nullable=False)  # dashboard | widget | voice
    capture_reason = Column(String(40), nullable=False)  # abstained | unsupported | unverified | escalated_to_human
    visibility = Column(String(20), default="internal", nullable=False)  # internal | public
    occurrence_count = Column(Integer, default=1, nullable=False)
    status = Column(String(20), default="open", nullable=False, index=True)  # open | resolved | dismissed
    curated_answer = Column(Text, nullable=True)
    resolved_document_id = Column(Integer, ForeignKey("documents.id", ondelete="SET NULL"), nullable=True)
    resolved_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    last_seen_at = Column(DateTime, default=utc_now)
    resolved_at = Column(DateTime, nullable=True)

    __table_args__ = (
        UniqueConstraint("tenant_id", "normalized_hash", name="uq_knowledge_gaps_tenant_hash"),
    )


class SystemMetric(Base):
    __tablename__ = "system_metrics"

    id = Column(Integer, primary_key=True, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False)
    cpu_usage = Column(Float, default=0.0)
    memory_usage = Column(Float, default=0.0)
    active_connections = Column(Integer, default=0)
    timestamp = Column(DateTime, default=utc_now)

    connection = relationship("DatabaseConnection", back_populates="system_metrics")


class GlossaryTerm(Base):
    """Tenant-scoped business glossary term or approved metric definition."""
    __tablename__ = "glossary_terms"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    term = Column(String(150), nullable=False)
    definition = Column(Text, nullable=False)
    synonyms = Column(JSON, default=list)
    sql_expression = Column(Text, nullable=True)
    status = Column(String(20), default="draft", nullable=False, index=True)
    created_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_by = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        Index("idx_glossary_tenant_status", "tenant_id", "status"),
        Index("idx_glossary_tenant_term", "tenant_id", "term"),
    )

    tenant = relationship("Tenant")
    connection = relationship("DatabaseConnection")
    creator = relationship("User", foreign_keys=[created_by])
    approver = relationship("User", foreign_keys=[approved_by])


class SavedAnalysis(Base):
    """Versioned, tenant-scoped saved analysis definition (NR-4.2-A)."""
    __tablename__ = "saved_analyses"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    title = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    analysis_type = Column(String(50), nullable=False)  # query_template | metric_recipe | dashboard | rag_query
    source_id = Column(Integer, nullable=True, index=True)
    parameters_json = Column(JSON, default=dict)
    version = Column(Integer, default=1, nullable=False)
    visibility = Column(String(20), default="private", nullable=False, index=True)  # private | shared
    shared_with_user_ids_json = Column(JSON, default=list)
    is_archived = Column(Boolean, default=False, nullable=False, index=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        Index("idx_saved_analyses_tenant_owner", "tenant_id", "owner_id"),
        Index("idx_saved_analyses_tenant_vis", "tenant_id", "visibility", "is_archived"),
    )

    tenant = relationship("Tenant")
    owner = relationship("User", foreign_keys=[owner_id])
    schedules = relationship("AnalysisSchedule", back_populates="analysis", cascade="all, delete-orphan")
    runs = relationship("AnalysisRun", back_populates="analysis", cascade="all, delete-orphan")


class AnalysisSchedule(Base):
    """Timezone-aware schedule for a saved analysis (NR-4.2-A)."""
    __tablename__ = "analysis_schedules"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("saved_analyses.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    owner_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    timezone = Column(String(64), default="UTC", nullable=False)
    recurrence = Column(String(20), default="weekly", nullable=False)  # daily | weekly | monthly | cron
    cron_expression = Column(String(100), nullable=True)
    recipients_json = Column(JSON, default=list)  # list of verified tenant user emails
    is_paused = Column(Boolean, default=False, nullable=False, index=True)
    pause_reason = Column(Text, nullable=True)
    next_run_at = Column(DateTime, nullable=True, index=True)
    last_run_at = Column(DateTime, nullable=True)
    retention_days = Column(Integer, default=90, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    analysis = relationship("SavedAnalysis", back_populates="schedules")
    tenant = relationship("Tenant")
    owner = relationship("User", foreign_keys=[owner_id])


class AnalysisRun(Base):
    """Execution record and reproducible snapshot for a saved analysis (NR-4.2-A)."""
    __tablename__ = "analysis_runs"

    id = Column(Integer, primary_key=True, index=True)
    analysis_id = Column(Integer, ForeignKey("saved_analyses.id", ondelete="CASCADE"), nullable=False, index=True)
    schedule_id = Column(Integer, ForeignKey("analysis_schedules.id", ondelete="SET NULL"), nullable=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    run_key = Column(String(200), unique=True, nullable=False, index=True)
    status = Column(String(20), default="pending", nullable=False, index=True)  # pending | running | completed | failed | cancelled
    snapshot_json = Column(JSON, nullable=True)
    failure_reason = Column(Text, nullable=True)
    retry_count = Column(Integer, default=0, nullable=False)
    token_usage = Column(Integer, default=0, nullable=False)
    started_at = Column(DateTime, nullable=True)
    completed_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True, index=True)
    created_at = Column(DateTime, default=utc_now)

    analysis = relationship("SavedAnalysis", back_populates="runs")
    schedule = relationship("AnalysisSchedule")
    tenant = relationship("Tenant")





class MessageFeedback(Base):
    """User feedback on an assistant message with sanitized provenance and triage state (NR-4.2-B)."""
    __tablename__ = "message_feedback"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    message_id = Column(Integer, ForeignKey("messages.id", ondelete="CASCADE"), nullable=False, index=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="CASCADE"), nullable=False, index=True)
    category = Column(String(50), nullable=False, index=True)  # wrong_calculation | wrong_source | missing_answer | unsafe_access | unclear_response
    comment = Column(Text, nullable=True)
    user_correction = Column(Text, nullable=True)
    provenance_json = Column(JSON, nullable=True)
    status = Column(String(30), default="new", nullable=False, index=True)  # new | triaged | accepted | rejected | duplicate | promoted
    assigned_to_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    disposition_notes = Column(Text, nullable=True)
    duplicate_of_feedback_id = Column(Integer, ForeignKey("message_feedback.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    user = relationship("User", foreign_keys=[user_id])
    assigned_to = relationship("User", foreign_keys=[assigned_to_user_id])
    message = relationship("Message")
    conversation = relationship("Conversation")


class EvaluationDataset(Base):
    """Versioned evaluation dataset for regression testing and candidate comparison (NR-4.2-B)."""
    __tablename__ = "evaluation_datasets"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    scope = Column(String(20), default="tenant", nullable=False, index=True)  # tenant | shared
    name = Column(String(200), nullable=False)
    version = Column(String(50), default="v1", nullable=False)
    description = Column(Text, nullable=True)
    is_frozen = Column(Boolean, default=False, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)

    cases = relationship("EvaluationCase", back_populates="dataset", cascade="all, delete-orphan")


class EvaluationCase(Base):
    """Executable regression case promoted from reviewed feedback or authored directly (NR-4.2-B)."""
    __tablename__ = "evaluation_cases"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    source_feedback_id = Column(Integer, ForeignKey("message_feedback.id", ondelete="SET NULL"), nullable=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    is_redacted = Column(Boolean, default=False, nullable=False)
    redacted_query = Column(Text, nullable=False)
    redacted_context = Column(Text, nullable=True)
    expected_answer = Column(Text, nullable=True)
    expected_sql = Column(Text, nullable=True)
    expected_source_ids_json = Column(JSON, nullable=True)
    assertions_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    dataset = relationship("EvaluationDataset", back_populates="cases")


class PromptVersion(Base):
    """Versioned prompt & model configuration with review-gated promotion and rollback (NR-4.2-B)."""
    __tablename__ = "prompt_versions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    name = Column(String(100), nullable=False, index=True)
    version_tag = Column(String(50), nullable=False)
    template_text = Column(Text, nullable=False)
    model_name = Column(String(100), default="gemini-3-flash", nullable=False)
    status = Column(String(30), default="draft", nullable=False, index=True)  # draft | active | archived | rolled_back
    rollback_parent_id = Column(Integer, ForeignKey("prompt_versions.id", ondelete="SET NULL"), nullable=True)
    approved_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    approved_at = Column(DateTime, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class EvaluationRun(Base):
    """Evaluation run comparing a prompt/model candidate against a fixed dataset (NR-4.2-B)."""
    __tablename__ = "evaluation_runs"

    id = Column(Integer, primary_key=True, index=True)
    dataset_id = Column(Integer, ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    prompt_version_id = Column(Integer, ForeignKey("prompt_versions.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=True, index=True)
    candidate_model_name = Column(String(100), nullable=False)
    status = Column(String(20), default="completed", nullable=False, index=True)
    metrics_json = Column(JSON, nullable=True)
    case_results_json = Column(JSON, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    completed_at = Column(DateTime, default=utc_now)


# --- KPI Alerts & Anomaly Investigation (NR-5.1-A) ---

class AlertRule(Base):
    """Alert rule bound to an approved metric/KPI version (NR-5.1-A-T01)."""
    __tablename__ = "alert_rules"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    kpi_id = Column(Integer, ForeignKey("kpi_definitions.id", ondelete="SET NULL"), nullable=True, index=True)
    glossary_term_id = Column(Integer, ForeignKey("glossary_terms.id", ondelete="SET NULL"), nullable=True, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, nullable=True)
    metric_version = Column(Integer, default=1, nullable=False)
    rule_type = Column(String(30), default="threshold", nullable=False)  # threshold | anomaly
    comparison_op = Column(String(10), default="gt", nullable=False)  # gt | gte | lt | lte | eq
    threshold_value = Column(Float, nullable=True)
    anomaly_z_threshold = Column(Float, default=2.5, nullable=False)
    baseline_window_days = Column(Integer, default=28, nullable=False)
    seasonal_period_days = Column(Integer, default=7, nullable=False)
    min_data_points = Column(Integer, default=7, nullable=False)
    filters_json = Column(JSON, nullable=True)
    segment_column = Column(String(120), nullable=True)
    cadence = Column(String(30), default="daily", nullable=False)
    cooldown_minutes = Column(Integer, default=60, nullable=False)
    recipient_user_ids_json = Column(JSON, nullable=True)
    status = Column(String(30), default="preview", nullable=False, index=True)  # preview | active | paused | muted
    muted_until = Column(DateTime, nullable=True)
    last_evaluated_at = Column(DateTime, nullable=True)
    last_triggered_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class AlertEvaluationRun(Base):
    """Evaluation run record for an alert rule (NR-5.1-A-T02, T03, T06)."""
    __tablename__ = "alert_evaluation_runs"

    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    status = Column(String(30), nullable=False, index=True)  # ok | triggered | suppressed | insufficient_data | source_unhealthy
    observed_value = Column(Float, nullable=True)
    baseline_value = Column(Float, nullable=True)
    anomaly_score = Column(Float, nullable=True)
    sample_count = Column(Integer, default=0, nullable=False)
    details_json = Column(JSON, nullable=True)
    error_message = Column(Text, nullable=True)
    evaluated_at = Column(DateTime, default=utc_now)


class AlertEvent(Base):
    """Triggered alert event with deduplication, contributors, and acknowledgement state (NR-5.1-A-T04..T06)."""
    __tablename__ = "alert_events"

    id = Column(Integer, primary_key=True, index=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    run_id = Column(Integer, ForeignKey("alert_evaluation_runs.id", ondelete="SET NULL"), nullable=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    dedup_key = Column(String(160), nullable=False, index=True)
    severity = Column(String(20), default="medium", nullable=False)
    title = Column(String(255), nullable=False)
    summary = Column(Text, nullable=False)
    contributors_json = Column(JSON, nullable=True)
    evidence_json = Column(JSON, nullable=True)
    delivery_status = Column(String(30), default="pending", nullable=False)
    delivered_to_json = Column(JSON, nullable=True)
    status = Column(String(30), default="open", nullable=False, index=True)  # open | acknowledged | muted | resolved
    acknowledged_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class AlertFeedback(Base):
    """False-positive or helpfulness feedback on an alert event (NR-5.1-A-T07)."""
    __tablename__ = "alert_feedback"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(Integer, ForeignKey("alert_events.id", ondelete="CASCADE"), nullable=False, index=True)
    rule_id = Column(Integer, ForeignKey("alert_rules.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    is_false_positive = Column(Boolean, default=False, nullable=False)
    comment = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)


# --- Governed Cross-Table Analysis (NR-5.1-B) ---

class ApprovedJoin(Base):
    """Governed join definition between two tables in a connection (NR-5.1-B-T01, T02)."""
    __tablename__ = "approved_joins"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    schema_id = Column(Integer, ForeignKey("database_schemas.id", ondelete="SET NULL"), nullable=True, index=True)
    source_table = Column(String(255), nullable=False, index=True)
    source_columns = Column(JSON, nullable=False)  # list[str]
    target_table = Column(String(255), nullable=False, index=True)
    target_columns = Column(JSON, nullable=False)  # list[str]
    cardinality = Column(String(30), nullable=False, default="many_to_one")  # many_to_one | one_to_many | one_to_one | many_to_many
    direction = Column(String(20), nullable=False, default="left")  # inner | left
    source_kind = Column(String(30), nullable=False, default="foreign_key")  # foreign_key | inferred | manual
    status = Column(String(30), nullable=False, default="approved", index=True)  # approved | pending_review | rejected
    version = Column(Integer, nullable=False, default=1)
    constraint_name = Column(String(255), nullable=True)
    reviewed_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    reviewed_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        Index("idx_approved_joins_conn_status", "connection_id", "status"),
    )


# --- Schema & Data-Quality Monitoring (NR-5.1-C) ---

class SourceSchemaSnapshot(Base):
    """Point-in-time schema and profile snapshot for a database connection (NR-5.1-C-T01)."""
    __tablename__ = "source_schema_snapshots"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    version = Column(Integer, nullable=False, default=1)
    schema_hash = Column(String(64), nullable=False, index=True)
    tables_json = Column(JSON, nullable=False, default=dict)  # {table_name: {columns: [{name, type, nullable}], fks: [...]}}
    profile_json = Column(JSON, nullable=False, default=dict)  # {table_name: {row_count, null_rates: {col: float}, last_updated_at}}
    collected_at = Column(DateTime, default=utc_now, index=True)

    __table_args__ = (
        Index("idx_snapshots_conn_version", "connection_id", "version"),
    )


class SchemaDriftEvent(Base):
    """Detected schema or data-quality change event between snapshots (NR-5.1-C-T02, T06)."""
    __tablename__ = "schema_drift_events"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    snapshot_id = Column(Integer, ForeignKey("source_schema_snapshots.id", ondelete="CASCADE"), nullable=False, index=True)
    previous_snapshot_id = Column(Integer, ForeignKey("source_schema_snapshots.id", ondelete="SET NULL"), nullable=True)
    event_type = Column(String(50), nullable=False, index=True)  # column_added | column_removed | type_changed | relationship_changed | freshness_gap | null_spike | quality_rule_breach
    severity = Column(String(20), nullable=False, default="info", index=True)  # info | warning | breaking
    target_table = Column(String(255), nullable=False, index=True)
    target_column = Column(String(255), nullable=True)
    summary = Column(Text, nullable=False)
    measurements_json = Column(JSON, nullable=False, default=dict)
    status = Column(String(30), nullable=False, default="open", index=True)  # open | acknowledged | repaired | dismissed
    acknowledged_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    acknowledged_at = Column(DateTime, nullable=True)
    repair_mapping_json = Column(JSON, nullable=True)
    repaired_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    repaired_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now, index=True)


class SourceDependency(Base):
    """Dependency from a metric, governed join, or saved analysis to a source table/column (NR-5.1-C-T03, T04)."""
    __tablename__ = "source_dependencies"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    dependent_type = Column(String(40), nullable=False, index=True)  # metric_definition | governed_join | saved_analysis
    dependent_id = Column(Integer, nullable=False, index=True)
    dependent_name = Column(String(255), nullable=False)
    table_name = Column(String(255), nullable=False, index=True)
    column_name = Column(String(255), nullable=True)
    health_status = Column(String(30), nullable=False, default="healthy", index=True)  # healthy | stale | invalid
    status_reason = Column(Text, nullable=True)
    last_validated_snapshot_id = Column(Integer, ForeignKey("source_schema_snapshots.id", ondelete="SET NULL"), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    __table_args__ = (
        Index("idx_source_deps_conn_table", "connection_id", "table_name"),
    )


class QualityRule(Base):
    """Configurable data-quality rule per connection/table (NR-5.1-C-T02)."""
    __tablename__ = "quality_rules"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    table_name = Column(String(255), nullable=False, index=True)
    column_name = Column(String(255), nullable=True)
    rule_type = Column(String(40), nullable=False)  # max_null_rate | max_freshness_hours | min_row_count
    threshold = Column(Float, nullable=False)
    is_enabled = Column(Boolean, default=True, nullable=False)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)


# --- Enterprise Identity, Provisioning & Audit (NR-5.2-A) ---


class TenantIdentityProvider(Base):
    """Tenant-scoped OIDC identity provider configuration (NR-5.2-A)."""
    __tablename__ = "tenant_identity_providers"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(150), nullable=False)
    slug = Column(String(100), nullable=False, unique=True, index=True)
    provider_type = Column(String(30), default="oidc", nullable=False)
    issuer_url = Column(String(500), nullable=False)
    client_id = Column(String(255), nullable=False)
    encrypted_client_secret = Column(Text, nullable=True)
    authorization_endpoint = Column(String(500), nullable=True)
    token_endpoint = Column(String(500), nullable=True)
    jwks_uri = Column(String(500), nullable=True)
    jwks_static_json = Column(JSON, nullable=True)
    scopes = Column(String(255), default="openid email profile", nullable=False)
    allowed_domains = Column(JSON, default=list, nullable=False)
    group_role_mapping = Column(JSON, default=dict, nullable=False)
    default_role = Column(String(50), default="Viewer", nullable=False)
    enforce_sso = Column(Boolean, default=False, nullable=False)
    is_enabled = Column(Boolean, default=True, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    identity_links = relationship("ExternalIdentityLink", back_populates="provider", cascade="all, delete-orphan")

    @property
    def has_client_secret(self) -> bool:
        return bool(self.encrypted_client_secret)


class ExternalIdentityLink(Base):
    """Strict (provider_id, issuer, subject) binding to a tenant-scoped local user."""
    __tablename__ = "external_identity_links"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider_id = Column(Integer, ForeignKey("tenant_identity_providers.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    issuer = Column(String(500), nullable=False)
    subject = Column(String(255), nullable=False)
    email = Column(String(255), nullable=True)
    last_login_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        UniqueConstraint("provider_id", "issuer", "subject", name="uq_ext_identity_provider_iss_sub"),
        Index("idx_ext_identity_tenant_user", "tenant_id", "user_id"),
    )

    tenant = relationship("Tenant")
    provider = relationship("TenantIdentityProvider", back_populates="identity_links")
    user = relationship("User")


class ScimToken(Base):
    """Tenant-scoped SHA-256 hashed SCIM 2.0 bearer token."""
    __tablename__ = "scim_tokens"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    name = Column(String(150), nullable=False)
    token_prefix = Column(String(32), nullable=False, index=True)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    is_active = Column(Boolean, default=True, nullable=False)
    last_used_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    created_by = relationship("User", foreign_keys=[created_by_user_id])


class TenantRecoveryToken(Base):
    """Single-use, SHA-256 hashed break-glass admin recovery code, issued to an admin in a set of 10."""
    __tablename__ = "tenant_recovery_tokens"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    token_prefix = Column(String(32), nullable=False)
    token_hash = Column(String(128), nullable=False, unique=True, index=True)
    expires_at = Column(DateTime, nullable=False)
    used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    user = relationship("User", foreign_keys=[user_id])
    created_by = relationship("User", foreign_keys=[created_by_user_id])


# --- Reconciled Usage Ledger & Atomic Quota Reservations (NR-3.1-B) ---


class UsageReservation(Base):
    """Atomic pre-execution monthly quota reservation with TTL expiry (NR-3.1-B)."""
    __tablename__ = "usage_reservations"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(128), unique=True, index=True, nullable=False)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    feature = Column(String(64), nullable=False, default="query")
    billing_period = Column(String(16), nullable=False, index=True)
    reserved_units = Column(Integer, nullable=False, default=1)
    status = Column(String(24), nullable=False, default="reserved", index=True)
    expires_at = Column(DateTime, nullable=False, index=True)
    settled_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        Index("idx_usage_res_tenant_period_status", "tenant_id", "billing_period", "status"),
    )

    tenant = relationship("Tenant")
    user = relationship("User", foreign_keys=[user_id])


class UsageLedgerEntry(Base):
    """Idempotent provider-measured and operational usage ledger (NR-3.1-B)."""
    __tablename__ = "usage_ledger_entries"

    id = Column(Integer, primary_key=True, index=True)
    request_id = Column(String(128), nullable=False, index=True)
    attempt_number = Column(Integer, nullable=False, default=1)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True, index=True)
    feature = Column(String(64), nullable=False, default="query")
    billing_period = Column(String(16), nullable=False, index=True)
    provider = Column(String(64), nullable=True)
    model_name = Column(String(128), nullable=True)
    provider_input_tokens = Column(Integer, nullable=True)
    provider_output_tokens = Column(Integer, nullable=True)
    provider_total_tokens = Column(Integer, nullable=True)
    is_estimated = Column(Boolean, nullable=False, default=False)
    billable_units = Column(Integer, nullable=False, default=0)
    operational_cost_usd = Column(Float, nullable=False, default=0.0)
    outcome = Column(String(24), nullable=False, default="completed", index=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    __table_args__ = (
        UniqueConstraint("request_id", "attempt_number", name="uq_usage_ledger_req_attempt"),
        Index("idx_usage_ledger_tenant_period", "tenant_id", "billing_period"),
    )

    tenant = relationship("Tenant")
    user = relationship("User", foreign_keys=[user_id])


# --- Subscriptions, Billing Webhooks & Tenant Budgets (NR-5.2-B) ---


class BillingWebhookEvent(Base):
    """Idempotent Stripe webhook event deduplication log (NR-5.2-B)."""
    __tablename__ = "billing_webhook_events"

    id = Column(Integer, primary_key=True, index=True)
    event_id = Column(String(255), unique=True, index=True, nullable=False)
    event_type = Column(String(100), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True)
    event_created = Column(Integer, nullable=False, default=0)
    status = Column(String(32), nullable=False, default="processed")
    payload_json = Column(JSON, nullable=True)
    processed_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")


class TenantBudgetPolicy(Base):
    """Tenant monthly measured-spend budget policy and hard-limit enforcement action (NR-5.2-B)."""
    __tablename__ = "tenant_budget_policies"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), unique=True, nullable=False, index=True)
    monthly_budget_minor = Column(Integer, nullable=True)
    currency = Column(String(10), default="usd", nullable=False)
    hard_limit_action = Column(String(32), default="alert_only", nullable=False)
    downgrade_provider = Column(String(64), nullable=True)
    downgrade_model = Column(String(128), nullable=True)
    warning_threshold_pct = Column(Integer, default=80, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")


class ConnectorInstallation(Base):
    """Tenant-scoped external SaaS connector installation (FE-3)."""
    __tablename__ = "connector_installations"
    __table_args__ = (
        UniqueConstraint("tenant_id", "provider", "external_account_id", name="uq_connector_tenant_provider_account"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(50), nullable=False, index=True)
    external_account_id = Column(String(255), nullable=False)
    encrypted_credentials = Column(Text, nullable=True)
    encrypted_webhook_secret = Column(Text, nullable=True)
    status = Column(String(32), default="active", nullable=False)
    database_connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True)
    cursor_json = Column(JSON, nullable=True)
    last_sync_at = Column(DateTime(timezone=True), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    tenant = relationship("Tenant")
    database_connection = relationship("DatabaseConnection")


class ConnectorSyncRun(Base):
    """Audit and progress record for each connector sync execution (FE-3)."""
    __tablename__ = "connector_sync_runs"

    id = Column(Integer, primary_key=True, index=True)
    installation_id = Column(Integer, ForeignKey("connector_installations.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    sync_type = Column(String(32), nullable=False)
    status = Column(String(32), default="running", nullable=False)
    records_synced = Column(Integer, default=0, nullable=False)
    error_detail = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    finished_at = Column(DateTime(timezone=True), nullable=True)

    installation = relationship("ConnectorInstallation")
    tenant = relationship("Tenant")


class ConnectorWebhookEvent(Base):
    """Replay-protection deduplication ledger for incoming connector webhooks (FE-3)."""
    __tablename__ = "connector_webhook_events"
    __table_args__ = (
        UniqueConstraint("provider", "external_event_id", name="uq_connector_webhook_provider_event"),
    )

    id = Column(Integer, primary_key=True, index=True)
    provider = Column(String(50), nullable=False, index=True)
    external_event_id = Column(String(255), nullable=False)
    topic = Column(String(128), nullable=False)
    installation_id = Column(Integer, ForeignKey("connector_installations.id", ondelete="SET NULL"), nullable=True, index=True)
    status = Column(String(32), default="processed", nullable=False)
    processed_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    installation = relationship("ConnectorInstallation")


class VoiceConfig(Base):
    """Per-widget-key configuration for Web & Twilio AI voice support (FE-4)."""
    __tablename__ = "voice_configs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    widget_key_id = Column(Integer, ForeignKey("widget_keys.id", ondelete="CASCADE"), nullable=False, unique=True, index=True)
    enabled = Column(Boolean, default=False, nullable=False)
    web_voice_enabled = Column(Boolean, default=True, nullable=False)
    twilio_enabled = Column(Boolean, default=False, nullable=False)
    twilio_phone_number = Column(String(32), nullable=True, index=True)
    forwarding_phone_number = Column(String(32), nullable=True)
    greeting_text = Column(Text, nullable=True)
    voice_name = Column(String(64), default="en-US-AriaNeural", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False)

    tenant = relationship("Tenant")
    widget_key = relationship("WidgetKey")


class VoiceCallSession(Base):
    """Tenant-scoped AI voice call session across Web and Twilio channels (FE-4)."""
    __tablename__ = "voice_call_sessions"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    widget_key_id = Column(Integer, ForeignKey("widget_keys.id", ondelete="SET NULL"), nullable=True, index=True)
    channel = Column(String(16), nullable=False)  # web | twilio | whatsapp | slack | teams
    external_thread_id = Column(String(191), nullable=True)
    provider_engine = Column(String(32), nullable=False)  # gemini_live | cascaded_zero_cost
    external_call_sid = Column(String(128), nullable=True, index=True)
    caller_identifier_masked = Column(String(128), nullable=True)
    status = Column(String(32), default="active", nullable=False)  # active | completed | escalated | failed
    duration_seconds = Column(Integer, default=0, nullable=False)
    summary_text = Column(Text, nullable=True)
    started_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    ended_at = Column(DateTime(timezone=True), nullable=True)

    tenant = relationship("Tenant")
    widget_key = relationship("WidgetKey")
    turns = relationship("VoiceCallTurn", back_populates="session", cascade="all, delete-orphan")


class VoiceCallTurn(Base):
    """PII-masked turn transcript and grounding/tool metadata for a voice session (FE-4)."""
    __tablename__ = "voice_call_turns"

    id = Column(Integer, primary_key=True, index=True)
    session_id = Column(Integer, ForeignKey("voice_call_sessions.id", ondelete="CASCADE"), nullable=False, index=True)
    role = Column(String(16), nullable=False)  # user | assistant | tool
    transcript_masked = Column(Text, nullable=False)
    citations_json = Column(JSON, nullable=True)
    tool_calls_json = Column(JSON, nullable=True)
    grounding_status = Column(String(32), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    session = relationship("VoiceCallSession", back_populates="turns")


class SupportEscalation(Base):
    """Human handoff escalation ticket from voice or widget support (FE-4)."""
    __tablename__ = "support_escalations"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    voice_session_id = Column(Integer, ForeignKey("voice_call_sessions.id", ondelete="SET NULL"), nullable=True, index=True)
    widget_session_id = Column(String(128), nullable=True, index=True)
    channel = Column(String(16), nullable=False)  # web | twilio | whatsapp | slack | teams
    external_thread_id = Column(String(191), nullable=True)
    status = Column(String(32), default="open", nullable=False)  # open | in_progress | resolved
    summary_text = Column(Text, nullable=False)
    assigned_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)
    resolved_at = Column(DateTime(timezone=True), nullable=True)

    tenant = relationship("Tenant")
    voice_session = relationship("VoiceCallSession")
    assigned_user = relationship("User")
    messages = relationship("SupportEscalationMessage", back_populates="escalation", cascade="all, delete-orphan")


class SupportEscalationMessage(Base):
    """DB-backed takeover chat message for short-poll widget & dashboard inbox (FE-4)."""
    __tablename__ = "support_escalation_messages"

    id = Column(Integer, primary_key=True, index=True)
    escalation_id = Column(Integer, ForeignKey("support_escalations.id", ondelete="CASCADE"), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    sender_role = Column(String(16), nullable=False)  # agent | visitor | system
    sender_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    content_masked = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utc_now, nullable=False)

    escalation = relationship("SupportEscalation", back_populates="messages")
    tenant = relationship("Tenant")
    sender_user = relationship("User")


# --- SI-1: OAuth MCP Server/Client & BYOK Evaluation Matrix (033) ---

class McpAccessToken(Base):
    """Scoped hashed mcp_live_... access token & single-use PKCE auth code (SI-1.1-A)."""
    __tablename__ = "mcp_access_tokens"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    token_prefix = Column(String(24), nullable=False)
    token_hash = Column(String(64), nullable=False, unique=True, index=True)
    scopes_json = Column(JSON, nullable=False, default=list)
    code_challenge = Column(String(128), nullable=True)
    code_challenge_method = Column(String(16), nullable=True)
    code_used_at = Column(DateTime, nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    revoked_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    user = relationship("User")


class McpExternalServer(Base):
    """Tenant-approved external read-only MCP tool server (SI-1.1-B)."""
    __tablename__ = "mcp_external_servers"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(120), nullable=False)
    endpoint_url = Column(String(500), nullable=False)
    auth_header_encrypted = Column(Text, nullable=True)
    enabled = Column(Boolean, default=True, nullable=False)
    allowed_tools_json = Column(JSON, nullable=True)
    timeout_seconds = Column(Integer, default=10, nullable=False)
    last_health_check_at = Column(DateTime, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    created_by = relationship("User")


class EvaluationMatrixRun(Base):
    """Grouped multi-model BYOK evaluation matrix run (SI-1.2-A)."""
    __tablename__ = "evaluation_matrix_runs"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    dataset_id = Column(Integer, ForeignKey("evaluation_datasets.id", ondelete="CASCADE"), nullable=False, index=True)
    prompt_version_id = Column(Integer, ForeignKey("prompt_versions.id", ondelete="CASCADE"), nullable=False)
    name = Column(String(160), nullable=False)
    status = Column(String(24), default="queued", nullable=False, index=True)
    baseline_run_id = Column(Integer, ForeignKey("evaluation_runs.id", ondelete="SET NULL"), nullable=True)
    candidates_json = Column(JSON, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    completed_at = Column(DateTime, nullable=True)

    tenant = relationship("Tenant")
    dataset = relationship("EvaluationDataset")
    prompt_version = relationship("PromptVersion")
    baseline_run = relationship("EvaluationRun")


class RowAccessPolicy(Base):
    """Intra-tenant Row-Level Security predicate definition per database table (SI-2.2-A)."""
    __tablename__ = "row_access_policies"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    database_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    table_name = Column(String(255), nullable=False, index=True)
    column_name = Column(String(255), nullable=False)
    attribute_key = Column(String(128), nullable=False)
    operator = Column(String(16), nullable=False, default="in", server_default="in")  # eq | in
    bypass_roles_json = Column(JSON, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    database = relationship("DatabaseConnection")
    created_by = relationship("User")


class ColumnAccessPolicy(Base):
    """Intra-tenant Column-Level Security rule (deny or mask) per database table column (SI-2.2-A)."""
    __tablename__ = "column_access_policies"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    database_id = Column(Integer, ForeignKey("database_connections.id", ondelete="CASCADE"), nullable=False, index=True)
    table_name = Column(String(255), nullable=False, index=True)
    column_name = Column(String(255), nullable=False)
    allowed_roles_json = Column(JSON, nullable=True)
    action = Column(String(16), nullable=False, default="deny", server_default="deny")  # deny | mask
    enabled = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    database = relationship("DatabaseConnection")
    created_by = relationship("User")


class ActionPolicy(Base):
    """Per-tenant governed action policy rules (SI-3.1-A-T01)."""
    __tablename__ = "action_policies"
    __table_args__ = (
        UniqueConstraint("tenant_id", "action_name", name="uq_action_policies_tenant_action"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    action_name = Column(String(128), nullable=False, index=True)
    provider = Column(String(64), nullable=False)
    mode = Column(String(32), nullable=False, default="require_human_approval", server_default="require_human_approval")
    max_auto_amount = Column(Float, nullable=True)
    min_confidence = Column(Float, nullable=True)
    allowed_channels_json = Column(JSON, nullable=True)
    webhook_url = Column(String(1024), nullable=True)
    encrypted_webhook_secret = Column(Text, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    created_by = relationship("User")


class ActionExecutionLedger(Base):
    """Idempotency deduplication and outcome ledger for governed write actions (SI-3.1-A-T01)."""
    __tablename__ = "action_execution_ledger"
    __table_args__ = (
        UniqueConstraint("tenant_id", "idempotency_key", name="uq_action_ledger_tenant_idem_key"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    installation_id = Column(Integer, ForeignKey("connector_installations.id", ondelete="SET NULL"), nullable=True, index=True)
    idempotency_key = Column(String(255), nullable=False)
    action_name = Column(String(128), nullable=False, index=True)
    provider = Column(String(64), nullable=False)
    payload_hash = Column(String(64), nullable=False)
    status = Column(String(32), nullable=False, index=True)  # pending_approval | executed | failed | rejected | denied
    external_reference = Column(String(255), nullable=True)
    result_json = Column(JSON, nullable=True)
    channel = Column(String(32), nullable=True)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    escalation_id = Column(Integer, ForeignKey("support_escalations.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    installation = relationship("ConnectorInstallation")
    actor = relationship("User")
    conversation = relationship("Conversation")
    escalation = relationship("SupportEscalation")


class ActionApprovalRequest(Base):
    """Human-in-the-loop approval queue entry for policy-paused actions (SI-3.1-A-T01)."""
    __tablename__ = "action_approval_requests"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    ledger_id = Column(Integer, ForeignKey("action_execution_ledger.id", ondelete="CASCADE"), nullable=False, index=True)
    installation_id = Column(Integer, ForeignKey("connector_installations.id", ondelete="SET NULL"), nullable=True, index=True)
    action_name = Column(String(128), nullable=False)
    provider = Column(String(64), nullable=False)
    arguments_json = Column(JSON, nullable=False)
    amount_usd = Column(Float, nullable=True)
    confidence_score = Column(Float, nullable=True)
    channel = Column(String(32), nullable=True)
    transcript_excerpt = Column(Text, nullable=True)
    conversation_id = Column(Integer, ForeignKey("conversations.id", ondelete="SET NULL"), nullable=True)
    escalation_id = Column(Integer, ForeignKey("support_escalations.id", ondelete="SET NULL"), nullable=True)
    status = Column(String(32), nullable=False, default="pending", server_default="pending", index=True)  # pending | approved | rejected | expired
    approver_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    decision_reason = Column(Text, nullable=True)
    expires_at = Column(DateTime, nullable=True)
    decided_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    ledger = relationship("ActionExecutionLedger")
    installation = relationship("ConnectorInstallation")
    approver = relationship("User")
    conversation = relationship("Conversation")
    escalation = relationship("SupportEscalation")


class ChannelInstallation(Base):
    """Per-tenant workplace/messaging channel installation (SI-4.1-A-T01)."""
    __tablename__ = "channel_installations"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "workspace_id",
            name="uq_channel_installations_tenant_provider_ws",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(32), nullable=False, index=True)  # slack | teams | whatsapp
    display_name = Column(String(128), nullable=True)
    workspace_id = Column(String(128), nullable=True, index=True)
    bot_app_id = Column(String(128), nullable=True)
    encrypted_bot_token = Column(Text, nullable=True)
    encrypted_signing_secret = Column(Text, nullable=True)
    verify_token = Column(String(255), nullable=True)
    default_channel_id = Column(String(128), nullable=True)
    default_widget_key_id = Column(Integer, ForeignKey("widget_keys.id", ondelete="SET NULL"), nullable=True)
    service_url = Column(String(512), nullable=True)
    config_json = Column(JSON, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    default_widget_key = relationship("WidgetKey")
    created_by = relationship("User")


class ChannelUserBinding(Base):
    """Maps an external Slack/Teams/WhatsApp user ID to an internal User for RBAC/RLS parity (SI-4.1-A-T01)."""
    __tablename__ = "channel_user_bindings"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "external_user_id",
            name="uq_channel_user_bindings_tenant_provider_ext",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    installation_id = Column(
        Integer,
        ForeignKey("channel_installations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    provider = Column(String(32), nullable=False)
    external_user_id = Column(String(128), nullable=False, index=True)
    external_email = Column(String(255), nullable=True)
    user_id = Column(Integer, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    verified_via = Column(String(32), nullable=False, default="admin", server_default="admin")  # admin | verified_email | oauth
    is_active = Column(Boolean, nullable=False, default=True, server_default="1")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    installation = relationship("ChannelInstallation")
    user = relationship("User")


class ChannelWebhookEvent(Base):
    """Restart-safe deduplication ledger for channel webhook events/messages (SI-4.1-A-T01)."""
    __tablename__ = "channel_webhook_events"
    __table_args__ = (
        UniqueConstraint(
            "tenant_id",
            "provider",
            "external_event_id",
            name="uq_channel_webhook_events_dedup",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)
    external_event_id = Column(String(191), nullable=False)
    status = Column(String(32), nullable=False, default="processed", server_default="processed")
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")


# ==========================================
# SI-5.1-A-T01: Live Knowledge Sync & Source ACL Mirroring
# ==========================================

class KnowledgeSourceConnection(Base):
    """Per-tenant external knowledge source connection for zero-upload RAG sync (SI-5.1-A-T01)."""
    __tablename__ = "knowledge_source_connections"
    __table_args__ = (
        Index("ix_knowledge_source_connections_tenant_provider", "tenant_id", "provider"),
    )

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    provider = Column(String(32), nullable=False)  # google_drive | sharepoint | notion | confluence | s3
    display_name = Column(String(128), nullable=False)
    external_workspace_id = Column(String(255), nullable=True)
    encrypted_credentials_json = Column(Text, nullable=True)
    config_json = Column(JSON, nullable=True)
    delta_cursor = Column(JSON, nullable=True)
    sync_status = Column(String(32), nullable=False, default="idle", server_default="idle")  # idle | syncing | error | paused
    last_synced_at = Column(DateTime, nullable=True)
    last_error = Column(Text, nullable=True)
    documents_synced_count = Column(Integer, nullable=False, default=0, server_default="0")
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    created_by = relationship("User")


# ==========================================
# SI-6.1-A-T01: Embeddable BI SDK & Open Semantic Package Audit
# ==========================================

class EmbedAnalyticsKey(Base):
    """Per-tenant B2B2C embed analytics key (ek_live_...) bound to origins & required RLS claims (SI-6.1-A-T01)."""
    __tablename__ = "embed_analytics_keys"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    name = Column(String(128), nullable=False)
    key_prefix = Column(String(24), nullable=False)
    key_hash = Column(String(128), nullable=False, unique=True, index=True)
    allowed_origins_json = Column(JSON, nullable=False, default=list)
    database_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True)
    allowed_dashboard_ids_json = Column(JSON, nullable=True)
    required_rls_claims_json = Column(JSON, nullable=False, default=list)
    appearance_json = Column(JSON, nullable=True)
    enabled = Column(Boolean, nullable=False, default=True, server_default="1")
    rate_limit_per_min = Column(Integer, nullable=False, default=60, server_default="60")
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    last_used_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    tenant = relationship("Tenant")
    database = relationship("DatabaseConnection")
    created_by = relationship("User")


class SemanticPackageExport(Base):
    """Audit record for Open Semantic YAML (osi_v1) exports and imports (SI-6.1-A-T01)."""
    __tablename__ = "semantic_package_exports"

    id = Column(Integer, primary_key=True, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="CASCADE"), nullable=False, index=True)
    direction = Column(String(16), nullable=False)  # export | import
    format = Column(String(32), nullable=False, default="osi_v1", server_default="osi_v1")
    connection_id = Column(Integer, ForeignKey("database_connections.id", ondelete="SET NULL"), nullable=True)
    term_count = Column(Integer, nullable=False, default=0, server_default="0")
    join_count = Column(Integer, nullable=False, default=0, server_default="0")
    sha256_digest = Column(String(64), nullable=False)
    actor_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now)

    tenant = relationship("Tenant")
    actor = relationship("User")


class PlatformAnnouncement(Base):
    """Global platform announcement / maintenance banner managed by superadmins."""
    __tablename__ = "platform_announcements"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(160), nullable=False)
    message = Column(Text, nullable=False)
    severity = Column(String(24), nullable=False, default="info", server_default="info")  # info | warning | maintenance
    is_active = Column(Boolean, nullable=False, default=True, server_default="1", index=True)
    starts_at = Column(DateTime, nullable=True)
    ends_at = Column(DateTime, nullable=True)
    created_by_user_id = Column(Integer, ForeignKey("users.id", ondelete="SET NULL"), nullable=True)
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    created_by = relationship("User")


class MarketingTelemetryEvent(Base):
    """Cookie-free append-only first-party marketing event ledger (GR-1.1-A-T01)."""
    __tablename__ = "marketing_telemetry_events"
    __table_args__ = (
        Index("ix_marketing_telemetry_created_event", "created_at", "event_type"),
    )

    id = Column(Integer, primary_key=True, index=True)
    event_type = Column(String(32), nullable=False)  # pageview | tool_run | cta_click | signup_completed
    path = Column(String(255), nullable=False)
    utm_source = Column(String(120), nullable=True)
    utm_medium = Column(String(120), nullable=True)
    utm_campaign = Column(String(160), nullable=True)
    utm_content = Column(String(160), nullable=True)
    utm_term = Column(String(160), nullable=True)
    referrer_host = Column(String(255), nullable=True)
    visitor_day_hash = Column(String(64), nullable=False, index=True)
    tenant_id = Column(Integer, ForeignKey("tenants.id", ondelete="SET NULL"), nullable=True, index=True)
    metadata_json = Column(JSON, nullable=True)
    created_at = Column(DateTime, default=utc_now, nullable=False)

    tenant = relationship("Tenant")

