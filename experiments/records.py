"""File conventions shared by the CacheLab pipeline."""

from hashlib import file_digest
import json
import os
from pathlib import Path
import re
import subprocess
from time import perf_counter


def identifier(value):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", value):
        raise ValueError(f"invalid ID: {value!r}")
    return value


def sha256(path):
    with Path(path).open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def write_json(path, data):
    pending = path.with_suffix(path.suffix + ".tmp")
    pending.write_text(json.dumps(data, indent=2, ensure_ascii=True) + "\n", encoding="utf-8")
    pending.replace(path)


def attempt(root, run_id):
    run = Path(root) / identifier(run_id)
    run.mkdir(parents=True, exist_ok=True)
    number = 1
    while True:
        result = run / f"attempt-{number:03d}"
        try:
            result.mkdir()
        except FileExistsError:
            number += 1
        else:
            return result


def execute(command, directory, stdout, stderr, metadata, *, environment=None):
    path = directory / "run.json"
    record = dict(metadata, command=[str(arg) for arg in command], status="running")
    write_json(path, record)
    start = perf_counter()
    try:
        with (directory / stdout).open("wb") as out, (directory / stderr).open("wb") as err:
            settings = os.environ | environment if environment is not None else None
            record["exit_code"] = subprocess.run(record["command"], stdout=out, stderr=err,
                                                 env=settings, check=False).returncode
            if record["exit_code"]:
                raise ValueError(f"process exited with status {record['exit_code']}")
    except (OSError, ValueError) as error:
        record.update(status="failed", error=str(error))
    record["wall_seconds"] = round(perf_counter() - start, 3)
    write_json(path, record)
    return record
