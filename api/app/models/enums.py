"""Allowed values. Each one mirrors a check constraint; tests/rls/test_models.py compares them."""

from typing import Literal

ClaimCloseOutcome = Literal["settled", "rejected", "withdrawn"]
ClaimContactRole = Literal["insurer", "surveyor", "broker"]
ClaimDeadlineType = Literal["intimation", "documents", "survey"]
ClaimSide = Literal["with_us", "with_insurer", "none"]
ClaimStage = Literal[
    "reported", "insurer_notified", "survey", "documents", "assessment", "settlement", "closed"
]
ConsentRecordPersonType = Literal["user", "claim_contact"]
ConsentRecordRecordType = Literal["users", "claim_contacts"]
DocumentCategoryAttachedTo = Literal["policy", "claim", "company"]
DocumentOwnerType = Literal["policy", "claim", "company", "incident", "template", "sync_run"]
DocumentSource = Literal["upload", "generated", "email"]
EmailConnectionStatus = Literal["pending", "connected", "error", "disconnected"]
EmailMessageDirection = Literal["in", "out"]
EmailMessageStatus = Literal["queued", "sent", "failed", "bounced", "received"]
Feed = Literal["org", "assets", "inventory"]
FeedSourceKind = Literal["upload", "api"]
GeneratedPdfEntityType = Literal["policy", "claim", "incident", "company"]
GeneratedPdfType = Literal[
    "intimation_of_loss",
    "claim_cover_letter",
    "stock_declaration",
    "endorsement_request",
    "folio_register",
    "claim_template",
]
GroupStatus = Literal["active", "inactive"]
IncidentPolicySource = Literal["suggested", "confirmed"]
IncidentStatus = Literal["reported", "under_review", "claim_opened", "closed_no_claim"]
IncidentType = Literal["fire", "water", "theft", "collapse", "other"]
InvitePurpose = Literal["invite", "password_reset"]
LetterTemplateType = Literal[
    "intimation_of_loss", "claim_cover_letter", "stock_declaration", "endorsement_request", "folio_register"
]
LinkAccessLogEvent = Literal[
    "opened", "code_sent", "code_failed", "code_accepted", "downloaded", "uploaded", "refused", "revoked"
]
MailProvider = Literal["insure_it", "google", "microsoft365", "smtp_imap"]
PolicyCoverageBasis = Literal["asset", "stock"]
PolicyPremiumFrequency = Literal["annual", "half_yearly", "quarterly", "monthly"]
PolicyStatus = Literal["draft", "active", "cancelled"]
QueryRaisedByParty = Literal["insurer", "surveyor"]
QueryStatus = Literal["open", "closed"]
ReminderChannel = Literal["email", "in_app"]
ReminderTargetType = Literal[
    "policy",
    "premium_instalment",
    "document",
    "claim_deadline",
    "erp_connection",
    "incident_snapshot",
    "company",
]
ReminderType = Literal["renewal", "premium", "document_expiry", "claim_deadline", "upload_due"]
RetentionRuleEndAction = Literal["anonymise", "delete"]
RetentionRuleRecordType = Literal[
    "users",
    "claim_contacts",
    "policies",
    "incidents",
    "claims",
    "documents",
    "email_messages",
    "consent_records",
]
ScanStatus = Literal["pending", "clean", "infected", "rejected"]
SecureLinkPurpose = Literal["download", "surveyor_upload"]
StockCategory = Literal["RM", "WIP", "FG"]
SubscriptionStatus = Literal["requested", "active", "ended"]
SupportGrantMode = Literal["read_only", "read_write"]
SupportGrantScope = Literal["group", "company"]
SyncRunStatus = Literal["validating", "rejected", "loaded"]
TemplateSubmissionStatus = Literal["pending", "approved", "rejected"]
TemplateVersionStatus = Literal["pending", "approved", "rejected", "archived"]
UserPreferenceTheme = Literal["system", "light", "dark"]
UserStatus = Literal["invited", "active", "inactive", "anonymised"]
