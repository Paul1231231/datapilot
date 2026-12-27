-- Dedicated analytics schema isolated from agent metadata tables
CREATE SCHEMA IF NOT EXISTS analytics;

CREATE ROLE datapilot_ro LOGIN PASSWORD 'change_me_ro_password';

REVOKE ALL ON SCHEMA public FROM datapilot_ro;
GRANT CONNECT ON DATABASE datapilot TO datapilot_ro;
GRANT USAGE ON SCHEMA analytics TO datapilot_ro;
GRANT SELECT ON ALL TABLES IN SCHEMA analytics TO datapilot_ro;
ALTER DEFAULT PRIVILEGES IN SCHEMA analytics GRANT SELECT ON TABLES TO datapilot_ro;
