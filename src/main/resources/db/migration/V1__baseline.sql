-- Baseline migration. Proves Flyway runs against Postgres on startup.
-- The file/event-log tables arrive in their own migrations (step 5).
COMMENT ON SCHEMA public IS 'b2b-gateway: files, events and acknowledgments';
