"""Request and response models for the supported API."""

from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

DatePreset = Literal["today", "yesterday", "last_7d", "last_30d"]
SafetyMode = Literal["READ_ONLY", "DRY_RUN", "LIVE"]


class HealthResponse(BaseModel):
    status: Literal["ok"]
    service: str


class AuthUserResponse(BaseModel):
    id: int
    username: str
    role: Literal["ADMIN", "USER"]
    permissions: list[str]


class UserResponse(AuthUserResponse):
    is_active: bool
    created_by: int | None
    created_at: datetime
    updated_at: datetime


class UserListResponse(BaseModel):
    users: list[UserResponse]


class LoginRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=1, max_length=1024)

    @field_validator("username")
    @classmethod
    def username_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username must not be empty.")
        return cleaned


class CreateUserRequest(BaseModel):
    username: str = Field(min_length=1, max_length=64)
    password: str = Field(min_length=8, max_length=1024)

    @field_validator("username")
    @classmethod
    def username_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Username must not be empty.")
        return cleaned


class CredentialsUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    username: str | None = Field(default=None, min_length=1, max_length=64)
    password: str | None = Field(default=None, min_length=8, max_length=1024)
    target_user_id: int | None = Field(default=None, ge=1)

    @model_validator(mode="after")
    def credentials_must_be_present(self) -> "CredentialsUpdateRequest":
        if self.username is None and self.password is None:
            raise ValueError("At least one credential must be provided.")
        if self.username is not None:
            self.username = self.username.strip()
            if not self.username:
                raise ValueError("Username must not be empty.")
        return self


class SafetyStatus(BaseModel):
    safety_mode: SafetyMode
    configured_safety_mode: SafetyMode
    emergency_stop: bool
    database: dict[str, Any]
    secrets: dict[str, bool]


class EmergencyStopResponse(BaseModel):
    emergency_stop: bool
    safety_mode: Literal["READ_ONLY"]


class TrafficRuleUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool | None = None
    max_per_minute: int | None = Field(default=None, ge=1, le=100000)
    max_per_hour: int | None = Field(default=None, ge=1, le=1000000)


class TrafficPruneRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    days: int = Field(default=14, ge=1, le=3650)


class AccountToggleRequest(BaseModel):
    enabled: bool


class AccountToggleResponse(BaseModel):
    account_id: str
    enabled: bool


class SyncResponse(BaseModel):
    accounts_synced: int
    campaigns_saved: int
    message: str


class PageSyncResponse(BaseModel):
    pages_synced: int
    posts_synced: int
    comments_synced: int
    insights_synced: int
    meta_insights_returned: int = 0
    meta_insights_saved: int = 0
    message: str
    errors: list[dict[str, Any]] = Field(default_factory=list)


class PageMessageRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned


class PagePostPublishResponse(BaseModel):
    page_id: str
    post_id: str
    platform: Literal["FACEBOOK"]


class PageReplyResponse(BaseModel):
    comment_id: str
    replied: bool


class MessagingChannelVerifyRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    platform: Literal["WHATSAPP", "FACEBOOK", "INSTAGRAM"] = "WHATSAPP"
    external_account_id: str | None = Field(default=None, max_length=128)
    phone_number_id: str | None = Field(default=None, max_length=128)
    display_name: str | None = Field(default=None, max_length=255)


class MessagingSendRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    platform: Literal["WHATSAPP", "FACEBOOK", "INSTAGRAM"]
    recipient_id: str | None = Field(default=None, max_length=128)
    to_number: str | None = Field(default=None, max_length=128)
    text: str | None = Field(default=None, max_length=2000)
    message: str | None = Field(default=None, max_length=2000)
    template_name: str | None = Field(default=None, max_length=128)
    language_code: str | None = Field(default=None, max_length=32)
    channel_id: int | None = Field(default=None, ge=1)


class WhatsAppWebWebhookRequest(BaseModel):
    model_config = ConfigDict(extra="ignore")

    event_type: Literal["session_status", "inbound_message", "manual_reply"]
    session_id: str = Field(min_length=2, max_length=40)
    status: str | None = Field(default=None, max_length=32)
    phone_number: str | None = Field(default=None, max_length=32)
    last_error: str | None = Field(default=None, max_length=2000)
    message_id: str | None = Field(default=None, max_length=128)
    conversation_id: str | None = Field(default=None, max_length=128)
    text: str | None = Field(default=None, max_length=10000)
    message_type: Literal["text", "image", "video", "audio", "document"] = "text"
    media_filename: str | None = Field(default=None, max_length=255)
    media_mime: str | None = Field(default=None, max_length=128)
    timestamp: int | None = Field(default=None, ge=0)
    from_me: bool | None = None
    extracted_name: str | None = Field(default=None, max_length=255)
    extracted_product: str | None = Field(default=None, max_length=255)
    extracted_intent: str | None = Field(default=None, max_length=255)
    extracted_tone: str | None = Field(default=None, max_length=64)
    anomaly_flag: bool | None = None
    anomaly_reason: str | None = Field(default=None, max_length=2000)


class WhatsAppWebSendRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=2, max_length=40)
    phone_number: str = Field(min_length=7, max_length=16)
    text: str = Field(min_length=1, max_length=2000)

    @field_validator("phone_number")
    @classmethod
    def phone_number_must_be_valid(cls, value: str) -> str:
        cleaned = value.strip()
        digits = cleaned[1:] if cleaned.startswith("+") else cleaned
        if not digits.isdigit() or len(digits) not in range(7, 16):
            raise ValueError("Phone number must contain 7 to 15 digits.")
        return cleaned

    @field_validator("text")
    @classmethod
    def text_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message text must not be empty.")
        return cleaned


class WhatsAppWebCustomerUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    extracted_name: str | None = Field(default=None, max_length=255)
    last_product: str | None = Field(default=None, max_length=255)
    last_intent: str | None = Field(default=None, max_length=255)
    last_tone: str | None = Field(default=None, max_length=64)
    anomaly_flag: bool | None = None
    anomaly_reason: str | None = Field(default=None, max_length=2000)
    ai_paused: bool | None = None

    @model_validator(mode="after")
    def update_must_include_a_field(self) -> "WhatsAppWebCustomerUpdate":
        if not self.model_fields_set:
            raise ValueError("At least one customer field must be provided.")
        if "anomaly_flag" in self.model_fields_set and self.anomaly_flag is None:
            raise ValueError("Anomaly flag must be true or false.")
        return self


class WhatsAppWebSessionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    display_name: str | None = Field(default=None, max_length=100)
    admin_phone: str | None = Field(default=None, max_length=32)
    auto_reply_enabled: bool | None = None
    ai_system_prompt: str | None = Field(default=None, max_length=10000)
    debounce_seconds: int | None = Field(default=None, ge=0, le=10)


class WhatsAppWebQuickReplyCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str = Field(min_length=1, max_length=100)
    body: str = Field(min_length=1, max_length=2000)


class WhatsAppWebBulkSendCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    session_id: str = Field(min_length=2, max_length=40)
    recipients: list[str] = Field(default_factory=list, max_length=1000)
    text: str = Field(min_length=1, max_length=2000)
    delay_min: int = Field(default=12, ge=5, le=3600)
    delay_max: int = Field(default=25, ge=5, le=3600)


class WhatsAppWebDraftApproveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    edited_text: str | None = Field(default=None, max_length=2000)
    session_id: str = Field(min_length=2, max_length=40)

    @field_validator("edited_text")
    @classmethod
    def edited_text_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Edited draft must not be empty.")
        return cleaned


class SyncProgressResponse(BaseModel):
    in_progress: bool
    step: int = Field(ge=0, le=5)
    total_steps: int
    stage: str
    detail: str
    started_at: datetime | None
    completed_at: datetime | None
    error: str | None


class SettingsResponse(BaseModel):
    safety_mode: SafetyMode
    emergency_stop: bool
    auto_sync_enabled: bool
    auto_sync_interval_minutes: int
    sandbox_ads_enabled: bool
    default_date_preset: DatePreset
    alert_max_cpa: float
    alert_min_spend: float
    alert_max_frequency: float
    low_data_clicks: int
    secret_status: dict[str, bool]


class SettingsUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    auto_sync_enabled: bool | None = None
    auto_sync_interval_minutes: int | None = None
    sandbox_ads_enabled: bool | None = None
    emergency_stop: bool | None = None
    default_date_preset: DatePreset | None = None
    alert_max_cpa: float | None = Field(default=None, ge=0)
    alert_min_spend: float | None = Field(default=None, ge=0)
    alert_max_frequency: float | None = Field(default=None, ge=0)
    low_data_clicks: int | None = Field(default=None, ge=0)


class SnapshotItemUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    campaign_name: str | None = Field(default=None, max_length=255)
    ad_name: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=64)
    objective: str | None = Field(default=None, max_length=128)
    daily_budget: float | None = Field(default=None, ge=0)
    spend: float | None = Field(default=None, ge=0)
    impressions: int | None = Field(default=None, ge=0)
    clicks: int | None = Field(default=None, ge=0)
    reach: int | None = Field(default=None, ge=0)
    frequency: float | None = Field(default=None, ge=0)
    cpc: float | None = Field(default=None, ge=0)
    cpm: float | None = Field(default=None, ge=0)
    ctr: float | None = Field(default=None, ge=0)
    conversions: float | None = Field(default=None, ge=0)
    roas: float | None = Field(default=None, ge=0)
    user_note: str | None = Field(default=None, max_length=10000)


class ClassifiedCampaignUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=64)
    objective: str | None = Field(default=None, max_length=128)
    daily_budget: float | None = Field(default=None, ge=0)
    lifetime_budget: float | None = Field(default=None, ge=0)
    spend: float | None = Field(default=None, ge=0)
    impressions: int | None = Field(default=None, ge=0)
    clicks: int | None = Field(default=None, ge=0)
    reach: int | None = Field(default=None, ge=0)
    frequency: float | None = Field(default=None, ge=0)
    cpc: float | None = Field(default=None, ge=0)
    cpm: float | None = Field(default=None, ge=0)
    ctr: float | None = Field(default=None, ge=0)
    conversions: float | None = Field(default=None, ge=0)
    roas: float | None = Field(default=None, ge=0)
    user_note: str | None = Field(default=None, max_length=10000)


class ClassifiedAdUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, max_length=255)
    status: str | None = Field(default=None, max_length=64)
    creative_title: str | None = Field(default=None, max_length=10000)
    creative_body: str | None = Field(default=None, max_length=10000)
    call_to_action: str | None = Field(default=None, max_length=128)
    user_note: str | None = Field(default=None, max_length=10000)


MetaAccountType = Literal["PRODUCTION", "SANDBOX"]
MetaConnectionStatus = Literal[
    "ACTIVE",
    "TOKEN_EXPIRED",
    "PERMISSION_MISSING",
    "RATE_LIMITED",
    "BANNED_RISK",
    "PAUSED",
]
MetaEventSeverity = Literal["INFO", "WARNING", "CRITICAL"]
VaultCategory = Literal["META", "AI", "APP"]
VaultStatus = Literal["ACTIVE", "FAILED", "ROTATED", "REVOKED"]
VaultStatusUpdate = Literal["ACTIVE", "FAILED", "REVOKED"]


class MetaConnectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_name: str = Field(default="Meta Access Token", min_length=1, max_length=255)
    business_name: str = Field(min_length=1, max_length=255)
    account_id: str = Field(min_length=1, max_length=128)
    account_type: MetaAccountType
    app_id: str = Field(default="", max_length=128)
    api_version: str = Field(default="v21.0", min_length=1, max_length=16)
    page_id: str = Field(default="", max_length=128)
    access_token: str = Field(min_length=1, max_length=8192)
    app_secret: str | None = Field(default=None, max_length=8192)
    rate_limit_per_hour: int = Field(default=30, ge=1, le=10000)
    enabled: bool = True


class MetaConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    token_name: str | None = Field(default=None, min_length=1, max_length=255)
    business_name: str | None = Field(default=None, min_length=1, max_length=255)
    account_id: str | None = Field(default=None, min_length=1, max_length=128)
    account_type: MetaAccountType | None = None
    app_id: str | None = Field(default=None, max_length=128)
    api_version: str | None = Field(default=None, min_length=1, max_length=16)
    page_id: str | None = Field(default=None, max_length=128)
    access_token: str | None = Field(default=None, min_length=1, max_length=8192)
    app_secret: str | None = Field(default=None, max_length=8192)
    status: MetaConnectionStatus | None = None
    rate_limit_per_hour: int | None = Field(default=None, ge=1, le=10000)
    enabled: bool | None = None
    change_reason: str | None = Field(default=None, max_length=4000)


class MetaConnectionResponse(BaseModel):
    id: int
    token_name: str
    business_name: str
    account_id: str
    account_type: MetaAccountType
    app_id: str
    api_version: str
    page_id: str
    token_last4: str
    has_token: bool
    has_app_secret: bool
    permissions_json: list[dict[str, Any]]
    token_expires_at: datetime | None
    status: MetaConnectionStatus
    rate_limit_per_hour: int
    enabled: bool
    last_verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class MetaConnectionListResponse(BaseModel):
    connections: list[MetaConnectionResponse]


class MetaConnectionHistoryResponse(BaseModel):
    id: int
    connection_id: int
    token_name: str
    business_name: str
    account_id: str
    account_type: MetaAccountType
    app_id: str
    api_version: str
    token_last4: str
    status: MetaConnectionStatus
    change_reason: str | None
    last_error: str | None
    changed_by: str | None
    has_app_secret: bool
    created_at: datetime


class MetaConnectionHistoryListResponse(BaseModel):
    history: list[MetaConnectionHistoryResponse]


class MetaConnectionVerifyResponse(BaseModel):
    connection: MetaConnectionResponse
    profile: dict[str, Any]


class MetaEventResponse(BaseModel):
    id: int
    account_id: str
    event_type: str
    severity: MetaEventSeverity
    meta_error_code: str | None
    message: str
    created_at: datetime


class MetaEventListResponse(BaseModel):
    events: list[MetaEventResponse]


class VaultSaveRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_key: str = Field(min_length=1, max_length=128, pattern=r"^[A-Z][A-Z0-9_]*$")
    category: VaultCategory
    value: str = Field(min_length=1, max_length=8192)
    is_secret: bool = True
    note: str | None = Field(default=None, max_length=4000)
    change_reason: str | None = Field(default=None, max_length=4000)


class VaultStatusUpdateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    status: VaultStatusUpdate
    last_error: str | None = Field(default=None, max_length=4000)


class VaultItemResponse(BaseModel):
    id: int
    config_key: str
    category: VaultCategory
    value: str
    last4: str
    is_secret: bool
    status: VaultStatus
    note: str | None
    updated_by: str | None
    created_at: datetime
    updated_at: datetime


class VaultItemListResponse(BaseModel):
    items: list[VaultItemResponse]


class VaultHistoryResponse(BaseModel):
    id: int
    config_key: str
    category: VaultCategory
    value: str
    last4: str
    status: VaultStatus
    change_reason: str | None
    last_error: str | None
    changed_by: str | None
    created_at: datetime


class VaultHistoryListResponse(BaseModel):
    history: list[VaultHistoryResponse]


class VaultRevealResponse(BaseModel):
    config_key: str
    value: str


class MetaConnectionRevealResponse(BaseModel):
    connection_id: int
    access_token: str
    app_secret: str


AIProviderName = Literal["GEMINI", "OPENAI", "ANTHROPIC", "OPENROUTER", "CUSTOM"]
AIConnectionStatus = Literal["ACTIVE", "FAILED", "RATE_LIMITED", "PAUSED"]


class AIConnectionCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_name: AIProviderName
    token_name: str = Field(min_length=1, max_length=255)
    model_name: str = Field(default="", max_length=255)
    base_url: str | None = Field(default=None, max_length=2000)
    api_key: str = Field(min_length=1, max_length=8192)
    status: AIConnectionStatus = "ACTIVE"
    enabled: bool = True
    is_default: bool = False


class AIConnectionUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    provider_name: AIProviderName | None = None
    token_name: str | None = Field(default=None, min_length=1, max_length=255)
    model_name: str | None = Field(default=None, max_length=255)
    base_url: str | None = Field(default=None, max_length=2000)
    api_key: str | None = Field(default=None, min_length=1, max_length=8192)
    status: AIConnectionStatus | None = None
    enabled: bool | None = None
    is_default: bool | None = None
    change_reason: str | None = Field(default=None, max_length=4000)


class AIConnectionResponse(BaseModel):
    id: int
    provider_name: AIProviderName
    token_name: str
    model_name: str
    base_url: str | None
    key_last4: str
    has_api_key: bool
    status: AIConnectionStatus
    enabled: bool
    is_default: bool
    last_verified_at: datetime | None
    created_at: datetime
    updated_at: datetime


class AIConnectionListResponse(BaseModel):
    connections: list[AIConnectionResponse]


class AIConnectionHistoryResponse(BaseModel):
    id: int
    connection_id: int
    provider_name: AIProviderName
    token_name: str
    model_name: str
    base_url: str | None
    key_last4: str
    status: AIConnectionStatus
    change_reason: str | None
    last_error: str | None
    changed_by: str | None
    created_at: datetime


class AIConnectionHistoryListResponse(BaseModel):
    history: list[AIConnectionHistoryResponse]


class AIConnectionRevealResponse(BaseModel):
    connection_id: int
    api_key: str


class AIConnectionImportResponse(BaseModel):
    connections: list[AIConnectionResponse]


class ErrorResponse(BaseModel):
    error_code: str
    message: str
    layer: str
    endpoint: str
    timestamp: datetime


class APIEndpoint(BaseModel):
    path: str
    methods: list[str]


class MySQLDiagnostics(BaseModel):
    connected: bool
    table_counts: dict[str, int | None]


class AIAgentAvailability(BaseModel):
    available: bool
    external_llm: Literal["configured", "unconfigured"]


class AppInfoResponse(BaseModel):
    safety_mode: SafetyMode
    emergency_stop: bool
    mysql: MySQLDiagnostics
    active_providers: list[str]
    ai_agent: AIAgentAvailability
    endpoints: list[APIEndpoint]


class AIAgentChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    message: str = Field(min_length=1, max_length=2000)
    account_id: str | None = Field(default=None, min_length=1, max_length=64)
    provider_id: int | None = Field(default=None, ge=1)

    @field_validator("message")
    @classmethod
    def message_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message must not be empty.")
        return cleaned

    @field_validator("account_id")
    @classmethod
    def account_id_must_not_be_blank(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Account ID must not be empty.")
        return cleaned


class AIAgentChatResponse(BaseModel):
    reply: str
    mode: Literal["mysql_summary", "external_llm", "deepseek"]
    account_id: str | None = None
    metrics_used: dict[str, Any] = Field(default_factory=dict)
    timestamp: datetime
    model: str | None = None
    user_message_id: int | None = None
    assistant_message_id: int | None = None


class AIChatMessage(BaseModel):
    id: int
    provider_slug: str
    model_name: str
    role: Literal["user", "assistant", "system"]
    content: str
    status: Literal["SENT", "RECEIVED", "EDITED", "FAILED"]
    error_detail: str | None
    created_at: datetime
    updated_at: datetime


class AIChatMessageListResponse(BaseModel):
    messages: list[AIChatMessage]


class AIChatMessageUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    content: str = Field(min_length=1)

    @field_validator("content")
    @classmethod
    def content_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Message content must not be empty.")
        return cleaned


ProviderCategory = Literal["META", "AI", "MESSAGING", "ANALYTICS", "CUSTOM"]
ProviderAuthMethod = Literal["BEARER_HEADER", "QUERY_PARAM", "CUSTOM_HEADER", "NONE"]
ProviderStatus = Literal["ACTIVE", "UNTESTED", "FAILED", "RATE_LIMITED", "DISABLED"]
ProviderVariableType = Literal["TOKEN", "API_KEY", "PASSWORD", "ID", "CONFIG"]
ProviderVariableStatus = Literal["ACTIVE", "FAILED", "ROTATED"]


class ProviderCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=255)
    category: ProviderCategory = "CUSTOM"
    description: str | None = None
    job: str | None = Field(default=None, max_length=255)
    base_url: str | None = Field(default=None, max_length=2000)
    test_endpoint: str | None = Field(default=None, max_length=255)
    auth_method: ProviderAuthMethod = "NONE"
    auth_param_name: str | None = Field(default=None, max_length=128)
    auth_var_key: str | None = Field(default=None, max_length=128)
    status: ProviderStatus = "UNTESTED"
    enabled: bool = True


class ProviderUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    slug: str | None = Field(default=None, min_length=1, max_length=128)
    name: str | None = Field(default=None, min_length=1, max_length=255)
    category: ProviderCategory | None = None
    description: str | None = None
    job: str | None = Field(default=None, max_length=255)
    base_url: str | None = Field(default=None, max_length=2000)
    test_endpoint: str | None = Field(default=None, max_length=255)
    auth_method: ProviderAuthMethod | None = None
    auth_param_name: str | None = Field(default=None, max_length=128)
    auth_var_key: str | None = Field(default=None, max_length=128)
    status: ProviderStatus | None = None
    enabled: bool | None = None
    last_error: str | None = None


class ProviderVariableCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    var_key: str = Field(min_length=1, max_length=128)
    var_type: ProviderVariableType = "CONFIG"
    description: str | None = None
    value: str = Field(min_length=1, max_length=8192)
    is_secret: bool = True
    status: ProviderVariableStatus = "ACTIVE"


class ProviderVariableUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    var_key: str | None = Field(default=None, min_length=1, max_length=128)
    var_type: ProviderVariableType | None = None
    description: str | None = None
    value: str | None = Field(default=None, max_length=8192)
    is_secret: bool | None = None
    status: ProviderVariableStatus | None = None


class ProviderVariableRotateRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_value: str = Field(min_length=1, max_length=8192)
    reason: str = Field(min_length=1, max_length=4000)
    mark_old_status: ProviderVariableStatus = "ROTATED"
    error_detail: str | None = Field(default=None, max_length=4000)

    @field_validator("reason")
    @classmethod
    def reason_must_not_be_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("A rotation reason is required.")
        return cleaned


class ProviderVariableResponse(BaseModel):
    id: int
    provider_id: int
    var_key: str
    var_type: ProviderVariableType
    description: str | None
    last4: str
    masked_value: str
    is_secret: bool
    status: ProviderVariableStatus
    created_at: datetime
    updated_at: datetime


class ProviderResponse(BaseModel):
    id: int
    slug: str
    name: str
    category: ProviderCategory
    description: str | None = None
    job: str | None = None
    base_url: str | None = None
    test_endpoint: str | None = None
    auth_method: ProviderAuthMethod
    auth_param_name: str | None = None
    auth_var_key: str | None = None
    status: ProviderStatus
    enabled: bool
    last_tested_at: datetime | None = None
    last_test_status: str | None = None
    last_error: str | None = None
    created_at: datetime
    updated_at: datetime
    variables: list[ProviderVariableResponse] = Field(default_factory=list)
    capabilities: list[str] = Field(default_factory=list)


class ProviderListResponse(BaseModel):
    providers: list[ProviderResponse]


class ProviderVariableListResponse(BaseModel):
    variables: list[ProviderVariableResponse]


class ProviderHistoryResponse(BaseModel):
    id: int
    provider_id: int
    var_key: str | None = None
    action: Literal[
        "CREATED", "UPDATED", "DELETED", "TEST_PASS", "TEST_FAIL",
        "ENV_IMPORT", "ROTATED",
    ]
    status: str | None = None
    summary: str | None = None
    error_detail: str | None = None
    previous_last4: str | None = None
    previous_var_type: str | None = None
    previous_is_secret: bool | None = None
    previous_status: str | None = None
    changed_by: str | None = None
    created_at: datetime


class ProviderHistoryListResponse(BaseModel):
    history: list[ProviderHistoryResponse]


NoyauEventType = Literal[
    "ERROR", "RATE_LIMIT", "BAN_RISK", "ROTATED", "TEST_PASS", "TEST_FAIL", "INFO",
]
NoyauSeverity = Literal["INFO", "WARNING", "CRITICAL"]


class NoyauEventResponse(BaseModel):
    id: int
    provider_id: int | None
    provider_slug: str
    var_key: str | None
    source_layer: str
    event_type: NoyauEventType
    severity: NoyauSeverity
    error_code: str | None
    message: str
    created_at: datetime


class NoyauEventListResponse(BaseModel):
    events: list[NoyauEventResponse]


class NoyauSummaryResponse(BaseModel):
    total_providers: int
    active_providers: int
    failed_providers: int
    rate_limited_providers: int
    disabled_providers: int
    critical_events: int
    warning_events: int


class ProviderRevealResponse(BaseModel):
    provider_id: int
    var_id: int
    var_key: str
    value: str


class ProviderImportResponse(BaseModel):
    providers: list[ProviderResponse]
