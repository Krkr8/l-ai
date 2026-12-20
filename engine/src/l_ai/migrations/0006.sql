-- Messages that come by themselves at a set time.
CREATE TABLE scheduled (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  days TEXT NOT NULL,                         -- JSON list: 0 is Monday
  time TEXT NOT NULL,                         -- HH:MM, by the clock of this computer
  wish TEXT NOT NULL,                         -- what it should say, in the words of the person
  lookups TEXT NOT NULL DEFAULT '[]',         -- JSON: connector, its name, and the tool and values if the person chose
  ahead INTEGER NOT NULL DEFAULT 0,           -- how many days after the day itself count
  model TEXT,                                 -- empty: the one for new chats
  useful INTEGER NOT NULL DEFAULT 6,          -- hours in which it still makes sense when the computer was off
  enabled INTEGER NOT NULL DEFAULT 1,
  example TEXT,                               -- which of the ready examples it was made from
  since REAL NOT NULL,                        -- nothing from before this moment is sent
  created_at REAL NOT NULL
);

-- Each time of each message, once. The time is the one on the clock, so a clock that goes back can't send it again.
CREATE TABLE sent (
  scheduled TEXT NOT NULL REFERENCES scheduled (id) ON DELETE CASCADE,
  slot TEXT NOT NULL,                         -- 2026-03-29 07:30
  state TEXT NOT NULL CHECK (state IN ('begun', 'done', 'missed')),
  message TEXT REFERENCES messages (id) ON DELETE SET NULL,
  at REAL NOT NULL,
  PRIMARY KEY (scheduled, slot)
) WITHOUT ROWID;

-- How much a lookup may have said that nobody saw, in bits: see leaks.py.
ALTER TABLE actions ADD COLUMN spent REAL NOT NULL DEFAULT 0;
-- A summary from before connectors could be private may hold their words.
DELETE FROM summaries WHERE until IN (SELECT id FROM messages WHERE chat IN (SELECT chat FROM messages WHERE id IN
  (SELECT message FROM turns WHERE private UNION SELECT message FROM actions WHERE private)));

ALTER TABLE chats ADD COLUMN kind TEXT;       -- today: the chat that collects them
