CREATE TABLE IF NOT EXISTS runs (
  run_id TEXT PRIMARY KEY, skill_path TEXT NOT NULL, skill_name TEXT NOT NULL,
  content_sha256 TEXT, hash_version INTEGER NOT NULL,
  started_at TEXT NOT NULL, finished_at TEXT NOT NULL,
  status TEXT NOT NULL CHECK (status IN ('completed','timeout','error')),
  stages TEXT NOT NULL,
  coverage TEXT NOT NULL,
  tool_version TEXT NOT NULL, semgrep_version TEXT, rules_sha256 TEXT,
  reader_label TEXT,
  reader_answered_by TEXT,
  agent_label TEXT
);
CREATE TABLE IF NOT EXISTS findings (
  run_id TEXT NOT NULL REFERENCES runs(run_id), source TEXT NOT NULL, rule_id TEXT NOT NULL,
  severity TEXT NOT NULL CHECK (severity IN ('info','low','medium','high','critical','error')),
  file TEXT NOT NULL, line INTEGER, excerpt TEXT NOT NULL, evidence_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS verdicts (
  run_id TEXT PRIMARY KEY REFERENCES runs(run_id),
  decision TEXT NOT NULL CHECK (decision IN ('BLOCK','ASK','ALLOW')),
  reason TEXT NOT NULL, detail TEXT NOT NULL,
  approval_id TEXT,
  payload_hash TEXT NOT NULL, prev_hash TEXT NOT NULL, decided_at TEXT NOT NULL
);
