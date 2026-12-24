-- What the person wants to be reminded of. The time is that of the clock on the wall, so it moves along with the person.
CREATE TABLE reminders (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  text TEXT NOT NULL,
  at TEXT NOT NULL,
  again TEXT NOT NULL DEFAULT '' CHECK (again IN ('', 'day', 'weekday', 'week')),
  chat TEXT REFERENCES chats (id) ON DELETE SET NULL,
  -- When it was said, until the person has seen it. NULL: it lies ahead.
  told TEXT,
  created_at REAL NOT NULL
);
CREATE INDEX reminders_at ON reminders (at);
