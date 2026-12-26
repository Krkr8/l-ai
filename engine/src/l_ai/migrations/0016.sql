-- What the person wrote while a reply was still being written. It is sent when that is done.
CREATE TABLE ahead (
  chat TEXT PRIMARY KEY REFERENCES chats (id) ON DELETE CASCADE,
  text TEXT NOT NULL,
  files TEXT NOT NULL, -- their ids
  quotes TEXT NOT NULL, -- each with its message, its words and what is said about it
  sent_key TEXT NOT NULL -- of what came last
) STRICT;
