-- Postgres row-level security: a second line of defence behind the API's workspace checks.
-- Apply after the tables exist:  psql "$DATABASE_URL" -f backend/db/rls.sql
-- The API connects as the table owner (RLS bypassed) in the MVP. To enforce RLS at the
-- database too, connect as a non-owner role and run `SET app.workspace_id = '<id>'` per
-- request; every tenant table below then only shows that workspace's rows.

DO $$
DECLARE t text;
BEGIN
  FOREACH t IN ARRAY ARRAY['runs', 'run_events', 'findings', 'reports', 'usage_entries', 'documents'] LOOP
    EXECUTE format('ALTER TABLE %I ENABLE ROW LEVEL SECURITY', t);
    EXECUTE format('DROP POLICY IF EXISTS workspace_isolation ON %I', t);
    EXECUTE format(
      'CREATE POLICY workspace_isolation ON %I USING (workspace_id = current_setting(''app.workspace_id'', true))',
      t
    );
  END LOOP;
END $$;

-- industry_cache is shared on purpose and holds public web data only.
