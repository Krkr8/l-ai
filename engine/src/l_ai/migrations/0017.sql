-- Texts that the person uses again and again.
CREATE TABLE prompts (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  text TEXT NOT NULL,
  created_at REAL NOT NULL
) STRICT;
