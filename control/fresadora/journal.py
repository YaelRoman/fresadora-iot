"""Local event journal: one JSON-lines file per job, so nothing is lost when
Node-RED or MariaDB are down. File 0 holds events that belong to no job."""
from __future__ import annotations

import json
import os
from pathlib import Path

START = "iniciado"
END = {"terminado", "cancelado", "falla", "interrumpido"}
MACHINE = 0     # journal id for events without a job
MAX_MACHINE_BYTES = 1_000_000


class Journal:
    def __init__(self, dir: Path):
        self.dir = Path(dir)
        self.dir.mkdir(parents=True, exist_ok=True)

    def _path(self, job_id: int) -> Path:
        return self.dir / f"{int(job_id)}.jsonl"

    def job_ids(self) -> list[int]:
        ids = [int(p.stem) for p in self.dir.glob("*.jsonl") if p.stem.isdigit()]
        return sorted(i for i in ids if i != MACHINE)

    def next_id(self) -> int:
        """Reserve the next job id. Ids are never reused, even if journal files are deleted
        or a write failed: MariaDB keys its rows by them."""
        counter = self.dir / "siguiente"
        try:
            last = int(counter.read_text().strip())
        except (OSError, ValueError):
            last = 0
        ids = self.job_ids()
        new = max(last, ids[-1] if ids else 0) + 1
        try:
            counter.write_text(str(new))
        except OSError:
            pass
        return new

    def append(self, job_id: int | None, payload: dict) -> None:
        path = self._path(job_id or MACHINE)
        if not job_id:
            try:        # the machine-level file is the only one that grows without end
                if path.stat().st_size > MAX_MACHINE_BYTES:
                    path.replace(path.with_suffix(".jsonl.1"))
            except OSError:
                pass
        with path.open("a", encoding="utf-8", errors="replace") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n")
            handle.flush()
            os.fsync(handle.fileno())

    def events(self, job_id: int) -> list[dict]:
        path = self._path(job_id)
        if not path.exists():
            return []
        result = []
        for line in path.read_text(encoding="utf-8").splitlines():
            try:
                result.append(json.loads(line))
            except ValueError:
                continue    # a line cut short by a power loss
        return result

    def open_job(self) -> int | None:
        """Last job that started and has no end event."""
        for job_id in reversed(self.job_ids()):
            kinds = {e.get("tipo") for e in self.events(job_id)}
            if START in kinds:
                return None if kinds & END else job_id
        return None
