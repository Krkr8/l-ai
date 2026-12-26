-- The words of the files, for searching. A file is cut into slices: that says where in it a word is. The slice with
-- `at` -1 is its name. The words themselves aren't kept twice, so the index alone can't be read.
CREATE TABLE file_pieces (
  id INTEGER PRIMARY KEY,
  file TEXT NOT NULL REFERENCES files (id) ON DELETE CASCADE,
  at INTEGER NOT NULL
);
CREATE INDEX file_pieces_by_file ON file_pieces (file);
CREATE VIRTUAL TABLE files_index USING fts5 (plain, content = '', contentless_delete = 1, tokenize = 'trigram');
CREATE TRIGGER file_pieces_gone AFTER DELETE ON file_pieces BEGIN
  DELETE FROM files_index WHERE rowid = old.id;
END;
-- The same numbers as SLICE, OVER and INDEXED in files.py.
INSERT INTO file_pieces (file, at)
  WITH RECURSIVE slices (file, at, letters) AS (
    SELECT id, 0, min(length(text), 2000000) FROM files WHERE text != ''
    UNION ALL SELECT file, at + 4000, letters FROM slices WHERE at + 4000 < letters
  ) SELECT file, at FROM slices UNION ALL SELECT id, -1 FROM files WHERE text != '';
INSERT INTO files_index (rowid, plain)
  SELECT file_pieces.id, plain(CASE WHEN at < 0 THEN name ELSE substr(text, at + 1, 4040) END)
  FROM file_pieces JOIN files ON files.id = file;

-- The message that a file belongs to is looked up often, and there are far more parts without a file.
CREATE INDEX parts_by_file ON parts (json_extract(data, '$.id')) WHERE kind = 'file';
