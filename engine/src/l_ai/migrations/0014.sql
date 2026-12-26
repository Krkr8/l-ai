-- An answer can bring several pictures now, not only the one of the screen.
UPDATE parts
SET data = json_remove(json_set(data, '$.pictures', json_array(json(json_extract(data, '$.picture')))), '$.picture')
WHERE kind = 'action' AND json_extract(data, '$.picture.id') IS NOT NULL;
