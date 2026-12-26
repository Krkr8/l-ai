-- A chat is followed from each message to the ones below it. Without this, that went through the messages of all chats.
CREATE INDEX messages_by_parent ON messages (parent);
