-- What a connector said stays private, also after the connector is gone or was set differently.
ALTER TABLE actions ADD COLUMN private INTEGER NOT NULL DEFAULT 0;
UPDATE actions SET private = 1 WHERE connector IN (SELECT id FROM connectors WHERE local_only);
UPDATE turns SET private = 1 WHERE connector IN (SELECT id FROM connectors WHERE local_only);
