import json
import os
from enum import Enum
import re
from pydantic import BaseModel, EmailStr, model_validator, field_validator, Field, ConfigDict
from typing import Optional, List, Any, Dict, Literal, Union
from datetime import datetime
from urllib.parse import urlparse, unquote

def _sanitize_and_validate_origin(origin_val: str) -> str:
    if not isinstance(origin_val, str):
        raise ValueError("Origin must be a string")
    origin_str = origin_val
    if origin_str == "*":
        raise ValueError("Wildcard origins ('*') are strictly disallowed for widget security")

    # Strictly disallow characters that could inject into CSP or HTTP headers (both literal and percent-encoded) (SEC-07)
    decoded_origin = unquote(origin_str)
    for forbidden_char in [";", ",", "\n", "\r", '"', "'", "*"]:
        if forbidden_char in origin_str or forbidden_char in decoded_origin:
            raise ValueError(f"Origin '{origin_str}' contains forbidden character '{forbidden_char}' (preventing header injection)")

    if origin_str != origin_str.strip() or any(c.isspace() for c in origin_str):
        raise ValueError(f"Origin '{origin_str}' cannot contain whitespace")

    if not (origin_str.lower().startswith("http://") or origin_str.lower().startswith("https://")):
        raise ValueError(f"Origin '{origin_str}' must start with http:// or https://")

    parsed = urlparse(origin_str)
    if not parsed.scheme or parsed.scheme.lower() not in ("http", "https"):
        raise ValueError(f"Origin '{origin_str}' must have a valid scheme (http or https)")
    if not parsed.netloc:
        raise ValueError(f"Origin '{origin_str}' has invalid hostname structure")
    if "@" in parsed.netloc:
        raise ValueError(f"Origin '{origin_str}' must not contain user credentials ('@')")
    if parsed.path and parsed.path != "/":
        raise ValueError(f"Origin '{origin_str}' must not include path segments ('{parsed.path}'). Specify only scheme, host, and optional port.")
    if parsed.query or parsed.params or parsed.fragment:
        raise ValueError(f"Origin '{origin_str}' must not include query parameters or fragments")

    if ":" in parsed.netloc:
        host, port_str = parsed.netloc.split(":", 1)
        try:
            port = int(port_str)
            if port < 1 or port > 65535:
                raise ValueError()
        except Exception:
            raise ValueError(f"Invalid port in origin '{origin_str}'")
        return f"{parsed.scheme.lower()}://{host.lower()}:{port}"

    return f"{parsed.scheme.lower()}://{parsed.netloc.lower()}"

def validate_origin_item(origin: Any) -> str:
    if not isinstance(origin, str):
        raise ValueError("Origin must be a string")
    return _sanitize_and_validate_origin(origin)

class TenantBase(BaseModel):
    name: str
    website: Optional[str] = None
    industry: Optional[str] = None
    address: Optional[str] = None

class TenantResponse(TenantBase):
    id: int

    class Config:
        from_attributes = True

class TenantUpdate(BaseModel):
    website: Optional[str] = None
    industry: Optional[str] = None
    address: Optional[str] = None

class UserBase(BaseModel):
    email: EmailStr
    full_name: Optional[str] = None
    avatar_url: Optional[str] = None
    phone: Optional[str] = None

class UserProfileUpdate(BaseModel):
    full_name: Optional[str] = None
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    avatar_url: Optional[str] = None

class SignupAttributionIn(BaseModel):
    utm_source: Optional[str] = Field(default=None, max_length=120)
    utm_medium: Optional[str] = Field(default=None, max_length=120)
    utm_campaign: Optional[str] = Field(default=None, max_length=160)
    utm_content: Optional[str] = Field(default=None, max_length=160)
    utm_term: Optional[str] = Field(default=None, max_length=160)
    referrer_host: Optional[str] = Field(default=None, max_length=255)
    landing_path: Optional[str] = Field(default=None, max_length=255)


class PublicTelemetryEventIn(BaseModel):
    event_type: Literal["pageview", "tool_run", "cta_click"]
    path: str = Field(..., min_length=1, max_length=512)
    utm_source: Optional[str] = Field(default=None, max_length=120)
    utm_medium: Optional[str] = Field(default=None, max_length=120)
    utm_campaign: Optional[str] = Field(default=None, max_length=160)
    utm_content: Optional[str] = Field(default=None, max_length=160)
    utm_term: Optional[str] = Field(default=None, max_length=160)
    referrer: Optional[str] = Field(default=None, max_length=1024)
    metadata: Optional[Dict[str, Union[str, int, float, bool]]] = None


class UserCreate(UserBase):
    password: str
    company_name: Optional[str] = None
    invite_token: Optional[str] = None
    attribution: Optional[SignupAttributionIn] = None


from auth import CANONICAL_PLATFORM_ROLES, CANONICAL_TENANT_ROLES

# Canonical platform & tenant assignable roles. Keep in sync with
# CANONICAL_PLATFORM_ROLES / CANONICAL_TENANT_ROLES in backend/auth.py
# and src/app/utils/permissions.ts.
PLATFORM_ASSIGNABLE_ROLES = CANONICAL_PLATFORM_ROLES
TENANT_ASSIGNABLE_ROLES = CANONICAL_TENANT_ROLES

class InviteCreate(BaseModel):
    email: EmailStr
    role: str = "Viewer"
    database_ids: Optional[list[int]] = None

    @field_validator("role", mode="before")
    @classmethod
    def validate_role(cls, v):
        if not v:
            return "Viewer"
        valid_roles = set(TENANT_ASSIGNABLE_ROLES)
        if v == "Team Member":
            return "Viewer"
        if v not in valid_roles:
            raise ValueError(f"Invalid role '{v}'. Allowed roles: {sorted(list(valid_roles))}")
        return v

class TenantMemberUpdate(BaseModel):
    role: Optional[str] = None
    database_ids: Optional[list[int]] = None
    is_active: Optional[bool] = None

    @field_validator("role", mode="before")
    @classmethod
    def validate_role(cls, v):
        if v is not None:
            valid_roles = set(TENANT_ASSIGNABLE_ROLES)
            if v == "Team Member":
                return "Viewer"
            if v not in valid_roles:
                raise ValueError(f"Invalid role '{v}'. Allowed roles: {sorted(list(valid_roles))}")
        return v

class InviteResponse(BaseModel):
    invite_link: str
    email: EmailStr
    email_sent: bool = False

class UserLogin(BaseModel):
    email: EmailStr
    password: str

class UserChangePassword(BaseModel):
    current_password: str
    new_password: str

PlatformRole = Literal["superadmin", "support"]


class WalkthroughStateUpdate(BaseModel):
    completed: bool = True


class UserResponse(UserBase):
    id: int
    role: str
    is_platform_admin: bool = False
    platform_role: Optional[PlatformRole] = None
    token_version: int = 1
    is_active: bool
    is_verified: bool
    tenant_id: Optional[int] = None
    scim_external_id: Optional[str] = None
    walkthrough_completed_at: Optional[datetime] = None

    @model_validator(mode="after")
    def _derive_legacy_platform_role(self) -> "UserResponse":
        if self.platform_role is None and self.is_platform_admin:
            self.platform_role = "superadmin"
        return self

    class Config:
        from_attributes = True

class Token(BaseModel):
    access_token: str
    token_type: str
    user: UserResponse

class DatabaseConnectionBase(BaseModel):
    name: Optional[str] = None
    db_name: Optional[str] = None
    db_type: str
    host: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    database: Optional[str] = None
    connection_string: Optional[str] = None
    description: Optional[str] = None
    max_bytes_scanned: Optional[int] = Field(default=None, ge=0)

class DatabaseConnectionCreate(DatabaseConnectionBase):
    password: Optional[str] = None
    warehouse_auth: Optional[Dict[str, Any]] = None

class DatabaseConnectionTest(BaseModel):
    db_type: str
    host: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None
    connection_string: Optional[str] = None
    database: Optional[str] = None

class DatabaseConnectionTestResponse(BaseModel):
    success: bool
    message: str
    db_schema: Optional[Dict[str, Any]] = Field(default=None, alias="schema")

    class Config:
        populate_by_name = True

class AIConnectRequest(BaseModel):
    input_text: str
    db_name: Optional[str] = "Auto-Connected DB"

def _redact_sqlite_url(url: str) -> str:
    """Redacts directory prefixes from sqlite:/// URLs across OS formats while preserving :memory:."""
    match = re.match(r"^(sqlite(?:\+[^:]+)?:///)(.*)$", url, re.IGNORECASE)
    if not match:
        return url
    prefix, rest = match.group(1), match.group(2)
    path_part, sep, query = rest.partition("?")
    if path_part.strip().lower() == ":memory:":
        return url
    normalized = re.sub(r"^[A-Za-z]:", "", path_part.replace("\\", "/")).rstrip("/")
    if "/" not in normalized:
        return (
            f"{prefix}{normalized}{sep}{query}"
            if normalized
            else (f"{prefix}.../{sep}{query}" if sep else f"{prefix}...")
        )
    basename = normalized.rsplit("/", 1)[-1]
    if not basename:
        return f"{prefix}.../{sep}{query}" if sep else f"{prefix}..."
    return f"{prefix}.../{basename}{sep}{query}"


class DatabaseConnectionResponse(DatabaseConnectionBase):
    id: int
    status: str
    tables_metadata: Optional[Any] = None
    created_at: Optional[datetime] = None
    password: Optional[str] = None
    
    @model_validator(mode="after")
    def redact_credentials(self):
        # Scrub stored passwords completely
        self.password = None
        if self.connection_string:
            from services.crypto_service import redact_connection_url, decrypt_secret
            raw_url = decrypt_secret(self.connection_string) if str(self.connection_string).startswith("v1:") else self.connection_string
            self.connection_string = _redact_sqlite_url(redact_connection_url(raw_url))
        return self

    class Config:
        from_attributes = True

class ConnectionUpdate(BaseModel):
    name: Optional[str] = None
    db_name: Optional[str] = None
    host: Optional[str] = None
    port: Optional[int] = None
    username: Optional[str] = None
    password: Optional[str] = None
    connection_string: Optional[str] = None
    database: Optional[str] = None
    description: Optional[str] = None
    max_bytes_scanned: Optional[int] = Field(default=None, ge=0)
    warehouse_auth: Optional[Dict[str, Any]] = None

class TablePreviewRequest(BaseModel):
    table_name: Optional[str] = None
    table: Optional[str] = None
    limit: Optional[int] = Field(50, ge=1, le=500)
    filter: Optional[Dict[str, Any]] = None

class DBQueryRequest(BaseModel):
    query: str

class AIQueryRequest(BaseModel):
    question: str
    table_name: str

class TemplateAnalysisRequest(BaseModel):
    dataset_id: Any
    template_type: str

class TemplateAnalysisResponse(BaseModel):
    mapping: Dict[str, Any]
    column_info: List[Dict[str, Any]]
    processing_summary: Dict[str, Any]

class UserDatabaseAccessResponse(BaseModel):
    id: int
    user_id: int
    database_id: int

    class Config:
        from_attributes = True

class WidgetKeyCreate(BaseModel):
    name: str = "Default Widget Key"
    allowed_origins: List[str]
    monthly_message_cap: Optional[int] = 1000
    allow_sql: Optional[bool] = False
    allow_connector_tools: Optional[bool] = False
    allowed_database_ids: Optional[List[int]] = []
    allowed_tables: Optional[List[str]] = []

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, v: List[str]) -> List[str]:
        if not v:
            raise ValueError("allowed_origins cannot be empty")
        return [validate_origin_item(o) for o in v]

class WidgetKeyUpdate(BaseModel):
    name: Optional[str] = None
    allowed_origins: Optional[List[str]] = None
    enabled: Optional[bool] = None
    monthly_message_cap: Optional[int] = None
    allow_sql: Optional[bool] = None
    allow_connector_tools: Optional[bool] = None
    allowed_database_ids: Optional[List[int]] = None
    allowed_tables: Optional[List[str]] = None

    @field_validator("allowed_origins")
    @classmethod
    def validate_allowed_origins(cls, v: Optional[List[str]]) -> Optional[List[str]]:
        if v is None:
            return v
        if len(v) == 0:
            raise ValueError("allowed_origins cannot be empty if specified")
        return [validate_origin_item(o) for o in v]

class WidgetKeyResponse(BaseModel):
    id: int
    tenant_id: int
    public_key: str
    name: str
    allowed_origins: List[str]
    enabled: bool
    monthly_message_cap: int
    allow_sql: bool
    allow_connector_tools: bool = False
    allowed_database_ids: Optional[List[int]] = None
    allowed_tables: Optional[List[str]] = None
    previous_key: Optional[str] = None
    previous_key_expires_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None
    # Only a flag: the widget's own look is read through /widget/{id}/appearance.
    uses_own_look: bool = False

    class Config:
        from_attributes = True

class WidgetKeyRotateResponse(BaseModel):
    id: int
    new_key: str
    previous_key: Optional[str] = None
    previous_key_expires_at: Optional[datetime] = None
    message: str

class WidgetKeyDocumentAssignRequest(BaseModel):
    document_ids: Optional[List[int]] = None
    document_id: Optional[int] = None

class WidgetKeyDocumentResponse(BaseModel):
    widget_key_id: int
    published_document_ids: List[int]

class WidgetSessionRequest(BaseModel):
    public_key: str
    conversation_id: Optional[int] = None
    visitor_id: Optional[str] = None
    continuity_token: Optional[str] = None

class WidgetSessionResponse(BaseModel):
    session_token: str
    token: Optional[str] = None
    expires_in: int
    tenant_id: int
    conversation_id: int
    visitor_id: Optional[str] = None
    continuity_token: Optional[str] = None

    @model_validator(mode="before")
    @classmethod
    def populate_token(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "token" not in data and "session_token" in data:
                data["token"] = data["session_token"]
        return data

# ---------------------------------------------------------------------------
# Widget appearance (stored in chatbot_configs.appearance_json, served publicly)
# Every value is bounded: the public widget renders it on customer websites.
# Mirrors src/widget/appearance.ts (normalizeAppearance); keep the bounds in step.
# ---------------------------------------------------------------------------

WIDGET_GOOGLE_FONTS = (
    "Inter", "Roboto", "Open Sans", "Lato", "Montserrat", "Poppins", "Nunito",
    "Source Sans 3", "Raleway", "Work Sans", "DM Sans", "Manrope", "Plus Jakarta Sans",
    "Outfit", "Rubik", "Merriweather", "Playfair Display", "Lora", "IBM Plex Sans",
    "Space Grotesk",
)
WIDGET_SYSTEM_FONTS = ("system-sans", "system-serif", "system-mono")
_HEX_COLOR_RE = re.compile(r"^#[0-9a-fA-F]{6}$")
_SITE_FONT_RE = re.compile(r"^[A-Za-z0-9 \-]{1,40}$")
WIDGET_ASSET_ID_RE = re.compile(r"^[0-9a-f]{32}\.(png|jpg|webp|gif)$")
_WIDGET_ASSET_PATH_RE = re.compile(r"^/api/widget/assets/[0-9a-f]{32}\.(png|jpg|webp|gif)$")


def _validate_widget_image_url(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    url = value.strip()
    if not url:
        return None
    if len(url) > 500:
        raise ValueError("Image URL must be at most 500 characters")
    if _WIDGET_ASSET_PATH_RE.match(url):
        return url
    parsed = urlparse(url)
    allowed_schemes = {"https"}
    if os.getenv("ENVIRONMENT", "development").strip().lower() != "production":
        allowed_schemes.add("http")  # local demo sites; mixed content is blocked by browsers anyway
    if parsed.scheme.lower() not in allowed_schemes or not parsed.netloc:
        raise ValueError("Image URL must be an https:// URL or an uploaded asset")
    if parsed.username or parsed.password:
        raise ValueError("Image URL must not contain credentials")
    if any(ch in url for ch in ('"', "'", "<", ">", "\\", " ", "(", ")")):
        raise ValueError("Image URL contains characters that are not allowed")
    return url


class _AppearanceModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class WidgetAppearanceColors(_AppearanceModel):
    primary: str = "#3b82f6"
    header_bg: str = "#3b82f6"
    header_text: str = "#ffffff"
    background: str = "#ffffff"
    bot_bubble: str = "#f3f4f6"
    bot_text: str = "#111827"
    user_bubble: str = "#3b82f6"
    user_text: str = "#ffffff"
    input_bg: str = "#ffffff"
    border: str = "#e5e7eb"
    launcher_bg: str = "#3b82f6"
    launcher_icon: str = "#ffffff"

    @field_validator("*")
    @classmethod
    def _hex(cls, v: str) -> str:
        if not isinstance(v, str) or not _HEX_COLOR_RE.match(v.strip()):
            raise ValueError("Colors must be 6-digit hex values like #3b82f6")
        return v.strip().lower()


class WidgetAppearanceTypography(_AppearanceModel):
    font: str = "system-sans"
    base_size: int = Field(14, ge=13, le=17)
    heading_weight: int = Field(650, ge=500, le=800)

    @field_validator("font")
    @classmethod
    def _font(cls, v: str) -> str:
        v = (v or "").strip()
        if v in WIDGET_SYSTEM_FONTS:
            return v
        if v.startswith("google:") and v[len("google:"):] in WIDGET_GOOGLE_FONTS:
            return v
        if v.startswith("site:") and _SITE_FONT_RE.match(v[len("site:"):]):
            return v
        raise ValueError("Unsupported font")


class WidgetAppearanceShape(_AppearanceModel):
    panel_radius: int = Field(22, ge=0, le=28)
    bubble_radius: int = Field(16, ge=0, le=24)
    panel_width: int = Field(384, ge=320, le=480)
    panel_height: int = Field(600, ge=480, le=720)
    position: Literal["bottom-right", "bottom-left"] = "bottom-right"
    offset_x: int = Field(24, ge=8, le=48)
    offset_y: int = Field(24, ge=8, le=48)
    launcher_shape: Literal["circle", "rounded", "square", "pill"] = "circle"
    launcher_size: int = Field(58, ge=48, le=72)
    launcher_icon: Literal["chat", "sparkle", "help", "headset", "logo"] = "chat"
    launcher_label: str = Field("Chat with us", max_length=24)
    header_style: Literal["solid", "gradient", "minimal"] = "gradient"
    density: Literal["compact", "comfortable"] = "comfortable"
    shadow: Literal["none", "soft", "strong"] = "soft"
    panel_style: Literal["solid", "glass"] = "solid"


class WidgetAppearanceAvatar(_AppearanceModel):
    kind: Literal["initials", "logo", "image"] = "initials"
    url: Optional[str] = None
    initials: str = Field("AI", max_length=2)

    @field_validator("url")
    @classmethod
    def _url(cls, v: Optional[str]) -> Optional[str]:
        return _validate_widget_image_url(v)


class WidgetAppearanceBranding(_AppearanceModel):
    logo_url: Optional[str] = None
    avatar: WidgetAppearanceAvatar = Field(default_factory=WidgetAppearanceAvatar)
    subtitle: str = Field("Online", max_length=60)
    input_placeholder: str = Field("Ask a question...", max_length=80)
    starter_questions: List[str] = Field(default_factory=list, max_length=4)
    show_branding: bool = True

    @field_validator("logo_url")
    @classmethod
    def _logo(cls, v: Optional[str]) -> Optional[str]:
        return _validate_widget_image_url(v)

    @field_validator("starter_questions")
    @classmethod
    def _questions(cls, v: List[str]) -> List[str]:
        cleaned = []
        for q in v or []:
            q = (q or "").strip()
            if not q:
                continue
            if len(q) > 100:
                raise ValueError("Starter questions must be at most 100 characters")
            cleaned.append(q)
        return cleaned


# Page path patterns: "/", "/pricing", "/blog/*", "/checkout*". "*" matches any characters.
WIDGET_PAGE_PATH_RE = re.compile(r"^/[A-Za-z0-9._~\-/%*]{0,199}$")
WIDGET_MAX_PAGE_PATHS = 20


class WidgetAppearanceTeaser(_AppearanceModel):
    enabled: bool = False
    delay_seconds: int = Field(5, ge=0, le=60)
    text: str = Field("", max_length=140)
    frequency: Literal["session", "day", "always"] = "session"

    @field_validator("text")
    @classmethod
    def _text(cls, v: str) -> str:
        return (v or "").strip()


class WidgetAppearancePageRules(_AppearanceModel):
    mode: Literal["all", "only", "except"] = "all"
    paths: List[str] = Field(default_factory=list, max_length=WIDGET_MAX_PAGE_PATHS)

    @field_validator("paths")
    @classmethod
    def _paths(cls, v: List[str]) -> List[str]:
        cleaned: List[str] = []
        for p in v or []:
            p = (p or "").strip()
            if not p:
                continue
            if not WIDGET_PAGE_PATH_RE.match(p):
                raise ValueError(
                    "Page paths must start with / and use only letters, digits, - _ . ~ % / and *"
                )
            if p not in cleaned:
                cleaned.append(p)
        return cleaned


class WidgetAppearanceBehavior(_AppearanceModel):
    """How the widget behaves on the page. Defaults change nothing on existing sites."""

    teaser: WidgetAppearanceTeaser = Field(default_factory=WidgetAppearanceTeaser)
    sound: bool = False
    mobile_fullscreen: bool = True
    hide_on_mobile: bool = False
    page_rules: WidgetAppearancePageRules = Field(default_factory=WidgetAppearancePageRules)


class WidgetAppearance(_AppearanceModel):
    version: int = 1
    preset: Optional[str] = Field(None, max_length=40)
    mode: Literal["light", "dark", "auto"] = "light"
    colors: WidgetAppearanceColors = Field(default_factory=WidgetAppearanceColors)
    typography: WidgetAppearanceTypography = Field(default_factory=WidgetAppearanceTypography)
    shape: WidgetAppearanceShape = Field(default_factory=WidgetAppearanceShape)
    branding: WidgetAppearanceBranding = Field(default_factory=WidgetAppearanceBranding)
    behavior: WidgetAppearanceBehavior = Field(default_factory=WidgetAppearanceBehavior)


class ChatbotConfigBase(BaseModel):
    theme_color: str
    widget_title: str
    greeting_message: str
    # No longer edited from the dashboard (the live preview is dragged instead); kept for stored configs.
    position: Optional[str] = None
    welcome_delay: int
    max_history: int
    sound_enabled: bool

class ChatbotConfigCreate(ChatbotConfigBase):
    # Bounded on input only, so an old out-of-range stored value never breaks reading it back.
    widget_title: str = Field(..., max_length=80)
    greeting_message: str = Field(..., max_length=500)
    welcome_delay: int = Field(..., ge=0, le=60)
    max_history: int = Field(..., ge=2, le=50)
    appearance: Optional[WidgetAppearance] = None

class ChatbotConfigResponse(ChatbotConfigBase):
    id: int
    tenant_id: int
    created_at: datetime
    appearance: Optional[Dict[str, Any]] = None
    can_remove_branding: bool = False

    class Config:
        from_attributes = True


class WidgetKeyAppearanceUpdate(BaseModel):
    """A widget's own look: an independent full copy, plus its own header title and greeting."""

    model_config = ConfigDict(extra="forbid")

    appearance: WidgetAppearance
    widget_title: str = Field(..., min_length=1, max_length=80)
    greeting_message: str = Field(..., min_length=1, max_length=500)

    @field_validator("widget_title", "greeting_message")
    @classmethod
    def _strip(cls, v: str) -> str:
        v = (v or "").strip()
        if not v:
            raise ValueError("Must not be blank")
        return v


class WidgetKeyAppearanceResponse(BaseModel):
    widget_key_id: int
    uses_own_look: bool
    appearance: Dict[str, Any]
    widget_title: str
    greeting_message: str
    can_remove_branding: bool = False


class WidgetSiteSyncRequest(BaseModel):
    origin: str = Field(..., min_length=1, max_length=300)


class WidgetSiteSyncResponse(BaseModel):
    appearance: Dict[str, Any]
    report: Dict[str, Any]


class WidgetAssetUploadResponse(BaseModel):
    asset_id: str
    url: str

class DocumentBase(BaseModel):
    name: str
    file_type: str
    size: int
    status: str
    embeddings_count: int
    line_count: int = 0
    paragraph_count: int = 0
    table_count: int = 0
    image_count: int = 0
    progress: float = 0.0
    error_message: Optional[str] = None
    total_pages: int = 0
    pages_processed: int = 0
    visual_pages: int = 0
    celery_task_id: Optional[str] = None
    embedding_model: Optional[str] = "all-MiniLM-L6-v2"
    storage_key: Optional[str] = None
    content_sha256: Optional[str] = None
    version: int = 1
    ingestion_job_id: Optional[str] = None
    progress_step: Optional[str] = "queued"
    last_heartbeat_at: Optional[datetime] = None
    is_deleted: bool = False

class DocumentStatusResponse(BaseModel):
    document_id: int
    id: Optional[int] = None
    name: Optional[str] = None
    status: str
    progress: float
    progress_step: Optional[str] = None
    ingestion_job_id: Optional[str] = None
    error_message: Optional[str] = None
    pages_processed: int = 0
    total_pages: int = 0
    last_heartbeat_at: Optional[datetime] = None

    class Config:
        from_attributes = True

class DocumentResponse(DocumentBase):
    id: int
    tenant_id: int
    source_connection_id: Optional[int] = None
    external_source_id: Optional[str] = None
    external_version: Optional[str] = None
    acl_principals_json: Optional[List[str]] = None
    created_at: datetime

    class Config:
        from_attributes = True

class DocumentChunkResponse(BaseModel):
    id: int
    document_id: int
    content: str
    overlap_chars: int
    chunk_index: int
    page_number: Optional[int] = None
    content_type: str = "text"
    section_heading: Optional[str] = None
    reference_id: Optional[str] = None
    acl_principals_json: Optional[List[str]] = None
    created_at: datetime

    class Config:
        from_attributes = True

class SearchQuery(BaseModel):
    query: str
    top_k: Optional[int] = 5
    synthesize: Optional[bool] = True
    document_ids: Optional[List[int]] = None
    content_types: Optional[List[str]] = None
    page_range: Optional[List[int]] = None
    search_mode: Optional[str] = "hybrid"
    re_rank: Optional[bool] = False

class SearchSynthesisResponse(BaseModel):
    query: str
    answer: Optional[str] = None
    results: List[dict] = []

class GithubLoginRequest(BaseModel):
    code: str
    attribution: Optional[SignupAttributionIn] = None

class ForgotPasswordRequest(BaseModel):
    email: EmailStr

class VerifyOTPRequest(BaseModel):
    email: EmailStr
    otp_code: str

class ResetPasswordRequest(BaseModel):
    email: EmailStr
    otp_code: str
    new_password: str

class EmailVerificationRequest(BaseModel):
    email: EmailStr
    otp_code: str

class ResendVerificationRequest(BaseModel):
    email: EmailStr

class SchemaRegistryResponse(BaseModel):
    id: int
    connection_id: int
    table_name: str
    column_name: str
    data_type: str
    semantic_type: Optional[str] = "UNKNOWN"
    is_primary_key: Optional[bool] = False
    is_foreign_key: Optional[bool] = False
    foreign_key_target: Optional[str] = None
    is_measure: bool
    is_dimension: bool
    is_time_axis: bool
    cardinality: Optional[int] = None
    min_value: Optional[float] = None
    max_value: Optional[float] = None
    mean_value: Optional[float] = None
    null_percentage: float = 0.0

    class Config:
        from_attributes = True


class KpiDefinitionResponse(BaseModel):
    id: int
    tenant_id: int
    connection_id: int
    kpi_title: str
    aggregation_function: str
    target_column: str
    dimension_column: Optional[str] = None
    time_column: Optional[str] = None
    default_chart_type: str
    priority: Optional[int] = 1
    reasoning: Optional[str] = None
    entity_grain: Optional[str] = None
    unit: Optional[str] = None
    date_field: Optional[str] = None
    missing_value_policy: Optional[str] = "zero"
    trend_status: Optional[str] = None
    provenance: Optional["MetricProvenanceResponse"] = None

    class Config:
        from_attributes = True


class MetricRecipeSchema(BaseModel):
    recipe_version: str = "1.0"
    metric_id: str
    title: str
    description: Optional[str] = None
    format: str = "number"
    reasoning: Optional[str] = None
    entity_grain: Optional[str] = None
    unit: Optional[str] = None
    date_field: Optional[str] = None
    missing_value_policy: str = "zero"
    metric_type: str
    operand: Optional[Dict[str, Any]] = None
    numerator: Optional[Dict[str, Any]] = None
    denominator: Optional[Dict[str, Any]] = None
    left: Optional[Dict[str, Any]] = None
    right: Optional[Dict[str, Any]] = None
    zero_division: Optional[str] = None

    class Config:
        from_attributes = True


class MetricProvenanceResponse(BaseModel):
    definition_version: str = "1.0"
    source_type: str = "sql"
    calculated_at: datetime = Field(default_factory=datetime.utcnow)
    period_start: Optional[str] = None
    period_end: Optional[str] = None
    timezone: str = "UTC"
    total_rows_evaluated: int = 0
    is_sampled: bool = False
    sample_ratio: float = 1.0


class TrainingSpecification(BaseModel):
    split_strategy: Literal["random", "stratified", "temporal", "grouped"] = "random"
    test_size: float = Field(default=0.2, ge=0.05, le=0.5)
    validation_strategy: Literal["k_fold", "holdout", "time_series", "grouped"] = "k_fold"
    time_column: Optional[str] = None
    group_column: Optional[str] = None
    random_state: int = 42
    imbalance_threshold: float = Field(default=0.1, ge=0.01, le=0.5)
    training_timeout_seconds: int = Field(default=30, ge=1, le=300)

    class Config:
        from_attributes = True

class DashboardQueryRequest(BaseModel):
    database_id: Optional[int] = None
    table_name: Optional[str] = None
    target_column: Optional[str] = None
    dimension_column: Optional[str] = None
    aggregation: Optional[str] = "SUM"
    limit: Optional[int] = 10
    date_range: Optional[str] = "30days"
    filters: Optional[dict] = None

class AiInsightResponse(BaseModel):
    id: int
    tenant_id: int
    category: str
    title: str
    description: str
    severity: str
    confidence_score: int
    trend: str
    sparkline_values: Optional[list] = None
    created_at: datetime

    class Config:
        from_attributes = True

class NLQueryRequest(BaseModel):
    database_id: int
    query: str

class NLQueryResponse(BaseModel):
    query: str
    generated_sql: str
    explanation: str
    columns: List[str] = []
    rows: List[dict] = []
    row_count: int = 0
    execution_time_ms: float = 0.0
    status: str
    error_detail: Optional[str] = None

class MessageResponse(BaseModel):
    id: int
    conversation_id: int
    sender_role: str
    content: str
    query_type: Optional[str] = "rag"
    metadata_json: Optional[dict] = None
    created_at: datetime

    @field_validator("metadata_json", mode="before")
    @classmethod
    def parse_metadata_json(cls, v: Any) -> Optional[dict]:
        if v is None:
            return None
        if isinstance(v, str):
            try:
                parsed = json.loads(v)
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None
        if isinstance(v, dict):
            return v
        return None

    class Config:
        from_attributes = True

class ConversationShareRequest(BaseModel):
    user_id: int

class ConversationShareResponse(BaseModel):
    id: int
    conversation_id: int
    shared_with_user_id: int
    granted_by_user_id: Optional[int] = None
    created_at: datetime

    class Config:
        from_attributes = True

class ContextFilter(BaseModel):
    field: str
    op: str = "="
    value: Any


class ContextDateRange(BaseModel):
    start: Optional[str] = None
    end: Optional[str] = None
    label: Optional[str] = None


class ContextMetricRef(BaseModel):
    id: Optional[int] = None
    name: str
    version: int = 1
    status: str = "approved"


class ContextComparison(BaseModel):
    type: str
    label: str


class StructuredConversationContext(BaseModel):
    source_mode: Optional[str] = None
    database_id: Optional[int] = None
    database_name: Optional[str] = None
    metric: Optional[ContextMetricRef] = None
    entities: List[str] = []
    dimensions: List[str] = []
    filters: List[ContextFilter] = []
    date_range: Optional[ContextDateRange] = None
    timezone: str = "UTC"
    comparison: Optional[ContextComparison] = None


class ConversationContextPatchRequest(BaseModel):
    expected_context_version: Optional[int] = None
    remove_field: Optional[str] = None
    remove_key: Optional[str] = None
    context_state: Optional[StructuredConversationContext] = None


class ConversationContextResponse(BaseModel):
    conversation_id: int
    context_state: Optional[Dict[str, Any]] = None
    context_version: int = 0


class ConversationResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: Optional[int] = None
    title: str
    platform: str
    created_at: datetime
    updated_at: datetime
    is_owner: Optional[bool] = True
    is_shared: Optional[bool] = False
    shares: Optional[List[ConversationShareResponse]] = []
    messages: Optional[List[MessageResponse]] = []
    is_custom_title: Optional[bool] = False
    context_state: Optional[Dict[str, Any]] = None
    context_version: int = 0

    class Config:
        from_attributes = True

class ConversationListItem(BaseModel):
    id: int
    title: str
    platform: str
    created_at: datetime
    updated_at: datetime
    last_message: Optional[str] = None
    message_count: int = 0
    user_id: Optional[int] = None
    is_owner: Optional[bool] = True
    is_shared: Optional[bool] = False
    is_custom_title: Optional[bool] = False

    class Config:
        from_attributes = True

class ConversationUpdate(BaseModel):
    title: Optional[str] = None
    user_id: Optional[int] = None

class GroundingStatus(str, Enum):
    SUPPORTED = "supported"
    PARTIALLY_SUPPORTED = "partially_supported"
    UNSUPPORTED = "unsupported"
    UNVERIFIED = "unverified"
    NO_CLAIMS = "no_claims"

class ChatRequest(BaseModel):
    conversation_id: Optional[int] = None
    query: str
    source_preference: Optional[str] = "auto"
    database_id: Optional[int] = None
    stream: Optional[bool] = False
    expected_context_version: Optional[int] = None
    deep_analysis: bool = False
    reveal_pii: bool = False

class SourceCitation(BaseModel):
    document_name: str
    page_number: Optional[int] = None
    content_type: str = "text"
    reference_id: Optional[str] = None
    snippet: str
    score: Optional[float] = 0.0
    grounding_score: Optional[float] = None
    is_grounded: Optional[bool] = None
    retrieval_similarity: Optional[float] = None
    claim_support_score: Optional[float] = None
    document_id: Optional[int] = None
    chunk_id: Optional[int] = None
    document_version: Optional[int] = 1
    grounding_status: Optional[str] = None

class ChatResponse(BaseModel):
    conversation_id: int
    message_id: int
    user_message_id: int
    query: str
    answer: str
    query_type: str
    sources: List[SourceCitation] = []
    sql_data: Optional[Dict[str, Any]] = None
    grounding: Optional[Dict[str, Any]] = None
    grounding_status: Optional[str] = None
    unverified_reason: Optional[str] = None
    claim_coverage_ratio: Optional[float] = None
    total_claims_count: Optional[int] = None
    verified_claims_count: Optional[int] = None
    skipped_claims_count: Optional[int] = None
    sql_agent: Optional[Dict[str, Any]] = None
    suggestions: Optional[List[str]] = []
    suggested_questions: Optional[List[str]] = []
    context_state: Optional[Dict[str, Any]] = None
    context_version: int = 0
    interpreted_context: Optional[Dict[str, Any]] = None
    context_conflict: bool = False
    clarification_needed: bool = False
    clarification_options: List[str] = []
    revalidation_notices: List[str] = []
    created_at: datetime

from services.engine_trace import EngineTrace  # noqa: E402, F401

class WidgetChatRequest(BaseModel):
    query: str
    session_token: Optional[str] = None
    conversation_id: Optional[int] = None
    stream: Optional[bool] = False

class WidgetChatResponse(BaseModel):
    conversation_id: int
    message_id: int
    query: str
    answer: str
    query_type: str
    sources: List[SourceCitation] = []
    grounding: Optional[Dict[str, Any]] = None
    grounding_status: Optional[str] = None
    suggestions: Optional[List[str]] = []
    created_at: datetime

class WidgetConfigResponse(BaseModel):
    theme_color: str = "#3b82f6"
    widget_title: str = "AI Assistant"
    greeting_message: str = "Hello! How can I help you today?"
    position: str = "bottom-right"
    welcome_delay: int = 1
    sound_enabled: bool = False
    appearance: Optional[Dict[str, Any]] = None



# ---------------------------------------------------------------------------
# Guided Reliability Dashboard Intelligence Schemas
# ---------------------------------------------------------------------------

class DomainTemplateResponse(BaseModel):
    id: str
    name: str
    description: str
    is_fallback: bool = False
    variable_count: int
    kpi_count: int


class SuggestMappingRequest(BaseModel):
    domain: Optional[str] = "generic"


class MappingSuggestionItem(BaseModel):
    variable: str
    display_name: str
    description: str
    required: bool
    column: Optional[str] = None  # e.g. "orders.total_amount"
    confidence: float
    semantic_type: Optional[str] = "UNKNOWN"
    reasoning: str


class SuggestMappingResponse(BaseModel):
    domain: str
    domain_name: str
    is_fallback: bool
    suggestions: List[MappingSuggestionItem]
    available_columns: List[dict]
    warnings: List[str] = []


class ApplyMappingRequest(BaseModel):
    domain: str
    mappings: Dict[str, Optional[str]] = {}  # e.g. {"revenue": "orders.total_amount", "order_date": "orders.created_at"}
    chart_preferences: Optional[List[str]] = None
    confirmed_by_user: Optional[bool] = False  # Explicit user confirmation flag

    @model_validator(mode="before")
    @classmethod
    def normalize_mappings_field(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if "mappings" not in data and "mapping" in data:
                data["mappings"] = data["mapping"]
        return data


# ---------------------------------------------------------------------------
# Phase 1: Dashboard Overview, Query Logs, Usage & Admin Schemas
# ---------------------------------------------------------------------------

class OverviewQueryTimelinePoint(BaseModel):
    name: str
    date: str
    queries: int


class OverviewDatabaseActivity(BaseModel):
    name: str
    db_type: Optional[str] = None
    queries: int


class OverviewRecentQuery(BaseModel):
    id: int
    question: str
    database: str
    status: str
    time: str
    created_at: str


class AnalyticsOverviewResponse(BaseModel):
    total_queries: int
    connected_databases: int
    uploaded_documents: int
    api_calls_today: int
    subscription_plan: str
    query_data: List[OverviewQueryTimelinePoint]
    database_activity: List[OverviewDatabaseActivity]
    recent_queries: List[OverviewRecentQuery]


class QueryLogItem(BaseModel):
    id: int
    userQuestion: str
    generatedQuery: str
    database: str
    status: str
    executionTime: str
    timestamp: str
    # None for answers that returned no table rows (document/RAG and widget answers log NULL).
    rows: Optional[int] = None
    tokens: Optional[int] = 0
    error: Optional[str] = None


class QueryLogsResponse(BaseModel):
    items: List[QueryLogItem]
    total: int
    page: int
    limit: int
    total_queries: int
    successful: int
    failed: int
    success_rate: float
    avg_response_time_ms: float


class UsageTimelinePoint(BaseModel):
    date: str
    queries: int
    tokens: int


class UsageDatabaseTypeDistribution(BaseModel):
    name: str
    value: int
    color: str


class UsageHourlyPoint(BaseModel):
    hour: str
    queries: int


class TenantUsageResponse(BaseModel):
    total_queries: int
    tokens_used: int
    token_limit: int
    available_tokens: int
    avg_tokens_per_query: float
    databases_count: int
    current_cost: str
    plan: Optional[str] = "Starter"
    measured_tokens: int = 0
    estimated_tokens: int = 0
    billable_units_used: int = 0
    billable_units_limit: int = 500
    active_reservations: int = 0
    quota_source: str = "default"
    billing_period: str = ""
    has_estimated_legacy_data: bool = False
    accounting_cutover_at: Optional[str] = None
    usage_data: List[UsageTimelinePoint]
    database_type_data: List[UsageDatabaseTypeDistribution]
    hourly_data: List[UsageHourlyPoint]
    # Queries per UTC hour (index 0 = 00:00-00:59 UTC), so the page can show the viewer's local time.
    hourly_utc: List[int] = Field(default_factory=lambda: [0] * 24)


class AdminPlatformStat(BaseModel):
    title: str
    value: str
    change: str
    trend: str
    key: str


class AdminStatsResponse(BaseModel):
    total_tenants: int
    total_users: int
    total_queries: int
    active_databases: int
    document_count: int
    platform_stats: List[AdminPlatformStat]
    platform_activity: Optional[List[OverviewQueryTimelinePoint]] = None


class AdminTenantItem(BaseModel):
    id: int
    company: str
    email: str
    plan: str
    queries: int
    databases: int
    users_count: int
    status: str
    joined: str
    usage: int
    # FE-1.1-A-T01 (additive): real governance status and current-period spend
    suspended_at: Optional[datetime] = None
    period_tokens: int = 0
    period_cost_usd: float = 0.0
    quota_source: str = "default"
    # Platform Console Task 4 (additive): subscription & capability enrichment
    subscription_status: Optional[str] = None
    cancel_at_period_end: bool = False
    current_period_end: Optional[datetime] = None
    widgets_count: int = 0
    voice_enabled: bool = False
    connectors_count: int = 0
    billing_attention_30d: bool = False
    # Live quota & remaining figures (no hardcoded values)
    period_queries: int = 0
    monthly_query_limit: Optional[int] = None
    queries_remaining: Optional[int] = None
    billable_units_used: int = 0
    billable_units_limit: int = 0
    billable_units_remaining: int = 0
    voice_minutes_used: int = 0


# ==========================================
# Phase 3: AI Insights & Recommendation Engine Schemas
# ==========================================

class InsightChartPayload(BaseModel):
    kind: Literal["trend", "bar", "kpi_delta"]
    title: str
    unit: Optional[str] = None
    x_key: str = "label"
    y_key: str = "value"
    data: List[Dict[str, Any]] = Field(default_factory=list)
    delta_pct: Optional[float] = None


class InsightSourceChip(BaseModel):
    type: str
    id: Optional[int] = None
    name: str


class InsightEvidencePayload(BaseModel):
    metrics: List[Dict[str, Any]] = Field(default_factory=list)
    sql: Optional[str] = None
    time_window: Optional[str] = None
    chat_samples: List[str] = Field(default_factory=list)

    @field_validator("metrics", "chat_samples", mode="before")
    @classmethod
    def _coerce_none_list(cls, v: Any) -> Any:
        return [] if v is None else v


class RecommendationExecuteRequest(BaseModel):
    action_kind: Optional[str] = None
    title: Optional[str] = None
    threshold_value: Optional[float] = None
    comparison_op: Optional[str] = None
    cadence: Optional[str] = None
    answer_markdown: Optional[str] = None
    visibility: Optional[str] = None
    question_override: Optional[str] = None


class RecommendationExecuteResponse(BaseModel):
    recommendation_id: int
    status: str
    action_kind: str
    executed_resource_type: str
    executed_resource_id: Optional[int] = None
    executed_resource_url: str
    executed_at: Optional[datetime] = None
    already_executed: bool = False
    message: Optional[str] = None


class InsightFeedbackRequest(BaseModel):
    helpful_vote: Literal[-1, 0, 1]


class RecommendationItem(BaseModel):
    id: int
    insight_id: int
    action_step: str
    priority: str = "medium"  # high, medium, low
    action_type: Optional[str] = "general"  # navigate_logs, navigate_databases, navigate_analytics, general
    action_url: Optional[str] = None
    status: str = "pending"  # pending, completed
    action_payload_json: Optional[Dict[str, Any]] = None
    executed_resource_type: Optional[str] = None
    executed_resource_id: Optional[int] = None
    executed_resource_url: Optional[str] = None
    executed_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class RecommendationStatusUpdate(BaseModel):
    status: str  # pending, completed


class GeneratedInsightItem(BaseModel):
    id: int
    tenant_id: int
    database_id: Optional[int] = None
    database_name: Optional[str] = None
    title: str
    category: str  # Revenue, Performance, Customer Success, Operational
    severity: str  # critical, warning, alert, opportunity
    summary: str
    impact_score: float = 0.0
    confidence_score: float = 1.0
    status: str = "active"  # active, dismissed, actioned, archived
    created_at: datetime
    batch_id: Optional[str] = None
    chart_json: Optional[InsightChartPayload] = None
    sources_json: List[InsightSourceChip] = Field(default_factory=list)
    evidence_json: Optional[InsightEvidencePayload] = None
    generation_mode: Optional[str] = None
    llm_provider: Optional[str] = None
    helpful_vote: Optional[int] = None
    recommendations: List[RecommendationItem] = Field(default_factory=list)

    @field_validator("sources_json", "recommendations", mode="before")
    @classmethod
    def _coerce_none_list(cls, v: Any) -> Any:
        return [] if v is None else v

    model_config = ConfigDict(from_attributes=True)


class GeneratedInsightStatusUpdate(BaseModel):
    status: str  # active, dismissed, actioned, archived


class AIInsightsSummaryStats(BaseModel):
    total_insights: int = 0
    critical_count: int = 0
    opportunities_count: int = 0
    pending_actions_count: int = 0


class AIInsightsOverviewResponse(BaseModel):
    summary: AIInsightsSummaryStats
    insights: List[GeneratedInsightItem]
    available_categories: List[str] = ["All", "Revenue", "Performance", "Customer Success", "Operational"]
    has_connected_sources: bool = True


class AIInsightsRefreshResponse(BaseModel):
    message: str
    refreshed_count: int
    insights: List[GeneratedInsightItem]


# ==========================================
# Phase 4 - Stage 4A: RBAC, Settings & Catalog Schemas
# ==========================================

class TenantSettingsBase(BaseModel):
    theme_mode: Optional[str] = "light"
    custom_domain: Optional[str] = None
    notifications_enabled: Optional[bool] = True
    branding_logo_url: Optional[str] = None

class TenantSettingsUpdate(TenantSettingsBase):
    pass

class TenantSettingsResponse(TenantSettingsBase):
    id: int
    tenant_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PermissionBase(BaseModel):
    action: str
    resource: str

class PermissionCreate(PermissionBase):
    pass

class PermissionResponse(PermissionBase):
    id: int
    role_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RoleBase(BaseModel):
    name: str
    description: Optional[str] = None

class RoleCreate(RoleBase):
    pass

class RoleResponse(RoleBase):
    id: int
    created_at: datetime
    permissions: List[PermissionResponse] = []

    model_config = ConfigDict(from_attributes=True)


class MembershipBase(BaseModel):
    user_id: int
    tenant_id: int
    role_id: Optional[int] = None
    is_owner: bool = False

class MembershipCreate(MembershipBase):
    pass

class MembershipResponse(MembershipBase):
    id: int
    joined_at: datetime
    role: Optional[RoleResponse] = None

    model_config = ConfigDict(from_attributes=True)


class SecretResponse(BaseModel):
    id: int
    connection_id: int
    provider: str = "local"
    key_version: Optional[str] = None
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ColumnMetadataResponse(BaseModel):
    id: int
    table_id: int
    column_name: str
    data_type: str
    is_pii: bool = False
    is_primary_key: bool = False
    is_foreign_key: bool = False
    foreign_key_target: Optional[str] = None
    sample_data: Optional[Any] = None
    unit_type: Optional[str] = None

    model_config = ConfigDict(from_attributes=True)


class TableMetadataResponse(BaseModel):
    id: int
    schema_id: int
    table_name: str
    semantic_description: Optional[str] = None
    is_fact_table: bool = False
    row_count_estimate: int = 0
    columns: List[ColumnMetadataResponse] = []

    model_config = ConfigDict(from_attributes=True)


class DatabaseSchemaResponse(BaseModel):
    id: int
    connection_id: int
    schema_name: str
    last_sync: Optional[datetime] = None
    tables: List[TableMetadataResponse] = []

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# Phase 4 - Stage 4B: Query Auditing, Safety & Vector Collections Schemas
# ==========================================

class QueryTemplateBase(BaseModel):
    name: str
    sql_template: str
    description: Optional[str] = None

class QueryTemplateCreate(QueryTemplateBase):
    pass

class QueryTemplateResponse(QueryTemplateBase):
    id: int
    tenant_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class QuerySafetyLogResponse(BaseModel):
    id: int
    query_id: int
    passed_validation: bool
    violation_details: Optional[str] = None
    checked_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ExecutedQueryAuditResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    database_id: Optional[int] = None
    message_id: Optional[int] = None
    sql_generated: Optional[str] = None
    execution_time_ms: float = 0.0
    rows_returned: int = 0
    status: str
    was_successful: bool = True
    error_message: Optional[str] = None
    executed_at: datetime
    safety_logs: List[QuerySafetyLogResponse] = []

    model_config = ConfigDict(from_attributes=True)


class IntentBase(BaseModel):
    intent_name: str
    confidence: float = 1.0

class IntentCreate(IntentBase):
    message_id: int

class IntentResponse(IntentBase):
    id: int
    message_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CollectionBase(BaseModel):
    name: str
    description: Optional[str] = None
    vector_provider: str = "faiss"

class CollectionCreate(CollectionBase):
    pass

class CollectionResponse(CollectionBase):
    id: int
    tenant_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class VectorRecordBase(BaseModel):
    chunk_id: int
    collection_id: int
    vector_external_id: str

class VectorRecordCreate(VectorRecordBase):
    pass

class VectorRecordResponse(VectorRecordBase):
    id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==========================================
# Phase 4 - Stage 4C: Custom Dashboards, Billing & Security Schemas
# ==========================================

class WidgetBase(BaseModel):
    type: str
    config_json: Optional[Any] = None

class WidgetCreate(WidgetBase):
    pass

class WidgetResponse(WidgetBase):
    id: int
    dashboard_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DashboardBase(BaseModel):
    title: str
    layout_json: Optional[Any] = None

class DashboardCreate(DashboardBase):
    pass

class DashboardUpdate(BaseModel):
    title: Optional[str] = None
    layout_json: Optional[Any] = None

class DashboardResponse(DashboardBase):
    id: int
    tenant_id: int
    created_at: datetime
    updated_at: datetime
    widgets: List[WidgetResponse] = []

    model_config = ConfigDict(from_attributes=True)


class SubscriptionBase(BaseModel):
    stripe_id: Optional[str] = None
    plan_tier: str = "free"
    status: str = "active"
    current_period_end: Optional[datetime] = None

class SubscriptionResponse(SubscriptionBase):
    id: int
    tenant_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class InvoiceBase(BaseModel):
    amount_due: float
    billing_period_start: Optional[datetime] = None
    billing_period_end: Optional[datetime] = None
    status: str = "pending"

class InvoiceResponse(InvoiceBase):
    id: int
    subscription_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class PaymentBase(BaseModel):
    payment_method: str = "stripe"
    status: str = "succeeded"
    transaction_id: Optional[str] = None

class PaymentResponse(PaymentBase):
    id: int
    invoice_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class MeteredUsageCreate(BaseModel):
    feature: str
    quantity: int = 1

class MeteredUsageResponse(BaseModel):
    id: int
    tenant_id: int
    feature: str
    quantity: int
    recorded_at: datetime

    model_config = ConfigDict(from_attributes=True)


class RateLimitBase(BaseModel):
    endpoint_group: str
    max_requests_per_min: int = 60

class RateLimitCreate(RateLimitBase):
    pass

class RateLimitResponse(RateLimitBase):
    id: int
    tenant_id: int
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class SecurityPolicyBase(BaseModel):
    enforce_2fa: bool = False
    allowed_ip_ranges: Optional[str] = None
    pii_redaction_rules: Optional[Any] = None

class SecurityPolicyUpdate(SecurityPolicyBase):
    pass

class SecurityPolicyResponse(SecurityPolicyBase):
    id: int
    tenant_id: int
    created_at: datetime
    updated_at: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogBase(BaseModel):
    action: str
    ip_address: Optional[str] = None
    details: Optional[Any] = None

class AuditLogCreate(AuditLogBase):
    user_id: Optional[int] = None

class AuditLogResponse(AuditLogBase):
    id: int
    tenant_id: int
    user_id: Optional[int] = None
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class SystemMetricBase(BaseModel):
    cpu_usage: float = 0.0
    memory_usage: float = 0.0
    active_connections: int = 0

class SystemMetricCreate(SystemMetricBase):
    pass

class SystemMetricResponse(SystemMetricBase):
    id: int
    connection_id: int
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


# ---------------------------------------------------------------------------
# Phase 5: Entity-Relationship Diagram (ERD) & Schema Models
# ---------------------------------------------------------------------------

class ErdColumn(BaseModel):
    name: str
    type: str
    nullable: bool = True
    is_pk: bool = False
    is_fk: bool = False
    is_unique: bool = False


class ErdTable(BaseModel):
    id: str  # "schema.table" when schema applies, otherwise table name
    name: str
    schema_name: Optional[str] = Field(None, alias="schema")
    kind: str = "table"  # "table" | "view"
    columns: List[ErdColumn] = []

    model_config = ConfigDict(populate_by_name=True)


# --- Business Glossary & Approved Metrics (NR-4.1-A / F-01) ---

class GlossaryTermCreate(BaseModel):
    term: str = Field(..., min_length=1, max_length=150)
    definition: str = Field(..., min_length=1, max_length=4000)
    synonyms: List[str] = Field(default_factory=list)
    sql_expression: Optional[str] = Field(None, max_length=2000)
    connection_id: Optional[int] = None


class GlossaryTermUpdate(BaseModel):
    term: Optional[str] = Field(None, min_length=1, max_length=150)
    definition: Optional[str] = Field(None, min_length=1, max_length=4000)
    synonyms: Optional[List[str]] = None
    sql_expression: Optional[str] = Field(None, max_length=2000)
    connection_id: Optional[int] = None


class GlossaryTermResponse(BaseModel):
    id: int
    tenant_id: int
    connection_id: Optional[int] = None
    term: str
    definition: str
    synonyms: List[str] = Field(default_factory=list)
    sql_expression: Optional[str] = None
    status: str
    created_by: Optional[int] = None
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)



class ErdRelationship(BaseModel):
    id: str
    kind: str = "foreign_key"  # "foreign_key" | "inferred"
    constraint_name: Optional[str] = None
    confidence: Optional[float] = None
    reason: Optional[str] = None
    source_table: str
    source_columns: List[str]
    target_table: str
    target_columns: List[str]


class DatabaseErdResponse(BaseModel):
    database_id: int
    dialect: str
    schema_name: Optional[str] = Field(None, alias="schema")
    last_sync: Optional[datetime] = None
    source: str = "catalog"  # "catalog" | "live"
    truncated: bool = False
    table_count: int
    warnings: List[str] = []
    tables: List[ErdTable] = []
    relationships: List[ErdRelationship] = []

    model_config = ConfigDict(populate_by_name=True)


# --- Business Glossary & Approved Metrics (NR-4.1-A / F-01) ---

class GlossaryTermCreate(BaseModel):
    term: str = Field(..., min_length=1, max_length=150)
    definition: str = Field(..., min_length=1, max_length=4000)
    synonyms: List[str] = Field(default_factory=list)
    sql_expression: Optional[str] = Field(None, max_length=2000)
    connection_id: Optional[int] = None


class GlossaryTermUpdate(BaseModel):
    term: Optional[str] = Field(None, min_length=1, max_length=150)
    definition: Optional[str] = Field(None, min_length=1, max_length=4000)
    synonyms: Optional[List[str]] = None
    sql_expression: Optional[str] = Field(None, max_length=2000)
    connection_id: Optional[int] = None


class GlossaryTermResponse(BaseModel):
    id: int
    tenant_id: int
    connection_id: Optional[int] = None
    term: str
    definition: str
    synonyms: List[str] = Field(default_factory=list)
    sql_expression: Optional[str] = None
    status: str
    created_by: Optional[int] = None
    approved_by: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)



# --- Evidence Explorer (NR-4.1-B) ---


class EvidenceItemSummary(BaseModel):
    message_id: int
    conversation_id: int
    conversation_title: Optional[str] = None
    query: str
    answer_preview: str
    query_type: str = "rag"
    grounding_status: Optional[str] = None
    grounding_confidence: Optional[float] = None
    claim_coverage_ratio: Optional[float] = None
    source_count: int = 0
    has_sql: bool = False
    created_at: datetime


class EvidenceDetail(EvidenceItemSummary):
    answer: str
    sources: List[Dict[str, Any]] = Field(default_factory=list)
    grounding_data: Optional[Dict[str, Any]] = None
    sql_data: Optional[Dict[str, Any]] = None
    sql_agent: Optional[Dict[str, Any]] = None
    engine_trace: Optional[Dict[str, Any]] = None


class EvidenceListResponse(BaseModel):
    items: List[EvidenceItemSummary]
    total: int
    limit: int
    offset: int


# --- Saved Analyses & Scheduled Reports (NR-4.2-A) ---


class SavedAnalysisCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=200)
    description: Optional[str] = None
    analysis_type: str = Field(..., pattern="^(query_template|metric_recipe|dashboard|rag_query)$")
    source_id: Optional[int] = None
    parameters_json: Dict[str, Any] = Field(default_factory=dict)
    visibility: str = Field(default="private", pattern="^(private|shared)$")
    shared_with_user_ids_json: List[int] = Field(default_factory=list)


class SavedAnalysisUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=1, max_length=200)
    description: Optional[str] = None
    analysis_type: Optional[str] = Field(default=None, pattern="^(query_template|metric_recipe|dashboard|rag_query)$")
    source_id: Optional[int] = None
    parameters_json: Optional[Dict[str, Any]] = None
    visibility: Optional[str] = Field(default=None, pattern="^(private|shared)$")
    shared_with_user_ids_json: Optional[List[int]] = None


class SavedAnalysisOut(BaseModel):
    id: int
    tenant_id: int
    owner_id: int
    title: str
    description: Optional[str] = None
    analysis_type: str
    source_id: Optional[int] = None
    parameters_json: Dict[str, Any] = Field(default_factory=dict)
    version: int
    visibility: str
    shared_with_user_ids_json: List[int] = Field(default_factory=list)
    is_archived: bool
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class AnalysisScheduleUpsert(BaseModel):
    timezone: str = Field(default="UTC", min_length=1, max_length=64)
    recurrence: str = Field(default="weekly", pattern="^(daily|weekly|monthly|cron)$")
    cron_expression: Optional[str] = Field(default=None, max_length=100)
    recipients_json: List[str] = Field(default_factory=list)
    is_paused: bool = False
    retention_days: int = Field(default=90, ge=1, le=3650)


class AnalysisScheduleOut(BaseModel):
    id: int
    analysis_id: int
    tenant_id: int
    owner_id: int
    timezone: str
    recurrence: str
    cron_expression: Optional[str] = None
    recipients_json: List[str] = Field(default_factory=list)
    is_paused: bool
    pause_reason: Optional[str] = None
    next_run_at: Optional[datetime] = None
    last_run_at: Optional[datetime] = None
    retention_days: int
    created_at: datetime
    updated_at: datetime

    class Config:
        from_attributes = True


class SchedulePreviewOut(BaseModel):
    timezone: str
    recurrence: str
    next_runs: List[datetime]


class AnalysisRunOut(BaseModel):
    id: int
    analysis_id: int
    schedule_id: Optional[int] = None
    tenant_id: int
    run_key: str
    status: str
    snapshot_json: Optional[Dict[str, Any]] = None
    failure_reason: Optional[str] = None
    retry_count: int
    token_usage: int
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime

    class Config:
        from_attributes = True


# ==========================================
# NR-4.2-B: Feedback & Evaluation Workspace
# ==========================================

FEEDBACK_CATEGORIES = (
    "wrong_calculation",
    "wrong_source",
    "missing_answer",
    "unsafe_access",
    "unclear_response",
)

FEEDBACK_STATUSES = ("new", "triaged", "accepted", "rejected", "duplicate", "promoted")


class FeedbackCreate(BaseModel):
    message_id: int
    category: str = Field(..., description="One of wrong_calculation, wrong_source, missing_answer, unsafe_access, unclear_response")
    comment: Optional[str] = None
    user_correction: Optional[str] = None


class FeedbackTriageRequest(BaseModel):
    status: str
    assigned_to_user_id: Optional[int] = None
    disposition_notes: Optional[str] = None
    duplicate_of_feedback_id: Optional[int] = None
    user_correction: Optional[str] = None


class FeedbackPromoteRequest(BaseModel):
    dataset_id: int
    redact_pii: bool = True
    expected_answer: Optional[str] = None
    expected_sql: Optional[str] = None
    expected_source_ids: Optional[List[int]] = None
    assertions: Optional[Dict[str, Any]] = None


class FeedbackResponse(BaseModel):
    id: int
    tenant_id: int
    user_id: int
    message_id: int
    conversation_id: int
    category: str
    comment: Optional[str] = None
    user_correction: Optional[str] = None
    provenance_json: Optional[Dict[str, Any]] = None
    status: str
    assigned_to_user_id: Optional[int] = None
    disposition_notes: Optional[str] = None
    duplicate_of_feedback_id: Optional[int] = None
    reviewed_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EvaluationDatasetCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    version: str = Field(default="v1", max_length=50)
    scope: str = Field(default="tenant", description="tenant | shared")
    description: Optional[str] = None


class EvaluationDatasetResponse(BaseModel):
    id: int
    tenant_id: Optional[int] = None
    scope: str
    name: str
    version: str
    description: Optional[str] = None
    is_frozen: bool
    case_count: int = 0
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EvaluationCaseCreate(BaseModel):
    redacted_query: str = Field(..., min_length=1)
    redacted_context: Optional[str] = None
    expected_answer: Optional[str] = None
    expected_sql: Optional[str] = None
    expected_source_ids: Optional[List[int]] = None
    assertions: Optional[Dict[str, Any]] = None
    is_redacted: bool = True


class EvaluationCaseResponse(BaseModel):
    id: int
    dataset_id: int
    source_feedback_id: Optional[int] = None
    tenant_id: Optional[int] = None
    is_redacted: bool
    redacted_query: str
    redacted_context: Optional[str] = None
    expected_answer: Optional[str] = None
    expected_sql: Optional[str] = None
    expected_source_ids_json: Optional[List[int]] = None
    assertions_json: Optional[Dict[str, Any]] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class PromptVersionCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    version_tag: str = Field(..., min_length=1, max_length=50)
    template_text: str = Field(..., min_length=1)
    model_name: str = Field(default="gemini-3-flash", max_length=100)


class PromptVersionResponse(BaseModel):
    id: int
    tenant_id: Optional[int] = None
    name: str
    version_tag: str
    template_text: str
    model_name: str
    status: str
    rollback_parent_id: Optional[int] = None
    approved_by_user_id: Optional[int] = None
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class EvaluationRunCreate(BaseModel):
    dataset_id: int
    prompt_version_id: int
    candidate_model_name: Optional[str] = None
    execution_mode: Literal["auto", "offline", "live"] = "auto"


class EvaluationRunResponse(BaseModel):
    id: int
    dataset_id: int
    prompt_version_id: int
    tenant_id: Optional[int] = None
    candidate_model_name: str
    status: str
    metrics_json: Optional[Dict[str, Any]] = None
    case_results_json: Optional[List[Dict[str, Any]]] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# --- NR-5.1-A: KPI Alerts & Anomaly Investigation ---

class AlertRuleCreate(BaseModel):
    name: str
    description: Optional[str] = None
    kpi_id: Optional[int] = None
    glossary_term_id: Optional[int] = None
    connection_id: Optional[int] = None
    metric_version: int = 1
    rule_type: str = "threshold"  # threshold | anomaly
    comparison_op: str = "gt"  # gt | gte | lt | lte | eq
    threshold_value: Optional[float] = None
    anomaly_z_threshold: float = 2.5
    baseline_window_days: int = 28
    seasonal_period_days: int = 7
    min_data_points: int = 7
    filters_json: Optional[Dict[str, Any]] = None
    segment_column: Optional[str] = None
    cadence: str = "daily"
    cooldown_minutes: int = 60
    recipient_user_ids_json: Optional[List[int]] = None
    status: str = "preview"  # preview | active | paused | muted


class AlertRuleUpdate(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    threshold_value: Optional[float] = None
    comparison_op: Optional[str] = None
    anomaly_z_threshold: Optional[float] = None
    baseline_window_days: Optional[int] = None
    seasonal_period_days: Optional[int] = None
    min_data_points: Optional[int] = None
    filters_json: Optional[Dict[str, Any]] = None
    segment_column: Optional[str] = None
    cadence: Optional[str] = None
    cooldown_minutes: Optional[int] = None
    recipient_user_ids_json: Optional[List[int]] = None
    status: Optional[str] = None
    muted_until: Optional[datetime] = None


class AlertRuleResponse(BaseModel):
    id: int
    tenant_id: int
    created_by_user_id: Optional[int] = None
    kpi_id: Optional[int] = None
    glossary_term_id: Optional[int] = None
    connection_id: Optional[int] = None
    name: str
    description: Optional[str] = None
    metric_version: int
    rule_type: str
    comparison_op: str
    threshold_value: Optional[float] = None
    anomaly_z_threshold: float
    baseline_window_days: int
    seasonal_period_days: int
    min_data_points: int
    filters_json: Optional[Dict[str, Any]] = None
    segment_column: Optional[str] = None
    cadence: str
    cooldown_minutes: int
    recipient_user_ids_json: Optional[List[int]] = None
    status: str
    muted_until: Optional[datetime] = None
    last_evaluated_at: Optional[datetime] = None
    last_triggered_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AlertEvaluateRequest(BaseModel):
    series: Optional[List[float]] = None
    observed_value: Optional[float] = None
    segment_breakdown: Optional[List[Dict[str, Any]]] = None
    source_healthy: bool = True
    source_error: Optional[str] = None


class AlertEvaluationRunResponse(BaseModel):
    id: int
    rule_id: int
    tenant_id: int
    status: str
    observed_value: Optional[float] = None
    baseline_value: Optional[float] = None
    anomaly_score: Optional[float] = None
    sample_count: int
    details_json: Optional[Dict[str, Any]] = None
    error_message: Optional[str] = None
    evaluated_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AlertEventResponse(BaseModel):
    id: int
    rule_id: int
    run_id: Optional[int] = None
    tenant_id: int
    dedup_key: str
    severity: str
    title: str
    summary: str
    contributors_json: Optional[List[Dict[str, Any]]] = None
    evidence_json: Optional[Dict[str, Any]] = None
    delivery_status: str
    delivered_to_json: Optional[List[Union[int, str]]] = None
    status: str
    acknowledged_by_user_id: Optional[int] = None
    acknowledged_at: Optional[datetime] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class AlertFeedbackCreate(BaseModel):
    is_false_positive: bool = False
    comment: Optional[str] = None


class AlertFeedbackResponse(BaseModel):
    id: int
    event_id: int
    rule_id: int
    tenant_id: int
    user_id: Optional[int] = None
    is_false_positive: bool
    comment: Optional[str] = None
    created_at: Optional[datetime] = None

    class Config:
        from_attributes = True


# ---------------------------------------------------------------------------
# Enterprise Identity, SCIM 2.0 Provisioning & Audit History (NR-5.2-A)
# ---------------------------------------------------------------------------

ALLOWED_SSO_ROLES = set(CANONICAL_TENANT_ROLES)


def _validate_sso_role(role: str) -> str:
    if role not in ALLOWED_SSO_ROLES:
        raise ValueError(f"Invalid role '{role}'. Allowed roles: {sorted(ALLOWED_SSO_ROLES)}")
    return role


def _normalize_domains(domains: Optional[List[str]]) -> List[str]:
    if not domains:
        return []
    cleaned = []
    for item in domains:
        if not isinstance(item, str):
            continue
        val = item.strip().lower().lstrip("@")
        if val and val not in cleaned:
            cleaned.append(val)
    return cleaned


def _normalize_group_mapping(mapping: Optional[Dict[str, str]]) -> Dict[str, str]:
    if not mapping:
        return {}
    out: Dict[str, str] = {}
    for group_name, role_name in mapping.items():
        g = str(group_name).strip()
        if not g:
            continue
        r = _validate_sso_role(str(role_name).strip())
        out[g] = r
    return out


class OIDCProviderCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    slug: Optional[str] = Field(default=None, max_length=100)
    issuer_url: str = Field(..., min_length=1, max_length=500)
    client_id: str = Field(..., min_length=1, max_length=255)
    client_secret: Optional[str] = Field(default=None, max_length=1000)
    authorization_endpoint: Optional[str] = Field(default=None, max_length=500)
    token_endpoint: Optional[str] = Field(default=None, max_length=500)
    jwks_uri: Optional[str] = Field(default=None, max_length=500)
    jwks_static_json: Optional[Dict[str, Any]] = None
    scopes: str = Field(default="openid email profile", max_length=255)
    allowed_domains: List[str] = Field(default_factory=list)
    group_role_mapping: Dict[str, str] = Field(default_factory=dict)
    default_role: str = Field(default="Viewer")
    enforce_sso: bool = False
    is_enabled: bool = True

    @field_validator("slug", mode="before")
    @classmethod
    def validate_slug(cls, v):
        if v is None or str(v).strip() == "":
            return None
        s = str(v).strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,98}[a-z0-9]?", s):
            raise ValueError("Slug must contain only lowercase letters, numbers, and hyphens")
        return s

    @field_validator("allowed_domains", mode="before")
    @classmethod
    def validate_domains(cls, v):
        return _normalize_domains(v)

    @field_validator("group_role_mapping", mode="before")
    @classmethod
    def validate_group_mapping(cls, v):
        return _normalize_group_mapping(v)

    @field_validator("default_role")
    @classmethod
    def validate_default_role(cls, v):
        return _validate_sso_role(v)


class OIDCProviderUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=150)
    slug: Optional[str] = Field(default=None, max_length=100)
    issuer_url: Optional[str] = Field(default=None, min_length=1, max_length=500)
    client_id: Optional[str] = Field(default=None, min_length=1, max_length=255)
    client_secret: Optional[str] = Field(default=None, max_length=1000)
    authorization_endpoint: Optional[str] = Field(default=None, max_length=500)
    token_endpoint: Optional[str] = Field(default=None, max_length=500)
    jwks_uri: Optional[str] = Field(default=None, max_length=500)
    jwks_static_json: Optional[Dict[str, Any]] = None
    scopes: Optional[str] = Field(default=None, max_length=255)
    allowed_domains: Optional[List[str]] = None
    group_role_mapping: Optional[Dict[str, str]] = None
    default_role: Optional[str] = None
    enforce_sso: Optional[bool] = None
    is_enabled: Optional[bool] = None

    @field_validator("slug", mode="before")
    @classmethod
    def validate_slug(cls, v):
        if v is None or str(v).strip() == "":
            return None
        s = str(v).strip().lower()
        if not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,98}[a-z0-9]?", s):
            raise ValueError("Slug must contain only lowercase letters, numbers, and hyphens")
        return s

    @field_validator("allowed_domains", mode="before")
    @classmethod
    def validate_domains(cls, v):
        if v is None:
            return None
        return _normalize_domains(v)

    @field_validator("group_role_mapping", mode="before")
    @classmethod
    def validate_group_mapping(cls, v):
        if v is None:
            return None
        return _normalize_group_mapping(v)

    @field_validator("default_role")
    @classmethod
    def validate_default_role(cls, v):
        if v is None:
            return None
        return _validate_sso_role(v)


class OIDCProviderOut(BaseModel):
    id: int
    tenant_id: int
    name: str
    slug: str
    issuer_url: str
    client_id: str
    has_client_secret: bool = False
    authorization_endpoint: Optional[str] = None
    token_endpoint: Optional[str] = None
    jwks_uri: Optional[str] = None
    scopes: str
    allowed_domains: List[str] = Field(default_factory=list)
    group_role_mapping: Dict[str, str] = Field(default_factory=dict)
    default_role: str
    enforce_sso: bool
    is_enabled: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class OIDCDiscoverOut(BaseModel):
    provider_id: int
    tenant_id: int
    name: str
    slug: str
    issuer_url: str
    authorization_endpoint: Optional[str] = None
    enforce_sso: bool


class OIDCAuthorizeRequest(BaseModel):
    provider_id: int
    redirect_uri: str = Field(..., min_length=1, max_length=1000)


class OIDCAuthorizeOut(BaseModel):
    authorization_url: str
    state: str
    nonce: str


class OIDCCallbackRequest(BaseModel):
    provider_id: int
    state: str
    id_token: Optional[str] = None
    code: Optional[str] = None
    nonce: Optional[str] = None
    redirect_uri: Optional[str] = None


class OIDCLinkRequest(BaseModel):
    link_token: str = Field(..., min_length=1)


class OIDCRecoveryGenerateOut(BaseModel):
    recovery_code: str  # first code of the set, kept for older clients
    recovery_codes: List[str]
    count: int
    expires_at: datetime


class OIDCRecoveryStatusOut(BaseModel):
    unused_codes: int
    expires_at: Optional[datetime] = None
    generated_at: Optional[datetime] = None
    organization_covered: bool


class OIDCRecoveryRedeemRequest(BaseModel):
    email: EmailStr
    recovery_code: str = Field(..., min_length=1)


class ScimTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=150)
    expires_in_days: Optional[int] = Field(default=None, ge=1, le=3650)


class ScimTokenOut(BaseModel):
    id: int
    name: str
    token_prefix: str
    is_active: bool = True
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ScimTokenCreatedOut(ScimTokenOut):
    token: str


class ScimEmail(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: str
    primary: Optional[bool] = True
    type: Optional[str] = None


class ScimName(BaseModel):
    model_config = ConfigDict(extra="ignore")
    formatted: Optional[str] = None
    givenName: Optional[str] = None
    familyName: Optional[str] = None


class ScimUserPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schemas: Optional[List[str]] = None
    externalId: Optional[str] = None
    userName: Optional[str] = None
    displayName: Optional[str] = None
    name: Optional[ScimName] = None
    emails: Optional[List[ScimEmail]] = None
    active: Optional[bool] = True
    groups: Optional[List[Dict[str, Any]]] = None
    roles: Optional[List[Any]] = None


class ScimPatchOp(BaseModel):
    model_config = ConfigDict(extra="ignore")
    op: str
    path: Optional[str] = None
    value: Optional[Any] = None


class ScimPatchRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schemas: Optional[List[str]] = None
    Operations: List[ScimPatchOp] = Field(default_factory=list)


class ScimGroupMember(BaseModel):
    model_config = ConfigDict(extra="ignore")
    value: str
    display: Optional[str] = None


class ScimGroupPayload(BaseModel):
    model_config = ConfigDict(extra="ignore")
    schemas: Optional[List[str]] = None
    externalId: Optional[str] = None
    displayName: str = Field(..., min_length=1, max_length=255)
    members: Optional[List[ScimGroupMember]] = None


class SessionRevokeOut(BaseModel):
    user_id: int
    token_version: int
    revoked_at: datetime


class ScheduleTransferOwnerRequest(BaseModel):
    new_owner_id: int
    resume: bool = False


class AuditLogOut(BaseModel):
    id: int
    tenant_id: int
    user_id: Optional[int] = None
    actor_email: Optional[str] = None
    action: str
    target_type: Optional[str] = None
    target_id: Optional[str] = None
    ip_address: Optional[str] = None
    details: Optional[Any] = None
    timestamp: datetime

    model_config = ConfigDict(from_attributes=True)


class AuditLogSearchOut(BaseModel):
    items: List[AuditLogOut]
    total: int
    retention_days: int


class AuditRetentionPruneRequest(BaseModel):
    retention_days: int = Field(..., ge=7, le=3650)


class AuditRetentionPruneOut(BaseModel):
    deleted_count: int
    retention_days: int
    cutoff_at: datetime


# ---------------------------------------------------------------------------
# Reconciled Usage Ledger, Quotas & Resource Health (NR-3.1-B)
# ---------------------------------------------------------------------------


class UsageLedgerEntryOut(BaseModel):
    id: int
    request_id: str
    attempt_number: int
    feature: str
    billing_period: str
    provider: Optional[str] = None
    model_name: Optional[str] = None
    provider_input_tokens: Optional[int] = None
    provider_output_tokens: Optional[int] = None
    provider_total_tokens: Optional[int] = None
    is_estimated: bool = False
    billable_units: int = 0
    operational_cost_usd: float = 0.0
    outcome: str
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class UsageLedgerSummaryOut(BaseModel):
    measured_tokens: int = 0
    estimated_tokens: int = 0
    billable_units: int = 0
    operational_cost_usd: float = 0.0
    active_reservations: int = 0
    cancelled_attempts: int = 0
    retry_attempts: int = 0


class UsageLedgerResponse(BaseModel):
    billing_period: str
    items: List[UsageLedgerEntryOut]
    total: int
    summary: UsageLedgerSummaryOut


class UsageReconcileResponse(BaseModel):
    expired_reservations_released: int
    duplicate_callbacks_ignored: int
    reconciled_at: str


class ResourceHealthRejectionsOut(BaseModel):
    rate_limited_429: int = 0
    enforcement_unavailable_503: int = 0
    quota_exceeded_429: int = 0


class ResourceHealthResponse(BaseModel):
    redis_healthy: bool
    fail_closed_active: bool
    rejection_counts: ResourceHealthRejectionsOut
    quota_races_prevented: int = 0
    active_stream_leases: int = 0
    expired_reservations_reconciled: int = 0
    provider_errors: int = 0


# ---------------------------------------------------------------------------
# Subscriptions, Stripe Billing, Entitlements & Budgets (NR-5.2-B)
# ---------------------------------------------------------------------------


class PlanFeaturesOut(BaseModel):
    sso_oidc: bool
    scim: bool
    scheduled_reports: bool
    custom_budgets: bool


class PlanEntitlementOut(BaseModel):
    plan_tier: str
    display_name: str
    unit_amount_minor: int
    currency: str = "usd"
    monthly_tokens: int
    monthly_billable_units: int
    max_databases: int
    features: PlanFeaturesOut


class PlansCatalogResponse(BaseModel):
    plan_version: int
    currency: str = "usd"
    plans: List[PlanEntitlementOut]


class SubscriptionOut(BaseModel):
    id: int
    tenant_id: int
    stripe_id: Optional[str] = None
    stripe_customer_id: Optional[str] = None
    stripe_price_id: Optional[str] = None
    plan_tier: str
    plan_version: int = 1
    status: str
    checkout_mode: Optional[str] = None
    currency: str = "usd"
    unit_amount_minor: int = 0
    cancel_at_period_end: bool = False
    current_period_end: Optional[datetime] = None
    grace_period_ends_at: Optional[datetime] = None
    created_at: datetime
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class CheckoutSessionRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    plan_tier: Literal["pro", "enterprise"]
    success_url: str = Field(..., min_length=1, max_length=1000)
    cancel_url: str = Field(..., min_length=1, max_length=1000)
    idempotency_key: Optional[str] = Field(default=None, max_length=255)


class CheckoutSessionOut(BaseModel):
    checkout_session_id: str
    checkout_url: str
    plan_tier: str
    unit_amount_minor: int
    currency: str = "usd"
    mode: Literal["test", "live"]
    gateway_mode: Literal["sandbox", "stripe_test", "stripe_live"] = "sandbox"


class CheckoutSessionConfirmRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=1, max_length=512)


class CheckoutSessionConfirmOut(BaseModel):
    status: Literal["activated", "already_active", "pending"]
    plan_tier: str
    checkout_mode: str
    invoice_id: Optional[int] = None
    receipt_number: Optional[str] = None
    subscription: SubscriptionOut


class SubscriptionCancelRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    immediate: bool = False
    reason: Optional[str] = Field(default=None, max_length=500)


class SubscriptionLifecycleOut(BaseModel):
    plan_tier: str
    status: str
    cancel_at_period_end: bool
    current_period_end: Optional[datetime] = None
    checkout_mode: Optional[str] = None


class SandboxCheckoutCompleteRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(..., min_length=1, max_length=512)
    card_number: str = Field(..., min_length=4, max_length=32)
    cardholder_name: Optional[str] = Field(default=None, max_length=120)
    expiry: Optional[str] = Field(default=None, max_length=10)
    cvc: Optional[str] = Field(default=None, max_length=6)


class SandboxCheckoutCompleteOut(BaseModel):
    status: Literal["succeeded"]
    plan_tier: str
    invoice_id: int
    receipt_number: str
    redirect_url: str


class InvoiceReceiptOut(BaseModel):
    invoice_id: int
    receipt_number: str
    tenant_name: str
    plan_tier: str
    plan_display_name: str
    amount_due_minor: int
    amount_paid_minor: int
    currency: str
    status: str
    checkout_mode: str
    payment_method: Optional[str] = None
    transaction_id: Optional[str] = None
    billing_period_start: Optional[datetime] = None
    billing_period_end: Optional[datetime] = None
    created_at: datetime


class PortalSessionRequest(BaseModel):
    return_url: str = Field(..., min_length=1, max_length=1000)


class PortalSessionOut(BaseModel):
    portal_url: str
    mode: Literal["test", "live"]


class SubscriptionReconcileOut(BaseModel):
    plan_tier: str
    status: str
    downgraded_for_grace_expiry: bool
    reconciled_at: str


class TenantBudgetPolicyUpdate(BaseModel):
    monthly_budget_minor: Optional[int] = Field(default=None, ge=0)
    currency: str = Field(default="usd", min_length=3, max_length=10)
    hard_limit_action: Literal["reject", "downgrade_model", "alert_only"] = "alert_only"
    downgrade_provider: Optional[str] = Field(default=None, max_length=64)
    downgrade_model: Optional[str] = Field(default=None, max_length=128)
    warning_threshold_pct: int = Field(default=80, ge=1, le=100)


class TenantBudgetPolicyOut(BaseModel):
    tenant_id: int
    monthly_budget_minor: Optional[int] = None
    currency: str = "usd"
    hard_limit_action: Literal["reject", "downgrade_model", "alert_only"] = "alert_only"
    downgrade_provider: Optional[str] = None
    downgrade_model: Optional[str] = None
    warning_threshold_pct: int = 80
    measured_spend_minor: int = 0
    utilization_pct: float = 0.0
    budget_status: Literal["ok", "warning", "exceeded"] = "ok"


class InvoiceOut(BaseModel):
    id: int
    stripe_invoice_id: Optional[str] = None
    receipt_number: Optional[str] = None
    amount_due_minor: int = 0
    amount_paid_minor: int = 0
    currency: str = "usd"
    status: str
    billing_period_start: Optional[datetime] = None
    billing_period_end: Optional[datetime] = None
    hosted_invoice_url: Optional[str] = None
    failure_reason: Optional[str] = None
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class BillingOverviewResponse(BaseModel):
    subscription: SubscriptionOut
    entitlements: PlanEntitlementOut
    measured_spend_minor: int
    measured_tokens: int
    estimated_legacy_tokens: int
    billable_units_used: int
    billable_units_limit: int
    currency: str = "usd"
    payment_problem: Optional[str] = None
    cancellation_notice: Optional[str] = None
    budget_policy: TenantBudgetPolicyOut
    invoices: List[InvoiceOut]
    billing_mode: Literal["test", "live"]
    gateway_mode: Literal["sandbox", "stripe_test", "stripe_live"] = "sandbox"


# ---------------------------------------------------------------------------
# Tenant Multi-Provider BYOK & Privacy Routing
# ---------------------------------------------------------------------------

ALLOWED_BYOK_PROVIDERS = Literal[
    "azure",
    "gemini",
    "groq",
    "openai",
    "openrouter",
    "cloudflare",
    "sambanova",
    "mistral",
    "custom",
]


class TenantLLMSettingsUpdate(BaseModel):
    strict_privacy_mode: Optional[bool] = None
    byok_fallback_to_system: Optional[bool] = None


class TenantLLMProviderCreate(BaseModel):
    provider: ALLOWED_BYOK_PROVIDERS
    label: Optional[str] = Field(None, max_length=100)
    api_key: str = Field(..., min_length=1, max_length=2000)
    base_url: Optional[str] = Field(None, max_length=500)
    model: Optional[str] = Field(None, max_length=150)
    priority: int = Field(default=1, ge=1, le=100)
    is_enabled: bool = True


class TenantLLMProviderUpdate(BaseModel):
    provider: Optional[ALLOWED_BYOK_PROVIDERS] = None
    label: Optional[str] = Field(None, max_length=100)
    api_key: Optional[str] = Field(None, max_length=2000)
    base_url: Optional[str] = Field(None, max_length=500)
    model: Optional[str] = Field(None, max_length=150)
    priority: Optional[int] = Field(None, ge=1, le=100)
    is_enabled: Optional[bool] = None


class TenantLLMProviderResponse(BaseModel):
    id: int
    provider: str
    label: Optional[str] = None
    api_key_masked: str
    base_url: Optional[str] = None
    model: Optional[str] = None
    priority: int
    is_enabled: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TenantLLMConfigResponse(BaseModel):
    strict_privacy_mode: bool = False
    byok_fallback_to_system: bool = False
    providers: List[TenantLLMProviderResponse] = Field(default_factory=list)


class TenantLLMTestResponse(BaseModel):
    ok: bool
    provider: str
    model: Optional[str] = None
    latency_ms: float = 0.0
    error_category: Optional[str] = None


# ==========================================
# AI Credentials (BYOK) — key-source choice and key management
# ==========================================

AICredentialScope = Literal["org", "me"]


class AICredentialModeUpdate(BaseModel):
    scope: AICredentialScope
    mode: Literal["system", "own", "inherit"]
    byok_fallback_to_system: Optional[bool] = None
    strict_privacy_mode: Optional[bool] = None


class AICredentialValidateRequest(BaseModel):
    provider: ALLOWED_BYOK_PROVIDERS
    api_key: str = Field(..., min_length=8, max_length=2000)
    base_url: Optional[str] = Field(None, max_length=500)
    model: Optional[str] = Field(None, max_length=150)


class AICredentialCreate(AICredentialValidateRequest):
    scope: AICredentialScope = "me"
    label: Optional[str] = Field(None, max_length=100)
    priority: int = Field(default=1, ge=1, le=100)
    make_default: bool = False


class AICredentialUpdate(BaseModel):
    label: Optional[str] = Field(None, min_length=1, max_length=100)
    status: Optional[Literal["active", "paused"]] = None
    priority: Optional[int] = Field(None, ge=1, le=100)
    is_default: Optional[bool] = None


# ==========================================
# FE-0.1-A-T01: Platform Governance & Knowledge Gap Contracts
# ==========================================

TenantStatus = Literal["active", "suspended"]


class TenantGovernanceStatus(BaseModel):
    tenant_id: int
    status: TenantStatus = "active"
    suspended_at: Optional[datetime] = None
    suspended_reason: Optional[str] = None


class TenantQuotaOverrideUpsert(BaseModel):
    monthly_query_limit: Optional[int] = Field(default=None, ge=0)
    monthly_voice_minutes_limit: Optional[int] = Field(default=None, ge=0)
    max_databases: Optional[int] = Field(default=None, ge=0)
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        if not v or not v.strip():
            raise ValueError("A non-empty operator reason is required")
        return v.strip()


class TenantQuotaOverrideResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    monthly_query_limit: Optional[int] = None
    monthly_voice_minutes_limit: Optional[int] = None
    max_databases: Optional[int] = None
    reason: str
    updated_by_user_id: Optional[int] = None
    updated_at: Optional[datetime] = None


class PlatformAuditLogResponse(BaseModel):
    """Operator accountability record. Carries no tenant content fields by design."""
    model_config = ConfigDict(from_attributes=True)

    id: int
    actor_user_id: Optional[int] = None
    actor_email: Optional[str] = None
    action: str
    target_tenant_id: Optional[int] = None
    target_resource: Optional[str] = None
    reason: str
    metadata_json: Optional[Dict[str, Any]] = None
    created_at: Optional[datetime] = None


# ==========================================
# FE-1.1-A: Platform Superadmin Console Contracts
# (aggregates only — never tenant chat, SQL, document content, or key material)
# ==========================================

PlatformAdminAction = Literal[
    "tenant.suspend",
    "tenant.reactivate",
    "tenant.quota_override",
    "tenant.revoke_keys",
    "tenant.rebuild_index",
    "tenant.user_revoke_sessions",
    "tenant.plan_update",
    "team.member_created",
    "team.role_updated",
    "team.deactivated",
    "team.reactivated",
    "team.password_reset",
    "team.revoke_sessions",
    "platform.announcement_create",
    "platform.announcement_update",
]


class AdminActionRequest(BaseModel):
    """Every superadmin mutation must carry a non-blank operator reason."""
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        if not v or not v.strip() or len(v.strip()) < 3:
            raise ValueError("A non-empty operator reason is required")
        return v.strip()


class AdminTenantLimits(BaseModel):
    plan: Optional[str] = None
    token_limit: int
    billable_units_limit: int
    monthly_query_limit: Optional[int] = None
    monthly_voice_minutes_limit: Optional[int] = None
    max_databases: Optional[int] = None
    quota_source: str


class AdminTenantPeriodUsage(BaseModel):
    tokens: int
    billable_units: int
    cost_usd: float
    queries: int
    voice_minutes: int = 0


class AdminTenantQuotaRemaining(BaseModel):
    queries_remaining: Optional[int] = None
    billable_units_remaining: int = 0
    tokens_remaining: int = 0
    databases_remaining: Optional[int] = None
    voice_minutes_remaining: Optional[int] = None


class AdminTenantCounts(BaseModel):
    users: int
    databases: int
    documents: int
    active_api_keys: int
    enabled_widget_keys: int
    total_queries: int


class AdminTenantDetail(BaseModel):
    id: int
    company: str
    status: TenantStatus
    suspended_at: Optional[datetime] = None
    suspended_reason: Optional[str] = None
    created_at: Optional[datetime] = None
    billing_period: str
    limits: AdminTenantLimits
    period_usage: AdminTenantPeriodUsage
    quota_remaining: AdminTenantQuotaRemaining
    usage_percent: int
    counts: AdminTenantCounts
    acquisition_source: Optional[str] = None
    acquisition_medium: Optional[str] = None
    acquisition_campaign: Optional[str] = None
    acquisition_referrer: Optional[str] = None
    acquisition_landing_path: Optional[str] = None


class AcquisitionTelemetryTotals(BaseModel):
    unique_visitors: int
    pageviews: int
    tool_runs: int
    cta_clicks: int
    signups: int
    visitor_to_signup_rate_pct: float


class AcquisitionDailyPoint(BaseModel):
    date: str
    unique_visitors: int
    pageviews: int
    signups: int


class AcquisitionSourceRow(BaseModel):
    source: str
    visitors: int
    pageviews: int
    signups: int


class AcquisitionPathRow(BaseModel):
    path: str
    visitors: int
    pageviews: int


class AcquisitionRecentSignup(BaseModel):
    tenant_id: int
    tenant_name: str
    created_at: Optional[datetime] = None
    source: Optional[str] = None
    medium: Optional[str] = None
    campaign: Optional[str] = None
    referrer: Optional[str] = None
    landing_path: Optional[str] = None


class AcquisitionTelemetryResponse(BaseModel):
    days: int
    totals: AcquisitionTelemetryTotals
    daily_series: List[AcquisitionDailyPoint]
    top_sources: List[AcquisitionSourceRow]
    top_paths: List[AcquisitionPathRow]
    recent_signups: List[AcquisitionRecentSignup]


class AdminTenantUserItem(BaseModel):
    id: int
    email: str
    full_name: Optional[str] = None
    role: Optional[str] = None
    is_active: bool = True
    is_verified: bool = False
    created_at: Optional[datetime] = None


class AdminTenantBillingResponse(BaseModel):
    tenant_id: int
    plan_tier: str
    plan_display_name: str
    subscription_status: Optional[str] = None
    current_period_end: Optional[datetime] = None
    grace_period_ends_at: Optional[datetime] = None
    cancel_at_period_end: bool = False
    checkout_mode: Optional[str] = None
    quota_source: str
    billing_period: str
    period_cost_usd: float = 0.0
    period_tokens: int = 0
    period_billable_units: int = 0


class AdminTenantPlanUpdateRequest(BaseModel):
    plan_tier: Optional[Literal["starter", "pro", "enterprise"]] = None
    extend_trial_days: Optional[int] = Field(default=None, ge=1, le=90)
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        if not v or not v.strip() or len(v.strip()) < 3:
            raise ValueError("A non-empty operator reason is required")
        return v.strip()

    @model_validator(mode="after")
    def _require_change(self) -> "AdminTenantPlanUpdateRequest":
        if self.plan_tier is None and self.extend_trial_days is None:
            raise ValueError("Provide plan_tier and/or extend_trial_days")
        return self


class AdminConnectorFailureSummary(BaseModel):
    sync_run_id: int
    installation_id: int
    provider: str
    status: str
    error_summary: Optional[str] = None
    started_at: Optional[datetime] = None


class AdminTenantDiagnosticsResponse(BaseModel):
    failed_connector_syncs_7d: int = 0
    recent_connector_failures: List[AdminConnectorFailureSummary] = []
    failed_queries_7d: int = 0
    open_voice_escalations: int = 0
    active_databases: int = 0
    total_documents: int = 0


class AdminSessionRevokeResult(BaseModel):
    user_id: int
    tenant_id: Optional[int] = None
    token_version: int
    audit_log_id: int


class PlatformAnnouncementCreate(BaseModel):
    title: str = Field(..., min_length=2, max_length=160)
    message: str = Field(..., min_length=3, max_length=2000)
    severity: Literal["info", "warning", "maintenance"] = "info"
    is_active: bool = True
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("title", "message", "reason")
    @classmethod
    def _non_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if not stripped:
            raise ValueError("Field cannot be blank")
        return stripped


class PlatformAnnouncementUpdate(BaseModel):
    title: Optional[str] = Field(default=None, min_length=2, max_length=160)
    message: Optional[str] = Field(default=None, min_length=3, max_length=2000)
    severity: Optional[Literal["info", "warning", "maintenance"]] = None
    is_active: Optional[bool] = None
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("reason")
    @classmethod
    def _reason_non_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if len(stripped) < 3:
            raise ValueError("A non-empty operator reason is required")
        return stripped


class PlatformAnnouncementResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    message: str
    severity: str
    is_active: bool
    starts_at: Optional[datetime] = None
    ends_at: Optional[datetime] = None
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AdminTenantStatusResult(BaseModel):
    tenant_id: int
    status: TenantStatus
    changed: bool
    suspended_at: Optional[datetime] = None
    audit_log_id: int


class AdminQuotaOverrideResult(BaseModel):
    override: TenantQuotaOverrideResponse
    audit_log_id: int


class AdminRevokeKeysResult(BaseModel):
    tenant_id: int
    api_keys_revoked: int
    widget_keys_disabled: int
    audit_log_id: int


class AdminRebuildIndexResult(BaseModel):
    tenant_id: int
    documents_queued: int
    dispatch: Literal["celery", "background", "none"]
    audit_log_id: int


class LlmKeyHealth(BaseModel):
    masked_key: str
    provider: Optional[str] = None
    success: int
    rate_limited: int
    failures: int
    in_cooldown: bool
    cooldown_remaining_sec: int


class LlmKeysSummary(BaseModel):
    total_tracked: int
    active: int
    in_cooldown: int
    details: List[LlmKeyHealth]


class LlmGatewaySnapshot(BaseModel):
    total_requests: int
    total_tokens: Dict[str, int]
    latency_ms: Dict[str, float]
    ttft_ms: Dict[str, float]
    error_count: int
    error_rate: float
    errors_by_status: Dict[str, int]
    requests_by_tier: Dict[str, int]
    requests_by_provider: Dict[str, int]
    keys: LlmKeysSummary


class DailyCostPoint(BaseModel):
    date: str
    tokens: int
    cost_usd: float


class LlmTelemetryResponse(BaseModel):
    gateway: LlmGatewaySnapshot
    daily_usage: List[DailyCostPoint]
    period_cost_usd: float
    period_tokens: int
    billing_period: str


class AdminAuditLogPage(BaseModel):
    items: List[PlatformAuditLogResponse]
    total: int
    limit: int
    offset: int


class PlatformOverviewTenants(BaseModel):
    total: int = 0
    active: int = 0
    trialing: int = 0
    suspended: int = 0


class PlatformOverviewCapabilities(BaseModel):
    total_enabled: int = 0
    databases: int = 0
    widgets: int = 0
    voice_configs: int = 0
    connectors: int = 0


class PlatformOverviewCountCard(BaseModel):
    count: int = 0


class PlatformOverviewOperationalAlerts(BaseModel):
    total: int = 0
    llm_keys_in_cooldown: int = 0
    failed_connector_syncs: int = 0


class PlatformOverviewSuspendedOrCancelled(BaseModel):
    total: int = 0
    suspended: int = 0
    cancelled: int = 0


class PlatformOverviewResponse(BaseModel):
    tenants: PlatformOverviewTenants
    capabilities: PlatformOverviewCapabilities
    new_this_month: PlatformOverviewCountCard
    billing_attention_30d: PlatformOverviewCountCard
    near_quota_limit: PlatformOverviewCountCard
    operational_alerts: PlatformOverviewOperationalAlerts
    suspended_or_cancelled: PlatformOverviewSuspendedOrCancelled


class PlatformTeamMemberOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: EmailStr
    full_name: Optional[str] = None
    platform_role: PlatformRole
    is_active: bool
    created_at: Optional[datetime] = None

    @model_validator(mode="before")
    @classmethod
    def _derive_legacy_platform_role(cls, data: Any) -> Any:
        if isinstance(data, dict):
            if data.get("platform_role") is None and data.get("is_platform_admin"):
                return {**data, "platform_role": "superadmin"}
            return data
        if getattr(data, "platform_role", None) is None and getattr(data, "is_platform_admin", False):
            return {
                "id": getattr(data, "id"),
                "email": getattr(data, "email"),
                "full_name": getattr(data, "full_name", None),
                "platform_role": "superadmin",
                "is_active": getattr(data, "is_active", True),
                "created_at": getattr(data, "created_at", None),
            }
        return data


class PlatformTeamCreateRequest(BaseModel):
    email: EmailStr
    full_name: str = Field(..., min_length=1, max_length=255)
    platform_role: PlatformRole
    password: Optional[str] = None
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def _full_name_not_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if not stripped:
            raise ValueError("Full name is required")
        return stripped

    @field_validator("password")
    @classmethod
    def _password_min_length(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if len(stripped) < 3:
            raise ValueError("A non-empty operator reason is required")
        return stripped


class PlatformTeamCreateResponse(BaseModel):
    member: PlatformTeamMemberOut
    temporary_password: Optional[str] = None
    email_sent: bool = False


class PlatformTeamUpdateRequest(BaseModel):
    platform_role: Optional[PlatformRole] = None
    is_active: Optional[bool] = None
    full_name: Optional[str] = None
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("full_name")
    @classmethod
    def _full_name_not_blank(cls, v: Optional[str]) -> Optional[str]:
        if v is None:
            return None
        stripped = v.strip()
        if not stripped:
            raise ValueError("Full name cannot be blank")
        return stripped

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if len(stripped) < 3:
            raise ValueError("A non-empty operator reason is required")
        return stripped


class PlatformTeamResetPasswordRequest(BaseModel):
    password: Optional[str] = None
    reason: str = Field(..., min_length=3, max_length=2000)

    @field_validator("password")
    @classmethod
    def _password_min_length(cls, v: Optional[str]) -> Optional[str]:
        if v is not None and len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, v: str) -> str:
        stripped = (v or "").strip()
        if len(stripped) < 3:
            raise ValueError("A non-empty operator reason is required")
        return stripped


class PlatformTeamResetPasswordResponse(BaseModel):
    temporary_password: str


KnowledgeGapChannel =Literal["dashboard", "widget", "voice"]
KnowledgeGapReason = Literal["abstained", "unsupported", "unverified", "escalated_to_human"]
KnowledgeGapVisibility = Literal["internal", "public"]
KnowledgeGapStatus = Literal["open", "resolved", "dismissed"]


class KnowledgeGapResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    normalized_hash: str
    scrubbed_question: str
    source_channel: KnowledgeGapChannel
    capture_reason: KnowledgeGapReason
    visibility: KnowledgeGapVisibility
    occurrence_count: int
    status: KnowledgeGapStatus
    curated_answer: Optional[str] = None
    resolved_document_id: Optional[int] = None
    resolved_by_user_id: Optional[int] = None
    last_seen_at: Optional[datetime] = None
    resolved_at: Optional[datetime] = None


class KnowledgeGapListResponse(BaseModel):
    items: List[KnowledgeGapResponse]
    total: int
    limit: int
    offset: int


class KnowledgeGapResolveRequest(BaseModel):
    answer_markdown: str = Field(..., min_length=1, max_length=20000)
    visibility: KnowledgeGapVisibility
    question_override: Optional[str] = Field(default=None, max_length=2000)

    @field_validator("answer_markdown")
    @classmethod
    def _answer_not_blank(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("answer_markdown must not be blank")
        return value


class KnowledgeGapVisibilityUpdate(BaseModel):
    visibility: KnowledgeGapVisibility


class KnowledgeGapResolveResponse(BaseModel):
    gap: KnowledgeGapResponse
    document_id: int
    index_status: str


# ==========================================
# FE-3: Pluggable Connectors & Shopify
# ==========================================


class ShopifyConnectRequest(BaseModel):
    shop_domain: str
    access_token: str
    webhook_secret: Optional[str] = None
    use_fixture: bool = False


class ConnectorSyncRunResponse(BaseModel):
    id: int
    installation_id: int
    sync_type: str
    status: str
    records_synced: int
    error_detail: Optional[str] = None
    started_at: datetime
    finished_at: Optional[datetime] = None

    class Config:
        from_attributes = True


class ConnectorInstallationResponse(BaseModel):
    id: int
    tenant_id: int
    provider: str
    external_account_id: str
    status: str
    database_connection_id: Optional[int] = None
    token_suffix: Optional[str] = None
    last_sync_at: Optional[datetime] = None
    created_at: datetime
    last_run: Optional[ConnectorSyncRunResponse] = None

    class Config:
        from_attributes = True



# ── Phase FE-4: Dual-Channel AI Voice Support & Escalations ──────────────────

class VoiceConfigUpsert(BaseModel):
    widget_key_id: int
    enabled: bool = False
    web_voice_enabled: bool = True
    twilio_enabled: bool = False
    twilio_phone_number: Optional[str] = Field(default=None, max_length=32)
    forwarding_phone_number: Optional[str] = Field(default=None, max_length=32)
    greeting_text: Optional[str] = None
    voice_name: str = Field(default="en-US-AriaNeural", max_length=64)


class VoiceOption(BaseModel):
    """One voice the organization can pick (services/voice/voices.py)."""
    id: str
    label: str
    gender: str
    description: str


class VoicePreviewRequest(BaseModel):
    voice_name: str = Field(..., min_length=1, max_length=64)
    # What the sample says; empty means a short default line.
    text: Optional[str] = Field(default=None, max_length=200)


class VoiceTestCallRequest(BaseModel):
    widget_key_id: int
    # The phone to ring, in international form (e.g. +92...). Spaces and dashes are allowed.
    to_number: str = Field(..., min_length=8, max_length=32)


class VoiceTestCallResponse(BaseModel):
    call_sid: str
    status: str
    to_masked: str


class VoiceConfigResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    widget_key_id: int
    enabled: bool
    web_voice_enabled: bool
    twilio_enabled: bool
    twilio_phone_number: Optional[str] = None
    forwarding_phone_number: Optional[str] = None
    greeting_text: Optional[str] = None
    voice_name: str
    created_at: datetime
    updated_at: datetime


class WidgetVoiceConfigResponse(BaseModel):
    voice_enabled: bool
    web_voice_enabled: bool
    greeting_text: Optional[str] = None
    voice_name: str = "en-US-AriaNeural"


class VoiceCallTurnResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    session_id: int
    role: str
    transcript_masked: str
    citations_json: Optional[List[Dict[str, Any]]] = None
    tool_calls_json: Optional[List[Dict[str, Any]]] = None
    grounding_status: Optional[str] = None
    created_at: datetime


class VoiceCallSessionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    widget_key_id: Optional[int] = None
    channel: str
    provider_engine: str
    external_call_sid: Optional[str] = None
    caller_identifier_masked: Optional[str] = None
    status: str
    duration_seconds: int
    summary_text: Optional[str] = None
    started_at: datetime
    ended_at: Optional[datetime] = None
    turns: Optional[List[VoiceCallTurnResponse]] = None


class SupportEscalationMessageCreate(BaseModel):
    content: str = Field(..., min_length=1, max_length=4000)


class SupportEscalationMessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    escalation_id: int
    tenant_id: int
    sender_role: str
    sender_user_id: Optional[int] = None
    content_masked: str
    created_at: datetime
    delivery_status: Optional[str] = None


class SupportEscalationResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    voice_session_id: Optional[int] = None
    widget_session_id: Optional[str] = None
    external_thread_id: Optional[str] = None
    channel: str
    status: str
    summary_text: str
    assigned_user_id: Optional[int] = None
    created_at: datetime
    resolved_at: Optional[datetime] = None
    messages: Optional[List[SupportEscalationMessageResponse]] = None


# --- SI-1: OAuth MCP Server/Client & BYOK Evaluation Matrix ---

McpScopeLiteral = Literal[
    "mcp:sql:read",
    "mcp:rag:read",
    "mcp:glossary:read",
    "mcp:insights:read",
]


class McpTokenCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    scopes: List[McpScopeLiteral] = Field(..., min_length=1)
    expires_in_days: int = Field(default=30, ge=1, le=365)
    code_challenge: Optional[str] = Field(default=None, max_length=128)
    code_challenge_method: Optional[Literal["S256"]] = None


class McpTokenResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    user_id: int
    name: str
    token_prefix: str
    scopes_json: List[str] = Field(default_factory=list)
    last_used_at: Optional[datetime] = None
    expires_at: Optional[datetime] = None
    revoked_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class McpTokenIssuedResponse(McpTokenResponse):
    token: str


class McpExternalServerCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    endpoint_url: str = Field(..., min_length=8, max_length=500)
    auth_header: Optional[str] = Field(default=None, max_length=2000)
    allowed_tools: List[str] = Field(default_factory=list)
    timeout_seconds: int = Field(default=10, ge=1, le=10)
    enabled: bool = True


class McpExternalServerResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    name: str
    endpoint_url: str
    has_auth_header: bool = False
    enabled: bool = True
    allowed_tools_json: Optional[List[str]] = None
    timeout_seconds: int = 10
    last_health_check_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class EvaluationMatrixCandidate(BaseModel):
    provider: str = Field(..., min_length=1, max_length=64)
    model: str = Field(..., min_length=1, max_length=128)
    key_source: Literal["system", "own"] = "system"


class EvaluationMatrixRunCreate(BaseModel):
    dataset_id: int
    prompt_version_id: int
    name: str = Field(..., min_length=1, max_length=160)
    candidates: List[EvaluationMatrixCandidate] = Field(..., min_length=2, max_length=4)
    baseline_run_id: Optional[int] = None
    execution_mode: str = "auto"


class EvaluationMatrixRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    dataset_id: int
    prompt_version_id: int
    name: str
    status: str
    baseline_run_id: Optional[int] = None
    candidates_json: Optional[List[Dict[str, Any]]] = None
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None


class PreflightCheckRequest(BaseModel):
    dataset_id: int
    prompt_version_id: int
    term_name: Optional[str] = None
    term_definition: Optional[str] = None
    sql_expression: Optional[str] = None
    join_expression: Optional[str] = None
    baseline_run_id: Optional[int] = None
    candidate_model_name: str = "default"


class PreflightCheckResponse(BaseModel):
    passed: bool
    regressed_case_ids: List[int] = Field(default_factory=list)
    baseline_ex: float = 0.0
    candidate_ex: float = 0.0
    message: str = ""


# ── SI-2: RLS/CLS Policies, User Attributes, Dry-Run Preview & PHI Packs ────

class RowAccessPolicyCreate(BaseModel):
    database_id: int
    table_name: str = Field(..., min_length=1, max_length=255)
    column_name: str = Field(..., min_length=1, max_length=255)
    attribute_key: str = Field(..., min_length=1, max_length=128)
    operator: Literal["eq", "in"] = "in"
    bypass_roles_json: Optional[List[str]] = None
    enabled: bool = True


class RowAccessPolicyUpdate(BaseModel):
    table_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    column_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    attribute_key: Optional[str] = Field(default=None, min_length=1, max_length=128)
    operator: Optional[Literal["eq", "in"]] = None
    bypass_roles_json: Optional[List[str]] = None
    enabled: Optional[bool] = None


class RowAccessPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    database_id: int
    table_name: str
    column_name: str
    attribute_key: str
    operator: str
    bypass_roles_json: Optional[List[str]] = None
    enabled: bool
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ColumnAccessPolicyCreate(BaseModel):
    database_id: int
    table_name: str = Field(..., min_length=1, max_length=255)
    column_name: str = Field(..., min_length=1, max_length=255)
    allowed_roles_json: Optional[List[str]] = None
    action: Literal["deny", "mask"] = "deny"
    enabled: bool = True


class ColumnAccessPolicyUpdate(BaseModel):
    table_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    column_name: Optional[str] = Field(default=None, min_length=1, max_length=255)
    allowed_roles_json: Optional[List[str]] = None
    action: Optional[Literal["deny", "mask"]] = None
    enabled: Optional[bool] = None


class ColumnAccessPolicyOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    database_id: int
    table_name: str
    column_name: str
    allowed_roles_json: Optional[List[str]] = None
    action: str
    enabled: bool
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class PolicyDryRunPreviewRequest(BaseModel):
    database_id: int
    sql: str = Field(..., min_length=1, max_length=20000)
    subject_role: Optional[str] = None
    subject_attributes: Optional[Dict[str, Any]] = None
    dialect: Optional[str] = None


class PolicyDryRunPreviewResponse(BaseModel):
    allowed: bool
    rewritten_sql: Optional[str] = None
    injected_predicates: List[str] = Field(default_factory=list)
    blocked_columns: List[str] = Field(default_factory=list)
    masked_columns: List[str] = Field(default_factory=list)
    expanded_wildcards: List[str] = Field(default_factory=list)
    error: Optional[str] = None


class UserRlsAttributesUpdate(BaseModel):
    rls_attributes_json: Dict[str, Any] = Field(default_factory=dict)


class PiiRedactionRulesUpdate(BaseModel):
    healthcare_phi: bool = False
    fintech: bool = False


class PiiRedactionRulesOut(BaseModel):
    healthcare_phi: bool = False
    fintech: bool = False


# ============================================================
# SI-3: Governed Action Engine, HITL Approvals & CRM Connectors
# ============================================================

ActionMode = Literal["auto_execute", "require_human_approval", "deny"]
ApprovalStatus = Literal["pending", "approved", "rejected", "expired"]


class ActionPolicyBase(BaseModel):
    provider: str = Field(..., min_length=1, max_length=64)
    mode: ActionMode = "require_human_approval"
    max_auto_amount: Optional[float] = Field(default=None, ge=0.0)
    min_confidence: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    allowed_channels_json: Optional[List[str]] = None
    webhook_url: Optional[str] = Field(default=None, max_length=1024)
    enabled: bool = True


class ActionPolicyCreate(ActionPolicyBase):
    action_name: str = Field(..., min_length=1, max_length=128)
    webhook_secret: Optional[str] = Field(default=None, max_length=512)


class ActionPolicyUpdate(ActionPolicyBase):
    webhook_secret: Optional[str] = Field(default=None, max_length=512)


class ActionPolicyOut(ActionPolicyBase):
    id: int
    tenant_id: int
    action_name: str
    has_webhook_secret: bool = False
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ActionExecuteRequest(BaseModel):
    action_name: str = Field(..., min_length=1, max_length=128)
    arguments: Dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str = Field(..., min_length=1, max_length=255)
    installation_id: Optional[int] = None
    confidence_score: Optional[float] = Field(default=None, ge=0.0, le=1.0)
    transcript_excerpt: Optional[str] = Field(default=None, max_length=8000)
    conversation_id: Optional[int] = None
    escalation_id: Optional[int] = None
    target: Optional[str] = Field(default=None, max_length=128)


class ActionExecuteResponse(BaseModel):
    ok: bool
    status: str
    action_name: str
    provider: str
    idempotency_key: str
    replayed_cached: bool = False
    external_reference: Optional[str] = None
    approval_request_id: Optional[int] = None
    ledger_id: Optional[int] = None
    data: Dict[str, Any] = Field(default_factory=dict)
    message: str = ""


class ActionApprovalRequestOut(BaseModel):
    id: int
    tenant_id: int
    ledger_id: int
    installation_id: Optional[int] = None
    action_name: str
    provider: str
    arguments_json: Dict[str, Any]
    amount_usd: Optional[float] = None
    confidence_score: Optional[float] = None
    channel: Optional[str] = None
    transcript_excerpt: Optional[str] = None
    conversation_id: Optional[int] = None
    escalation_id: Optional[int] = None
    status: str
    ledger_status: Optional[str] = None
    approver_id: Optional[int] = None
    decision_reason: Optional[str] = None
    expires_at: Optional[datetime] = None
    decided_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None

    model_config = ConfigDict(from_attributes=True)


class ActionApprovalDecisionRequest(BaseModel):
    decision_reason: Optional[str] = Field(default=None, max_length=1000)


class GenericConnectorConnectRequest(BaseModel):
    account_identifier: str = Field(..., min_length=1, max_length=255)
    access_token: str = Field(..., min_length=1, max_length=2048)
    email: Optional[str] = Field(default=None, max_length=255)
    instance_url: Optional[str] = Field(default=None, max_length=1024)
    webhook_secret: Optional[str] = Field(default=None, max_length=512)
    display_name: Optional[str] = Field(default=None, max_length=255)


# --- SI-4: Workplace & Messaging Channels ---

ChannelProviderLiteral = Literal["slack", "teams", "whatsapp"]


class ChannelInstallationCreate(BaseModel):
    provider: ChannelProviderLiteral
    display_name: Optional[str] = Field(default=None, max_length=128)
    workspace_id: Optional[str] = Field(default=None, max_length=128)
    bot_app_id: Optional[str] = Field(default=None, max_length=128)
    bot_token: Optional[str] = Field(default=None, max_length=2048)
    signing_secret: Optional[str] = Field(default=None, max_length=1024)
    verify_token: Optional[str] = Field(default=None, max_length=255)
    default_channel_id: Optional[str] = Field(default=None, max_length=128)
    default_widget_key_id: Optional[int] = None
    service_url: Optional[str] = Field(default=None, max_length=512)
    config_json: Optional[Dict[str, Any]] = None
    enabled: bool = True


class ChannelInstallationUpdate(BaseModel):
    display_name: Optional[str] = Field(default=None, max_length=128)
    workspace_id: Optional[str] = Field(default=None, max_length=128)
    bot_app_id: Optional[str] = Field(default=None, max_length=128)
    bot_token: Optional[str] = Field(default=None, max_length=2048)
    signing_secret: Optional[str] = Field(default=None, max_length=1024)
    verify_token: Optional[str] = Field(default=None, max_length=255)
    default_channel_id: Optional[str] = Field(default=None, max_length=128)
    default_widget_key_id: Optional[int] = None
    service_url: Optional[str] = Field(default=None, max_length=512)
    config_json: Optional[Dict[str, Any]] = None
    enabled: Optional[bool] = None


class ChannelInstallationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    provider: str
    display_name: Optional[str] = None
    workspace_id: Optional[str] = None
    bot_app_id: Optional[str] = None
    has_bot_token: bool = False
    has_signing_secret: bool = False
    verify_token: Optional[str] = None
    default_channel_id: Optional[str] = None
    default_widget_key_id: Optional[int] = None
    service_url: Optional[str] = None
    config_json: Optional[Dict[str, Any]] = None
    enabled: bool = True
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class ChannelUserBindingCreate(BaseModel):
    provider: ChannelProviderLiteral
    external_user_id: str = Field(..., min_length=1, max_length=128)
    external_email: Optional[str] = Field(default=None, max_length=255)
    user_id: int
    installation_id: Optional[int] = None
    verified_via: Literal["admin", "verified_email", "oauth"] = "admin"
    is_active: bool = True


class ChannelUserBindingOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    installation_id: Optional[int] = None
    provider: str
    external_user_id: str
    external_email: Optional[str] = None
    user_id: int
    verified_via: str
    is_active: bool
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


# ==========================================
# SI-5.1-A-T01: Live Knowledge Sync & Source ACL Schemas
# ==========================================

KnowledgeSourceProviderLiteral = Literal[
    "google_drive",
    "sharepoint",
    "notion",
    "confluence",
    "s3",
]


class KnowledgeSourceCreate(BaseModel):
    provider: KnowledgeSourceProviderLiteral
    display_name: str = Field(..., min_length=1, max_length=128)
    external_workspace_id: Optional[str] = Field(default=None, max_length=255)
    credentials: Optional[Dict[str, Any]] = None
    config_json: Optional[Dict[str, Any]] = None
    enabled: bool = True


class KnowledgeSourceResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    provider: str
    display_name: str
    external_workspace_id: Optional[str] = None
    has_credentials: bool = False
    config_json: Optional[Dict[str, Any]] = None
    delta_cursor: Optional[Dict[str, Any]] = None
    sync_status: str = "idle"
    last_synced_at: Optional[datetime] = None
    last_error: Optional[str] = None
    documents_synced_count: int = 0
    enabled: bool = True
    created_by_user_id: Optional[int] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class KnowledgeSourceSyncResponse(BaseModel):
    status: str
    source_id: int
    documents_upserted: int = 0
    documents_acl_updated: int = 0
    documents_deleted: int = 0
    documents_skipped: int = 0
    acl_principals_synced: int = 0
    reason: Optional[str] = None
    error: Optional[str] = None


# ==========================================
# SI-6.1-A-T01: Embeddable BI SDK & Semantic YAML Schemas
# ==========================================

class EmbedKeyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)
    allowed_origins: List[str] = Field(..., min_length=1)
    database_id: Optional[int] = None
    allowed_dashboard_ids: Optional[List[int]] = None
    required_rls_claims: List[str] = Field(default_factory=list)
    appearance: Optional[Dict[str, Any]] = None
    rate_limit_per_min: int = Field(default=60, ge=1, le=6000)


class EmbedKeyUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=1, max_length=128)
    allowed_origins: Optional[List[str]] = None
    database_id: Optional[int] = None
    allowed_dashboard_ids: Optional[List[int]] = None
    required_rls_claims: Optional[List[str]] = None
    appearance: Optional[Dict[str, Any]] = None
    enabled: Optional[bool] = None
    rate_limit_per_min: Optional[int] = Field(default=None, ge=1, le=6000)


class EmbedKeyResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    tenant_id: int
    name: str
    key_prefix: str
    embed_key: Optional[str] = None  # Returned ONLY once on creation
    allowed_origins: List[str] = Field(default_factory=list)
    database_id: Optional[int] = None
    allowed_dashboard_ids: Optional[List[int]] = None
    required_rls_claims: List[str] = Field(default_factory=list)
    appearance: Optional[Dict[str, Any]] = None
    enabled: bool = True
    rate_limit_per_min: int = 60
    created_by_user_id: Optional[int] = None
    last_used_at: Optional[datetime] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class EmbedSessionCreateRequest(BaseModel):
    embed_key: Optional[str] = None
    origin: Optional[str] = None
    rls_context: Dict[str, Any] = Field(default_factory=dict)


class EmbedSessionResponse(BaseModel):
    session_token: str
    expires_in: int = 1800
    token_type: str = "Bearer"
    key_id: int
    database_id: Optional[int] = None
    appearance: Optional[Dict[str, Any]] = None
    show_branding: bool = True


class EmbedKpiQueryRequest(BaseModel):
    dashboard_id: Optional[int] = None
    limit: int = Field(default=12, ge=1, le=50)


class EmbedAskRequest(BaseModel):
    question: str = Field(..., min_length=1, max_length=2000)


class SemanticYamlImportRequest(BaseModel):
    yaml_content: str = Field(..., min_length=1, max_length=2_000_000)
    connection_id: Optional[int] = None


class SemanticYamlImportResponse(BaseModel):
    format: str = "osi_v1"
    term_count: int = 0
    join_count: int = 0
    created_terms: int = 0
    updated_terms: int = 0
    created_joins: int = 0
    updated_joins: int = 0
    sha256_digest: str
