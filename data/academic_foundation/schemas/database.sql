PRAGMA foreign_keys = ON;
CREATE TABLE IF NOT EXISTS sources (
  source_id TEXT PRIMARY KEY, file_name TEXT NOT NULL, document_type TEXT, effective_year INTEGER,
  version TEXT, official_status TEXT NOT NULL, relative_path TEXT NOT NULL, page_count INTEGER,
  sha256 TEXT NOT NULL UNIQUE, used_for_structured_data INTEGER NOT NULL, used_for_rag INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS courses (
  course_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, program TEXT NOT NULL, course_code TEXT NOT NULL,
  course_name TEXT NOT NULL, credit_hours REAL NOT NULL, semester INTEGER, course_type TEXT, concentration_or_track TEXT,
  source_id TEXT NOT NULL, source_page INTEGER, approval_status TEXT NOT NULL,
  FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE UNIQUE INDEX IF NOT EXISTS idx_courses_unique_code ON courses(regulation, program, course_code) WHERE course_code NOT IN ('', '-');
CREATE TABLE IF NOT EXISTS prerequisite_rules (
  prerequisite_rule_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, rule_type TEXT NOT NULL,
  expression_json TEXT NOT NULL, source_id TEXT NOT NULL, source_page INTEGER, approval_status TEXT NOT NULL,
  FOREIGN KEY(course_id) REFERENCES courses(course_id), FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS rule_coverage (
  coverage_id TEXT PRIMARY KEY, course_id TEXT NOT NULL, relation_kind TEXT NOT NULL
    CHECK (relation_kind IN ('PREREQUISITE','COREQUISITE')),
  coverage_status TEXT NOT NULL CHECK (coverage_status IN ('COMPLETE_WITH_RULES','COMPLETE_NO_RULES','INCOMPLETE','UNKNOWN','UNSUPPORTED')),
  coverage_basis TEXT NOT NULL, rule_ids_json TEXT NOT NULL, evidence_note TEXT, source_id TEXT, source_page INTEGER,
  reviewed_by TEXT, reviewed_at TEXT, approval_status TEXT NOT NULL,
  FOREIGN KEY(course_id) REFERENCES courses(course_id),
  UNIQUE (course_id, relation_kind)
);
CREATE TABLE IF NOT EXISTS academic_rules (
  rule_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, program TEXT NOT NULL, rule_type TEXT NOT NULL,
  conditions_json TEXT NOT NULL, result_json TEXT NOT NULL, source_id TEXT NOT NULL, source_page INTEGER,
  approval_status TEXT NOT NULL, FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS program_requirements (
  requirement_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, program TEXT NOT NULL, requirement_type TEXT NOT NULL,
  requirement_group TEXT NOT NULL, payload_json TEXT NOT NULL, source_id TEXT NOT NULL, source_page INTEGER,
  approval_status TEXT NOT NULL, FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS elective_pools (
  pool_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, program TEXT NOT NULL, pool_name TEXT NOT NULL,
  payload_json TEXT NOT NULL, source_id TEXT NOT NULL, approval_status TEXT NOT NULL,
  FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS uel_modules (
  uel_module_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, module_code TEXT NOT NULL, module_name TEXT NOT NULL,
  credits REAL NOT NULL, level INTEGER NOT NULL, payload_json TEXT NOT NULL, source_id TEXT NOT NULL,
  approval_status TEXT NOT NULL, FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS uel_asu_mapping (
  mapping_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, uel_module_id TEXT NOT NULL, asu_course_id TEXT NOT NULL,
  mapping_type TEXT NOT NULL, weight_percent REAL NOT NULL, source_id TEXT NOT NULL, approval_status TEXT NOT NULL,
  FOREIGN KEY(uel_module_id) REFERENCES uel_modules(uel_module_id), FOREIGN KEY(source_id) REFERENCES sources(source_id)
);
CREATE TABLE IF NOT EXISTS conflicts (
  conflict_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, entity_type TEXT NOT NULL, entity_id TEXT NOT NULL,
  field TEXT NOT NULL, severity TEXT NOT NULL, status TEXT NOT NULL, payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS students (
  student_id TEXT PRIMARY KEY, regulation INTEGER NOT NULL, program TEXT NOT NULL, track TEXT
);
CREATE TABLE IF NOT EXISTS student_course_attempts (
  student_id TEXT NOT NULL, course_id TEXT NOT NULL, attempt_number INTEGER NOT NULL, term TEXT NOT NULL,
  academic_year TEXT NOT NULL, grade TEXT, grade_points REAL, credits_attempted REAL, credits_earned REAL,
  status TEXT NOT NULL, passed INTEGER NOT NULL, failed INTEGER NOT NULL, withdrawn INTEGER NOT NULL, repeated INTEGER NOT NULL,
  source TEXT, PRIMARY KEY(student_id, course_id, attempt_number), FOREIGN KEY(student_id) REFERENCES students(student_id)
);
CREATE TABLE IF NOT EXISTS current_registrations (
  student_id TEXT NOT NULL, course_id TEXT NOT NULL, term TEXT NOT NULL, academic_year TEXT NOT NULL,
  registration_status TEXT NOT NULL, PRIMARY KEY(student_id, course_id, term, academic_year)
);
CREATE TABLE IF NOT EXISTS academic_snapshots (
  student_id TEXT NOT NULL, snapshot_at TEXT NOT NULL, gpa REAL NOT NULL, earned_credit_hours REAL NOT NULL,
  registered_credit_hours REAL, academic_level TEXT, academic_standing TEXT, regulation INTEGER NOT NULL,
  program TEXT NOT NULL, track TEXT, PRIMARY KEY(student_id, snapshot_at)
);
