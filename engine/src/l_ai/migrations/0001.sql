CREATE TABLE settings (
  name TEXT PRIMARY KEY,
  value TEXT NOT NULL
) WITHOUT ROWID;

CREATE TABLE projects (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  instructions TEXT NOT NULL DEFAULT '',
  model TEXT,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL
);

CREATE TABLE chats (
  id TEXT PRIMARY KEY,
  title TEXT NOT NULL DEFAULT '',
  titled_by TEXT NOT NULL DEFAULT 'nobody' CHECK (titled_by IN ('nobody', 'model', 'person')),
  project TEXT REFERENCES projects (id) ON DELETE SET NULL,
  model TEXT,
  pinned_at REAL,
  created_at REAL NOT NULL,
  updated_at REAL NOT NULL,
  deleted_at REAL
);
CREATE INDEX chats_by_time ON chats (updated_at DESC) WHERE deleted_at IS NULL;

-- A chat is a tree. Messages with the same parent are versions of each other, and exactly one of them is shown.
CREATE TABLE messages (
  id TEXT PRIMARY KEY,
  chat TEXT NOT NULL REFERENCES chats (id) ON DELETE CASCADE,
  parent TEXT REFERENCES messages (id) ON DELETE CASCADE,
  shown INTEGER NOT NULL DEFAULT 1,
  role TEXT NOT NULL CHECK (role IN ('person', 'assistant')),
  state TEXT NOT NULL CHECK (state IN ('writing', 'done', 'stopped', 'failed', 'interrupted')),
  problem TEXT,
  model TEXT,
  sent_key TEXT UNIQUE,
  created_at REAL NOT NULL,
  finished_at REAL
);
CREATE INDEX messages_by_chat ON messages (chat, created_at);
CREATE UNIQUE INDEX one_shown_version ON messages (chat, ifnull(parent, '')) WHERE shown = 1;

-- What a message is made of, in order: text, thoughts, steps, files.
CREATE TABLE parts (
  id INTEGER PRIMARY KEY,
  message TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  position INTEGER NOT NULL,
  kind TEXT NOT NULL,
  text TEXT NOT NULL DEFAULT '',
  data TEXT,
  UNIQUE (message, position)
);

-- Files a person added. The content lies in the folder "files", named by its SHA-256.
CREATE TABLE files (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  type TEXT NOT NULL,
  size INTEGER NOT NULL,
  hash TEXT NOT NULL,
  created_at REAL NOT NULL
);

-- What the model gets instead of the older part of a long chat, up to and including the message `until`.
CREATE TABLE summaries (
  until TEXT PRIMARY KEY REFERENCES messages (id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  created_at REAL NOT NULL
);
