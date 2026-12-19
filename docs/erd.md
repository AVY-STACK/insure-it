# Insure-IT data model

Generated from the migrated database at revision 0010. Owner: Vikram Rao, Principal Solution Architect.

## Reading the diagrams

- Every business table also has `created_at`, `created_by`, `updated_at`, `updated_by`, `deleted_at` and `deleted_by`. They are left out here.
- `group_id` and `company_id` on company tables form one key to `companies (id, group_id)`. Its line is left out.
- Keys between company tables are composite: `(parent_id, company_id)`, and `(parent_id, plant_id, company_id)` inside a plant.
  A row cannot point at another company's row, even if the application tries.
- Keys to `users` are drawn only when the user is assigned to something. "Who acted" columns (`uploaded_by`, `submission_approved_by` and so on) are not drawn.
- `*_enc` columns are encrypted with the company's data key.

## Who reaches what

| Tables | Read | Write |
|---|---|---|
| Company tables | The company, its group, the platform during a support grant | The same, but the platform needs a read_write grant |
| Company tables with `plant_id`, and `plants` | As above, limited to the user's plants. A row without a plant is hidden from plant-limited users | The same |
| `policies`, `premium_instalments`, `company_checklist_overrides` | A plant-limited user sees a policy only if it covers one of their plants | Not by plant-limited users |
| Platform library | Every signed-in user. `template_versions`: approved ones only | Platform |
| `subscriptions` | The company, its group, the platform | Platform. The group may only request |
| `template_submissions`, and their `documents` | The submitting company and the platform. Not the group, not a sister company | The company submits, the platform reviews |
| `recovery_codes`, `refresh_tokens`, `notifications`, `user_preferences` | The person only | The person. Anyone who can manage a user may send them a notification |
| `claim_status_history`, `link_access_log`, `audit_log` | By company access | Insert only |
| `rate_limit_counters` | Nobody | Database functions only (`fn_rl_*`), keys are HMACs |
| `idempotency_keys` | The person only | The person |
| `failed_signins`, `number_counters` | `failed_signins`: the account's tier. `number_counters`: nobody | Database functions only |

## Writes that need admin rights

`users`, `invites`, `roles`, `role_permissions`, `user_roles`, `user_plants` and `support_grants` need `app.is_admin` in
the context. Without it a person reaches only their own `users` row, through the rules of `fn_user_guard`, and their own links.
Audit rows are read by company admins without a plant limit, by the group, and by the platform.

`password_hash`, `totp_secret_enc`, `code_hash`, `token_hash` and `otp_hash` can be written but not selected. Functions check them.

## Links without a foreign key

`documents`, `reminders` and `generated_pdfs` can belong to several kinds of record, named by a type and an ID.
The trigger `fn_check_ref` refuses an ID outside the same company and copies the parent's plant.
`consent_records` is checked the same way by `fn_consent_guard`.
A document attached to a claim, email, link or PDF must be company-wide or of the same plant (`fn_document_plant`).

## Tenancy roots, support grants, audit log and data keys (migration 0001)

```mermaid
erDiagram
  groups {
    uuid id PK
    text name
    text alias
    text status
    boolean is_demo
  }
  companies {
    uuid id PK
    uuid group_id FK
    text name
    text alias
    text erp_type
    boolean paused
    text pause_reason
    uuid paused_by
    timestamptz paused_at
    boolean is_demo
    uuid logo_document_id FK
  }
  support_grants {
    uuid id PK
    text scope
    uuid group_id FK
    uuid company_id FK
    text mode
    timestamptz starts_at
    timestamptz ends_at
    text reason
    uuid granted_by
    timestamptz revoked_at
    uuid revoked_by
  }
  audit_log {
    uuid id PK
    timestamptz at
    uuid actor_id
    text actor_tier
    boolean support_session
    uuid group_id
    uuid company_id
    text action
    text entity_type
    uuid entity_id
    jsonb before
    jsonb after
    inet ip
    uuid request_id
  }
  data_keys {
    uuid scope_id PK
    text scope
    bytea wrapped_key
    timestamptz created_at
  }
  groups ||--o{ companies : "group_id"
  documents ||--o{ companies : "logo_document_id"
  groups ||--o{ support_grants : "group_id"
```

## Plants, users, sign-in, roles and notifications (migration 0002)

```mermaid
erDiagram
  users {
    uuid id PK
    text tier
    uuid group_id FK
    uuid company_id FK
    boolean is_admin
    bytea name_enc
    bytea email_enc
    bytea email_hmac
    bytea phone_enc
    text password_hash
    bytea totp_secret_enc
    bigint totp_last_step
    boolean mfa_enabled
    text status
    timestamptz first_signin_at
    timestamptz password_changed_at
  }
  recovery_codes {
    uuid id PK
    uuid user_id FK
    bytea code_hash
    timestamptz used_at
  }
  refresh_tokens {
    uuid id PK
    uuid user_id FK
    uuid family_id
    bytea token_hash
    timestamptz expires_at
    timestamptz used_at
    timestamptz revoked_at
  }
  invites {
    uuid id PK
    uuid user_id FK
    text purpose
    bytea token_hash
    timestamptz expires_at
    timestamptz used_at
  }
  failed_signins {
    uuid id PK
    timestamptz at
    text tier
    uuid group_id FK
    uuid company_id FK
    bytea email_hmac
    inet ip
  }
  notifications {
    uuid id PK
    uuid user_id FK
    text type
    text title
    text body
    text link
    timestamptz read_at
  }
  user_preferences {
    uuid id PK
    uuid user_id FK
    text theme
    boolean email_notifications
  }
  plants {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text erp_plant_code
    text name
    text address
    uuid plant_head_user_id FK
  }
  storage_locations {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text erp_code
    text name
  }
  permissions {
    uuid id PK
    text code
    text description
  }
  roles {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text name
    boolean plant_scoped
  }
  role_permissions {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid role_id FK
    text permission_code FK
  }
  user_roles {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid user_id FK
    uuid role_id FK
  }
  user_plants {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid user_id FK
  }
  allowed_email_domains {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text domain
  }
  subscriptions {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text status
    date starts_on
    date ends_on
    uuid requested_by FK
    uuid approved_by FK
  }
  groups ||--o{ users : "group_id"
  users ||--o{ recovery_codes : "user_id"
  users ||--o{ refresh_tokens : "user_id"
  users ||--o{ invites : "user_id"
  users ||--o{ notifications : "user_id"
  users ||--o{ user_preferences : "user_id"
  users ||--o{ plants : "plant_head_user_id"
  plants ||--o{ storage_locations : "plant_id"
  permissions ||--o{ role_permissions : "permission_code"
  roles ||--o{ role_permissions : "role_id"
  roles ||--o{ user_roles : "role_id"
  users ||--o{ user_roles : "user_id"
  plants ||--o{ user_plants : "plant_id"
  users ||--o{ user_plants : "user_id"
```

## Platform library, shared by all companies (migration 0003)

```mermaid
erDiagram
  policy_types {
    uuid id PK
    text code
    text name
    text_array erp_feeds
    boolean register_only
  }
  insurers {
    uuid id PK
    text name
    text irdai_reg_no
    text default_claims_email
  }
  timeline_defaults {
    uuid id PK
    uuid policy_type_id FK
    uuid insurer_id FK
    integer intimation_days
    integer document_days
    integer survey_days
  }
  document_categories {
    uuid id PK
    text attached_to
    text name
    boolean tracks_expiry
  }
  checklist_items {
    uuid id PK
    uuid policy_type_id FK
    uuid insurer_id FK
    text document_name
    boolean mandatory
    text claim_stage
  }
  letter_templates {
    uuid id PK
    text type
    integer version
    text source
  }
  upload_templates {
    uuid id PK
    text feed
    integer version
    jsonb columns
    text sample_s3_key
  }
  consent_notices {
    uuid id PK
    integer version
    text purpose
    text text
    date effective_from
  }
  retention_rules {
    uuid id PK
    text record_type
    integer years
    text end_action
  }
  insurers ||--o{ timeline_defaults : "insurer_id"
  policy_types ||--o{ timeline_defaults : "policy_type_id"
  insurers ||--o{ checklist_items : "insurer_id"
  policy_types ||--o{ checklist_items : "policy_type_id"
```

## Policy register (migration 0004)

```mermaid
erDiagram
  policies {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text policy_no
    uuid policy_type_id FK
    uuid insurer_id FK
    text broker
    date period_from
    date period_to
    date renewal_date
    numeric sum_insured
    numeric deductible
    numeric premium_total
    text premium_frequency
    integer intimation_days
    integer document_days
    integer survey_days
    uuid coordinator_user_id FK
    text insurer_claims_email
    uuid renewed_from_policy_id FK
    text status
  }
  policy_coverage {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid policy_id FK
    uuid storage_location_id FK
    text asset_class
    text stock_category
    text basis
    numeric sum_insured
  }
  premium_instalments {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid policy_id FK
    integer instalment_no
    date due_date
    numeric amount
    date paid_on
    text payment_ref
    uuid receipt_document_id FK
  }
  users ||--o{ policies : "coordinator_user_id"
  insurers ||--o{ policies : "insurer_id"
  policy_types ||--o{ policies : "policy_type_id"
  policies ||--o{ policies : "renewed_from_policy_id"
  plants ||--o{ policy_coverage : "plant_id"
  policies ||--o{ policy_coverage : "policy_id"
  storage_locations ||--o{ policy_coverage : "storage_location_id"
  documents ||--o{ premium_instalments : "receipt_document_id"
  policies ||--o{ premium_instalments : "policy_id"
```

## ERP data from file uploads (migration 0005)

```mermaid
erDiagram
  erp_connections {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text feed
    text source
    smallint schedule_day
  }
  column_mappings {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text feed
    text source_column
    text portal_field
  }
  sync_runs {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text feed
    text source
    uuid file_document_id FK
    uuid uploaded_by FK
    date as_on_date
    integer rows_total
    integer rows_loaded
    text status
    jsonb errors
  }
  assets {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text erp_asset_no
    text asset_class
    text description
    numeric acquisition_value
    numeric book_value
    date as_on_date
    uuid sync_run_id FK
  }
  stock_valuations {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid storage_location_id FK
    text category
    text material
    numeric quantity
    numeric value
    date as_on_date
    uuid sync_run_id FK
  }
  plants ||--o{ erp_connections : "plant_id"
  documents ||--o{ sync_runs : "file_document_id"
  plants ||--o{ sync_runs : "plant_id"
  plants ||--o{ assets : "plant_id"
  sync_runs ||--o{ assets : "sync_run_id"
  plants ||--o{ stock_valuations : "plant_id"
  storage_locations ||--o{ stock_valuations : "storage_location_id"
  sync_runs ||--o{ stock_valuations : "sync_run_id"
```

## Documents and the template library (migration 0006)

```mermaid
erDiagram
  documents {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text owner_type
    uuid owner_id
    uuid category_id FK
    text s3_key
    text file_name
    text mime
    bigint size_bytes
    bytea sha256
    text scan_status
    text source
    integer version
    uuid replaces_document_id FK
    date expiry_date
    uuid uploaded_by FK
  }
  templates {
    uuid id PK
    uuid checklist_item_id FK
    uuid insurer_id FK
    uuid current_version_id FK
  }
  template_versions {
    uuid id PK
    uuid template_id FK
    integer version_no
    text s3_key
    text file_name
    text mime
    bigint size_bytes
    bytea sha256
    text scan_status
    text status
    uuid reviewed_by FK
    timestamptz reviewed_at
  }
  template_submissions {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid template_id FK
    uuid document_id FK
    text status
    text review_note
    uuid reviewed_by FK
    timestamptz reviewed_at
    uuid published_version_id FK
  }
  company_checklist_overrides {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid policy_id FK
    uuid checklist_item_id FK
    boolean required
    text note
  }
  document_categories ||--o{ documents : "category_id"
  plants ||--o{ documents : "plant_id"
  documents ||--o{ documents : "replaces_document_id"
  template_versions ||--o{ templates : "current_version_id"
  checklist_items ||--o{ templates : "checklist_item_id"
  insurers ||--o{ templates : "insurer_id"
  users ||--o{ template_versions : "reviewed_by"
  templates ||--o{ template_versions : "template_id"
  documents ||--o{ template_submissions : "document_id"
  template_versions ||--o{ template_submissions : "published_version_id"
  templates ||--o{ template_submissions : "template_id"
  checklist_items ||--o{ company_checklist_overrides : "checklist_item_id"
  policies ||--o{ company_checklist_overrides : "policy_id"
```

## Incidents and claims (migration 0007)

```mermaid
erDiagram
  incidents {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text incident_no
    uuid storage_location_id FK
    timestamptz occurred_at
    text type
    bytea description_enc
    uuid reported_by FK
    text status
    text close_reason
    text beam_ref
  }
  incident_policies {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid incident_id FK
    uuid policy_id FK
    text source
  }
  incident_snapshots {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid incident_id FK
    text feed
    date as_on_date
    uuid source_sync_run_id FK
    jsonb data
    boolean fresh_upload_requested
    timestamptz fresh_upload_received_at
  }
  claims {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text claim_no
    uuid incident_id FK
    uuid policy_id FK
    text insurer_claim_no
    text email_token
    text stage
    text close_outcome
    text side
    numeric amount_claimed
    numeric amount_assessed
    numeric amount_settled
    uuid submission_prepared_by FK
    uuid submission_approved_by FK
    timestamptz submission_approved_at
    bytea submission_pack_sha256
    integer query_count
  }
  claim_contacts {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    text role
    bytea name_enc
    bytea email_enc
    bytea phone_enc
    timestamptz anonymised_at
  }
  claim_status_history {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    text from_stage
    text to_stage
    uuid changed_by FK
    timestamptz changed_at
    text note
  }
  claim_deadlines {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid incident_id FK
    uuid policy_id FK
    uuid claim_id FK
    text type
    timestamptz due_at
    timestamptz met_at
    smallint reminder_level
  }
  claim_documents {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    uuid checklist_item_id FK
    uuid document_id FK
    integer version
  }
  queries {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    text query_no
    text raised_by_party
    date raised_on
    text description
    date due_on
    uuid owner_user_id FK
    text status
    date closed_on
  }
  query_documents {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    uuid query_id FK
    uuid claim_document_id FK
  }
  settlements {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    numeric amount
    date settled_on
    text payment_ref
    uuid confirmed_by FK
  }
  number_counters {
    uuid group_id FK
    uuid company_id PK, FK
    text kind PK
    integer year PK
    integer last_no
  }
  rate_limit_counters {
    text key PK
    integer failures
    timestamptz last_failure_at
  }
  idempotency_keys {
    uuid id PK
    uuid user_id FK
    text key
    bytea fingerprint
    integer status_code
    jsonb response
  }
  users ||--o{ idempotency_keys : "user_id"
  plants ||--o{ incidents : "plant_id"
  storage_locations ||--o{ incidents : "storage_location_id"
  incidents ||--o{ incident_policies : "incident_id"
  plants ||--o{ incident_policies : "plant_id"
  policies ||--o{ incident_policies : "policy_id"
  incidents ||--o{ incident_snapshots : "incident_id"
  plants ||--o{ incident_snapshots : "plant_id"
  sync_runs ||--o{ incident_snapshots : "source_sync_run_id"
  incidents ||--o{ claims : "incident_id"
  plants ||--o{ claims : "plant_id"
  policies ||--o{ claims : "policy_id"
  claims ||--o{ claim_contacts : "claim_id"
  plants ||--o{ claim_contacts : "plant_id"
  claims ||--o{ claim_status_history : "claim_id"
  plants ||--o{ claim_status_history : "plant_id"
  claims ||--o{ claim_deadlines : "claim_id"
  incidents ||--o{ claim_deadlines : "incident_id"
  plants ||--o{ claim_deadlines : "plant_id"
  policies ||--o{ claim_deadlines : "policy_id"
  checklist_items ||--o{ claim_documents : "checklist_item_id"
  claims ||--o{ claim_documents : "claim_id"
  documents ||--o{ claim_documents : "document_id"
  plants ||--o{ claim_documents : "plant_id"
  claims ||--o{ queries : "claim_id"
  users ||--o{ queries : "owner_user_id"
  plants ||--o{ queries : "plant_id"
  claim_documents ||--o{ query_documents : "claim_document_id"
  claims ||--o{ query_documents : "claim_id"
  plants ||--o{ query_documents : "plant_id"
  queries ||--o{ query_documents : "query_id"
  claims ||--o{ settlements : "claim_id"
  plants ||--o{ settlements : "plant_id"
```

## Claim email and secure links (migration 0008)

```mermaid
erDiagram
  email_connections {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    text provider
    text sending_address
    text secret_ref
    text status
    uuid connected_by FK
    timestamptz connected_at
  }
  email_messages {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    uuid query_id FK
    text direction
    text provider
    bytea from_enc
    bytea to_enc
    bytea cc_enc
    bytea subject_enc
    text body_s3_key
    text message_id
    text in_reply_to
    timestamptz sent_at
    timestamptz received_at
    text status
  }
  email_attachments {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid email_message_id FK
    uuid document_id FK
  }
  secure_links {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid claim_id FK
    bytea token_hash
    text purpose
    bytea recipient_email_enc
    timestamptz expires_at
    bytea otp_hash
    timestamptz otp_expires_at
    smallint otp_sends
    smallint otp_attempts
    timestamptz revoked_at
  }
  secure_link_documents {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid secure_link_id FK
    uuid document_id FK
  }
  link_access_log {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    uuid secure_link_id FK
    uuid document_id FK
    inet ip
    text event
    timestamptz at
  }
  claims ||--o{ email_messages : "claim_id"
  plants ||--o{ email_messages : "plant_id"
  queries ||--o{ email_messages : "query_id"
  documents ||--o{ email_attachments : "document_id"
  email_messages ||--o{ email_attachments : "email_message_id"
  plants ||--o{ email_attachments : "plant_id"
  claims ||--o{ secure_links : "claim_id"
  plants ||--o{ secure_links : "plant_id"
  documents ||--o{ secure_link_documents : "document_id"
  plants ||--o{ secure_link_documents : "plant_id"
  secure_links ||--o{ secure_link_documents : "secure_link_id"
  documents ||--o{ link_access_log : "document_id"
  plants ||--o{ link_access_log : "plant_id"
  secure_links ||--o{ link_access_log : "secure_link_id"
```

## Reminders, generated PDFs and consent (migration 0009)

```mermaid
erDiagram
  reminders {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text type
    text target_type
    uuid target_id
    uuid user_id FK
    date due_date
    integer lead_days
    text channel
    timestamptz sent_at
    timestamptz done_at
  }
  generated_pdfs {
    uuid id PK
    uuid group_id FK
    uuid company_id FK
    uuid plant_id FK
    text type
    text entity_type
    uuid entity_id
    jsonb filters
    uuid generated_by FK
    uuid document_id FK
  }
  consent_records {
    uuid id PK
    text tier
    uuid group_id FK
    uuid company_id FK
    text person_type
    uuid person_id
    text purpose FK
    integer notice_version
    uuid given_by FK
    timestamptz given_at
    text record_type
    uuid record_id
    timestamptz withdrawn_at
    uuid withdrawn_by FK
    text withdrawal_reason
  }
  plants ||--o{ reminders : "plant_id"
  users ||--o{ reminders : "user_id"
  documents ||--o{ generated_pdfs : "document_id"
  plants ||--o{ generated_pdfs : "plant_id"
  consent_notices ||--o{ consent_records : "purpose"
```

64 tables.
