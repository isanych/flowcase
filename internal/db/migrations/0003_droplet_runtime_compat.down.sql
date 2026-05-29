-- SQLite cannot drop columns in place. Production never migrates down,
-- and the test suite rolls all the way back to 0001 where droplet is
-- dropped entirely, so this step is intentionally a no-op.
SELECT 1;
