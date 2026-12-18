-- Run once per database by an administrator, before migrations. Idempotent.
-- Passwords are set separately (Secrets Manager in AWS, scripts/dev_db.sh locally).
DO $$ BEGIN
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='app_owner') THEN CREATE ROLE app_owner LOGIN NOSUPERUSER; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='app_user') THEN CREATE ROLE app_user LOGIN NOSUPERUSER; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='app_worker') THEN CREATE ROLE app_worker LOGIN NOSUPERUSER; END IF;
  IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname='app_definer') THEN CREATE ROLE app_definer NOLOGIN NOSUPERUSER; END IF;
END $$;
GRANT app_definer TO app_owner;
