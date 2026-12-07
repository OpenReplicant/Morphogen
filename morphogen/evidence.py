"""Evidence: an append-only, hash-chained log of claims with their support, in SQLite.

Each record carries the hash of the one before it, so an edit shows up in `verify`. SQLite triggers
refuse UPDATE and DELETE; whoever can write the file can drop them, and the chain then shows the
edit. The file lives in git's own directory (`<git common dir>/morphogen/evidence.db`), so candidate
commits cannot sweep it up, branch switches cannot lose it, and every worktree shares it.

A log rewritten from an edited record to its end, every hash recomputed, is a chain again. What shows it is
an anchor: a record's seq and hash kept where the log's writer cannot rewrite it (a mapper's copy of the
file, a head sent to someone else). `verify_against` checks the log still agrees with them.

Every record is also written, one line of canonical JSON in seq order, to a JSON Lines file (the contract's
file for a mapper, docs/contract.md): `evidence.jsonl` beside the log, or `evidence_file` in
morphogen.local.yaml. The file is a copy and catches up on the next append if it falls behind; the log
decides.

Trust: measured (the judge, on the real system), simulated (the judge, on a model), stated (from a
source), inferred (reasoned), asserted (the operator's say-so). Only the judge writes measured or
simulated records.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Any

TRUST = ("measured", "simulated", "stated", "inferred", "asserted")
GENESIS = "0" * 64


def canonical(obj: Any) -> str:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def record_hash(record: dict) -> str:
    return hashlib.sha256(canonical({k: v for k, v in record.items() if k != "hash"}).encode()).hexdigest()


def default_path(root: Path) -> Path:
    common = subprocess.run(["git", "rev-parse", "--git-common-dir"], cwd=root, capture_output=True,
                            text=True, check=True).stdout.strip()
    d = (Path(root) / common).resolve() / "morphogen"
    d.mkdir(parents=True, exist_ok=True)
    return d / "evidence.db"


def anchor_list(text: str) -> list[tuple[int, str]]:
    """`SEQ:HASH`, or the path of a JSON Lines copy of the log (every record's seq and hash in it)."""
    if ":" in text and not Path(text).exists():
        seq, _, h = text.partition(":")
        if not seq.isdigit() or len(h) != 64:
            raise ValueError("an anchor is SEQ:HASH (a 64-character SHA-256) or a JSON Lines copy of the log")
        return [(int(seq), h)]
    out = []
    for n, line in enumerate(Path(text).read_text().splitlines(), start=1):
        if line.strip():
            rec = json.loads(line)
            if not isinstance(rec.get("seq"), int) or not isinstance(rec.get("hash"), str):
                raise ValueError(f"{text}: line {n} has no seq and hash")
            out.append((rec["seq"], rec["hash"]))
    return out


class Evidence:
    def __init__(self, path: Path, file: Path | None = None):
        self.path = Path(path)
        self.file = Path(file) if file else self.path.with_suffix(".jsonl")
        self.path.parent.mkdir(parents=True, exist_ok=True)
        c = self._connect()
        try:
            c.execute("CREATE TABLE IF NOT EXISTS evidence (seq INTEGER PRIMARY KEY, hash TEXT NOT NULL, "
                      "prev TEXT NOT NULL, raw TEXT NOT NULL)")
            for op in ("UPDATE", "DELETE"):
                c.execute(f"CREATE TRIGGER IF NOT EXISTS evidence_no_{op.lower()} BEFORE {op} ON evidence "
                          "BEGIN SELECT RAISE(ABORT, 'evidence is append-only'); END")
        finally:
            c.close()

    @classmethod
    def for_project(cls, root: Path) -> Evidence:
        from .project import local_config
        named = local_config(root).get("evidence_file")
        return cls(default_path(root), (Path(root) / Path(named).expanduser()) if named else None)

    def _connect(self) -> sqlite3.Connection:
        c = sqlite3.connect(self.path, timeout=30, isolation_level=None)
        c.execute("PRAGMA journal_mode=WAL")
        return c

    def append(self, record: dict) -> dict:
        if not isinstance(record, dict):
            raise ValueError("a record is a mapping")
        if record.get("trust") not in TRUST:
            raise ValueError(f"trust must be one of {', '.join(TRUST)}")
        if not record.get("claim") or not record.get("by"):
            raise ValueError("a record needs 'claim' and 'by'")
        c = self._connect()
        try:
            c.execute("BEGIN IMMEDIATE")  # take the write lock first: two writers cannot fork the chain
            last = c.execute("SELECT seq, hash FROM evidence ORDER BY seq DESC LIMIT 1").fetchone()
            rec = dict(record)
            rec["seq"] = last[0] + 1 if last else 1
            rec["at"] = rec.get("at") or time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
            rec["prev"] = last[1] if last else GENESIS
            rec.pop("hash", None)
            rec["hash"] = record_hash(rec)
            c.execute("INSERT INTO evidence (seq, hash, prev, raw) VALUES (?, ?, ?, ?)",
                      (rec["seq"], rec["hash"], rec["prev"], canonical(rec)))
            c.execute("COMMIT")
        except BaseException:
            c.execute("ROLLBACK")
            raise
        finally:
            c.close()
        try:
            self._mirror()
        except OSError:
            pass                 # the record is in the log; the file catches up on the next append
        return rec

    def _mirror(self) -> None:
        """Append to the file the records it lacks (all of them if it is gone), under a lock. A file holding more
        lines than the log has records is left alone: `file_status` reports it."""
        self.file.parent.mkdir(parents=True, exist_ok=True)
        with open(self.file, "a+", encoding="utf-8") as f:
            fcntl.flock(f, fcntl.LOCK_EX)
            f.seek(0)
            have = sum(1 for line in f if line.strip())
            c = self._connect()
            try:
                rows = c.execute("SELECT raw FROM evidence WHERE seq > ? ORDER BY seq", (have,)).fetchall()
            finally:
                c.close()
            f.seek(0, 2)
            f.writelines(raw + "\n" for (raw,) in rows)

    def dump(self) -> list[dict]:
        c = self._connect()
        try:
            return [json.loads(r) for (r,) in c.execute("SELECT raw FROM evidence ORDER BY seq")]
        finally:
            c.close()

    def head(self) -> dict | None:
        """The latest record's seq and hash: the anchor to keep where the log's writer cannot rewrite it."""
        c = self._connect()
        try:
            last = c.execute("SELECT seq, hash FROM evidence ORDER BY seq DESC LIMIT 1").fetchone()
        finally:
            c.close()
        return {"seq": last[0], "hash": last[1]} if last else None

    def export(self, dest: Path) -> int:
        """The whole log as JSON Lines in seq order, as the file holds it. Returns the number of records."""
        rows = self.dump()
        Path(dest).write_text("".join(canonical(r) + "\n" for r in rows), encoding="utf-8")
        return len(rows)

    @staticmethod
    def anchors(text: str) -> list[tuple[int, str]]:
        return anchor_list(text)

    def verify_against(self, anchors: list[tuple[int, str]]) -> int | None:
        """The first anchored seq the log no longer holds with that hash (rewritten or dropped), or None."""
        have = {r.get("seq"): r.get("hash") for r in self.dump()}
        for seq, h in sorted(anchors):
            if have.get(seq) != h:
                return seq
        return None

    def file_status(self) -> dict:
        """Whether the JSON Lines file matches the log: matches, behind (it catches up on the next append),
        differs (a line edited, or more lines than records), or missing."""
        if not self.file.exists():
            return {"file": "missing"}
        lines = [x for x in self.file.read_text(encoding="utf-8").splitlines() if x.strip()]
        raws = [canonical(r) for r in self.dump()]
        for i, line in enumerate(lines, start=1):
            if i > len(raws) or line != raws[i - 1]:
                return {"file": "differs", "at": i}
        return {"file": "matches"} if len(lines) == len(raws) else {"file": "behind", "lines": len(lines)}

    def verify(self) -> tuple[bool, int | None]:
        prev = GENESIS
        for i, rec in enumerate(self.dump(), start=1):
            if rec.get("prev") != prev or rec.get("seq") != i or record_hash(rec) != rec.get("hash"):
                return False, i
            prev = rec["hash"]
        return True, None

    def query(self, contains: str | None = None, by: str | None = None, limit: int = 20,
              where: dict[str, Any] | None = None) -> list[dict]:
        """Newest first."""
        out = []
        for rec in reversed(self.dump()):
            if by and rec.get("by") != by:
                continue
            if contains and contains.lower() not in canonical(rec).lower():
                continue
            if where and any(rec.get(k) != v for k, v in where.items()):
                continue
            out.append(rec)
            if len(out) >= limit:
                break
        return out

    def report(self, against: list[str] | None = None) -> dict:
        """The log's check, for the command line and the MCP server: the chain, the anchors given (each
        `SEQ:HASH` or a JSON Lines copy), the file, and the head to keep as the next anchor."""
        ok, at = self.verify()
        out = {"chain": "intact" if ok else f"broken at record {at}", "records": len(self.dump()),
               "path": str(self.path), **self.file_status(), "file_path": str(self.file), "head": self.head()}
        if against:
            bad = self.verify_against([a for text in against for a in anchor_list(text)])
            out["anchors"] = "agree" if bad is None else f"record {bad} is not what the anchor holds"
        return out

    def intact(self, report: dict) -> bool:
        return report["chain"] == "intact" and report.get("anchors", "agree") == "agree"
