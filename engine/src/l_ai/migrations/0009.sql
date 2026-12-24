-- The person's other devices that were added with a code. The id is the key that a device proves to have.
CREATE TABLE devices (
  id TEXT PRIMARY KEY,
  name TEXT NOT NULL,
  added_at REAL NOT NULL,
  seen_at REAL
);
