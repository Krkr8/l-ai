-- Secrets that are only good for a while, such as a sign-in that has begun.
ALTER TABLE secrets ADD COLUMN until REAL;

CREATE TABLE connectors (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  address TEXT NOT NULL,
  enabled INTEGER NOT NULL DEFAULT 1,
  local_only INTEGER NOT NULL DEFAULT 0,      -- what it says never reaches a model in the cloud
  only_asked INTEGER NOT NULL DEFAULT 0,      -- looks something up only when asked to, or after a yes
  client_id TEXT,                             -- entered by hand, for servers that know their clients
  issuer TEXT,                                -- who that client ID belongs to
  token INTEGER NOT NULL DEFAULT 0,           -- an access token was entered by hand
  signed INTEGER NOT NULL DEFAULT 0,          -- signed in once
  problem TEXT,                               -- why it can't be used right now
  server TEXT NOT NULL DEFAULT '{}',          -- what it says about itself, as JSON
  confirmed_at REAL,                          -- when the person looked through its tools. Empty: never offered
  looked_at REAL,                             -- when its tools were last asked for
  used_at REAL,
  created_at REAL NOT NULL
);

CREATE TABLE tools (
  connector TEXT NOT NULL REFERENCES connectors (id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  position INTEGER NOT NULL,
  title TEXT NOT NULL,
  description TEXT NOT NULL,
  inputs TEXT NOT NULL,                       -- JSON Schema
  claims TEXT NOT NULL,                       -- what the server says about it, as JSON. Only a claim
  print TEXT NOT NULL,                        -- changes whenever anything above changes
  changes INTEGER NOT NULL,                   -- 1: asks before each use. Set by the person
  enabled INTEGER NOT NULL DEFAULT 1,
  confirmed TEXT,                             -- the print the person agreed to
  gone INTEGER NOT NULL DEFAULT 0,            -- the server doesn't have it any more
  PRIMARY KEY (connector, name)
) WITHOUT ROWID;

-- Everything that was looked up or changed, and every question whether to change something.
CREATE TABLE actions (
  id TEXT PRIMARY KEY,
  connector TEXT NOT NULL,                    -- kept after the connector is gone, and so is its name
  connector_name TEXT NOT NULL,
  tool TEXT NOT NULL,
  title TEXT NOT NULL,
  print TEXT NOT NULL,
  changes INTEGER NOT NULL,
  input TEXT NOT NULL,                        -- exactly what is sent, as JSON
  chat TEXT REFERENCES chats (id) ON DELETE SET NULL,
  message TEXT REFERENCES messages (id) ON DELETE SET NULL,
  part INTEGER,
  call TEXT NOT NULL DEFAULT '',              -- the model's name for this call
  state TEXT NOT NULL,                        -- asking, running, done, refused, unsure, not_sent, no, dropped
  created_at REAL NOT NULL,
  decided_at REAL,
  finished_at REAL
);
CREATE INDEX actions_by_time ON actions (created_at DESC);
CREATE INDEX actions_by_message ON actions (message);
CREATE INDEX actions_open ON actions (state) WHERE state IN ('asking', 'running');

-- What was said between a model and the tools during a reply, so that it can go on later, and be remembered.
CREATE TABLE turns (
  id INTEGER PRIMARY KEY,
  message TEXT NOT NULL REFERENCES messages (id) ON DELETE CASCADE,
  role TEXT NOT NULL CHECK (role IN ('assistant', 'tool')),
  text TEXT NOT NULL,
  data TEXT NOT NULL,
  connector TEXT,                             -- where a result came from
  private INTEGER NOT NULL DEFAULT 0          -- 1: must never reach a model in the cloud
);
CREATE INDEX turns_by_message ON turns (message, id);

ALTER TABLE summaries ADD COLUMN private INTEGER NOT NULL DEFAULT 0;
ALTER TABLE projects ADD COLUMN connectors TEXT;  -- JSON list of ids. Empty: all of them

-- A reply can now wait for a yes, which the old list of states didn't allow.
CREATE TABLE messages_new (
  id TEXT PRIMARY KEY,
  chat TEXT NOT NULL REFERENCES chats (id) ON DELETE CASCADE,
  parent TEXT REFERENCES messages (id) ON DELETE CASCADE,
  shown INTEGER NOT NULL DEFAULT 1,
  role TEXT NOT NULL CHECK (role IN ('person', 'assistant')),
  state TEXT NOT NULL CHECK (state IN ('writing', 'waiting', 'done', 'stopped', 'failed', 'interrupted')),
  problem TEXT,
  model TEXT,
  sent_key TEXT UNIQUE,
  created_at REAL NOT NULL,
  finished_at REAL
);
INSERT INTO messages_new (rowid, id, chat, parent, shown, role, state, problem, model, sent_key, created_at, finished_at)
  SELECT rowid, id, chat, parent, shown, role, state, problem, model, sent_key, created_at, finished_at FROM messages;
DROP TABLE messages;
ALTER TABLE messages_new RENAME TO messages;
CREATE INDEX messages_by_chat ON messages (chat, created_at);
CREATE UNIQUE INDEX one_shown_version ON messages (chat, ifnull(parent, '')) WHERE shown = 1;
