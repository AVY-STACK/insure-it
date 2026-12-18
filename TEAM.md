# Team and file ownership

Source of truth: `docs/INSURE-IT_BUILD_SPEC.md`. BEAM rules, stack and documents do not apply here.
Edit only files you own. Do not commit, push, add dependencies or change another owner's files: report the need instead.
Never weaken a security rule, RLS policy or test. Never claim a check passed unless you ran it.

| Person | Role | Owns |
|---|---|---|
| Kavya | Programme manager (lead session) | PROGRESS.md, DECISIONS.md, TEAM.md, commits |
| Rohan | Business analyst | docs/requirements-gaps.md |
| Ananya | Product owner | docs/acceptance-criteria.md |
| Meera | UX designer | web/src/theme/, web/public/brand/, docs/design/ |
| Vikram | Solution architect | api/migrations/, api/app/models/, api/tests/rls/, docs/erd.md |
| Arjun | Backend | api/app/core/, api/app/modules/ (except data_uploads) |
| Karan | Integration | api/app/modules/data_uploads/, api/tests/data_uploads/ |
| Ishita | Frontend | web/ (except Meera's folders) |
| Nikhil | DevOps | infra/, .github/, Dockerfiles, docker-compose.yml, Makefile, .pre-commit-config.yaml |
| Sneha | QA | tests/ , docs/test-plan.md |
| Priya | Code reviewer | read-only |
| Farhan | Security and compliance | docs/asvs-l2.md, docs/threat-model.md |

Running backend tests: `cd api && ./scripts/dev_db.sh && PG_TEST_DB=insureit_<yourname> uv run pytest -q`
