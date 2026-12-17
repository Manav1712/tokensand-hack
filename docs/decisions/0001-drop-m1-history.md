# Drop the M1 history table

The M1 `runs` table stored one JSON blob per scan. The v0.2 history chain needs separate `runs`, `findings`, and `verdicts` tables, with a SHA-256 payload hash. Those shapes do not convert row by row.

On open, a database that still has the M1 `report_json` column is dropped and recreated from `schema/history.sql`. New installs create the chain tables directly. Approvals stay in `approvals.toml`, not in this database.
