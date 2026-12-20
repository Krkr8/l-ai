-- A reply that came from a backup can't say any more what it read. 1: it must never reach a model in the cloud.
ALTER TABLE messages ADD COLUMN private INTEGER NOT NULL DEFAULT 0;

-- The main file can now also come from a backup: in use (restored), or only kept among the earlier states (from_backup).
CREATE TABLE main_versions_new (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  made_by TEXT NOT NULL CHECK (
    made_by IN ('start', 'page', 'outside', 'suggestion', 'message', 'not_saved', 'back', 'restored', 'from_backup')
  ),
  created_at REAL NOT NULL
);
INSERT INTO main_versions_new (id, text, made_by, created_at) SELECT id, text, made_by, created_at FROM main_versions;
DROP TABLE main_versions;
ALTER TABLE main_versions_new RENAME TO main_versions;
