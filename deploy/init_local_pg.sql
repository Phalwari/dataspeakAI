-- Provision co-located CloudPulse demo database and least-privilege read-only role.
SELECT 'CREATE DATABASE cloudpulse_billing'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = 'cloudpulse_billing')\gexec

DO $$
BEGIN
    IF NOT EXISTS (SELECT FROM pg_roles WHERE rolname = 'demo_readonly') THEN
        CREATE ROLE demo_readonly LOGIN PASSWORD 'demo_readonly_change_me';
    END IF;
END
$$;

REVOKE CONNECT ON DATABASE dataspeak FROM PUBLIC, demo_readonly;
GRANT CONNECT ON DATABASE cloudpulse_billing TO demo_readonly;

\connect cloudpulse_billing
GRANT USAGE ON SCHEMA public TO demo_readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO demo_readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO demo_readonly;
