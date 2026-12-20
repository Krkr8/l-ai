ALTER TABLE projects ADD COLUMN deleted_at REAL;

-- What a file says, as far as it is text, and facts about it as JSON.
ALTER TABLE files ADD COLUMN text TEXT NOT NULL DEFAULT '';
ALTER TABLE files ADD COLUMN about TEXT NOT NULL DEFAULT '{}';

-- Every state the main file was in, to go back to.
CREATE TABLE main_versions (
  id INTEGER PRIMARY KEY,
  text TEXT NOT NULL,
  made_by TEXT NOT NULL CHECK (made_by IN ('start', 'page', 'outside', 'suggestion', 'message', 'not_saved', 'back')),
  created_at REAL NOT NULL
);

-- The words of each message without accents, capitals and Arabic vowel signs, for searching.
CREATE TABLE said (
  id INTEGER PRIMARY KEY,
  message TEXT NOT NULL UNIQUE REFERENCES messages (id) ON DELETE CASCADE,
  plain TEXT NOT NULL
);
CREATE VIRTUAL TABLE said_index USING fts5 (plain, content = 'said', content_rowid = 'id', tokenize = 'trigram');
CREATE TRIGGER said_new AFTER INSERT ON said BEGIN
  INSERT INTO said_index (rowid, plain) VALUES (new.id, new.plain);
END;
CREATE TRIGGER said_gone AFTER DELETE ON said BEGIN
  INSERT INTO said_index (said_index, rowid, plain) VALUES ('delete', old.id, old.plain);
END;
CREATE TRIGGER said_changed AFTER UPDATE ON said BEGIN
  INSERT INTO said_index (said_index, rowid, plain) VALUES ('delete', old.id, old.plain);
  INSERT INTO said_index (rowid, plain) VALUES (new.id, new.plain);
END;
INSERT INTO said (message, plain)
  SELECT message, plain(group_concat(text, char(10) ORDER BY position)) FROM parts WHERE kind = 'text' GROUP BY message;
