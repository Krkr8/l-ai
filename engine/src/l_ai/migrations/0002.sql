-- Keys and tokens, encrypted. `box` says with what, so that each one can be opened again.
CREATE TABLE secrets (
  name TEXT PRIMARY KEY,
  box TEXT NOT NULL,
  value BLOB NOT NULL
) WITHOUT ROWID;

-- Whether the model thinks before it answers in this chat. Empty: as is usual for the model.
ALTER TABLE chats ADD COLUMN think INTEGER;
