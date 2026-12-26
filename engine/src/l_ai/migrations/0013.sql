-- What a reply took, as far as the model says it: {"read": tokens, "written": tokens, "seconds": s, "cost": dollars}
ALTER TABLE messages ADD COLUMN usage TEXT;
