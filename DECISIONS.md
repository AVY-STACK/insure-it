# Decisions

| # | Decision | Reason |
|---|---|---|
| D-001 | All customer data stays in ap-south-1. CloudFront (static SPA only) and its us-east-1 ACM certificate are the only global components and hold no data. | Spec section 2, data residency rule |
| D-002 | Compose, Dockerfiles and Terraform are written but could not be executed in the build workspace. | Docker registries, HashiCorp and ClamAV hosts are blocked by its network policy |
| D-003 | Tests run on a real PostgreSQL 16. S3 and SQS use moto, mail uses a local SMTP sink, and clamd uses a stand-in that speaks the clamd INSTREAM protocol and detects only EICAR. | Same network limit. The stand-ins are test-only and never shipped in the app |
| D-004 | Stages with a criterion that could not be verified are marked `[~]`, not ticked, and the build continues. | Spec section 0 rules 2 and 4 |
| D-005 | AWS variables already present in the workspace are not used. | Not supplied as the section 1 deploy inputs |
| D-006 | RLS helper functions are owned by `app_definer`, a role with no login and no BYPASSRLS, which has explicit read policies on three tables only. | FORCE RLS also binds the owner; this avoids any BYPASSRLS role |
| D-007 | Application roles have no DELETE grant on any table. The retention job gets narrow rights when it is built. | Enforces "soft delete only" in the database |
| D-008 | The Platform Admin creates Company Admins only during a read_write support grant. Otherwise the Group Admin creates them. | The RLS rule in section 4.4 outranks section 6.1 convenience |
| D-009 | Threat-model findings G-1 to G-8 are accepted as build requirements. STAGE-2 is unticked until G-1 to G-4 and G-7 are fixed and tested. | Confirmed by probes against the migrated database (docs/threat-model.md section 2) |
| D-010 | Company and Group Admins can see support-session audit rows for their own data (G-5). | The customer who grants access should see how it was used; section 4.8 requires it to be audited as support |
