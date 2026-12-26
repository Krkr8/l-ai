-- Files that belong to a project: every chat in it gets to read them.
CREATE TABLE project_files (
  project TEXT NOT NULL REFERENCES projects (id) ON DELETE CASCADE,
  file TEXT NOT NULL REFERENCES files (id) ON DELETE CASCADE,
  added_at REAL NOT NULL,
  PRIMARY KEY (project, file)
);
CREATE INDEX project_files_by_file ON project_files (file);
