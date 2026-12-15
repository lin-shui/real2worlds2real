"""External branch/extension manifests (`astra_station_extension_v1`).

A branch joins the trunk through a task directory and tool manifests; an extension manifest is the optional index a site
uses to discover a branch's tool directories and to register the commands it provides.  The trunk does not name a branch,
language model, simulator or policy family: it loads the manifests, validates them and pins the tool manifests and adapter
files the campaign uses.

An extension manifest is a JSON object in an `extension_dirs` directory (site config, relative to the repository root or
absolute).  Paths in `tools` are relative to the manifest's directory.  `entrypoints` and `contracts` are metadata for
operators and adapters; adapters that execute external code must pin the files they call with `pin_files` on their tool
manifest (or list them in the adapter code the catalog already hashes).  See `policy_development/docs/extending.md`.
"""
from __future__ import annotations

from pathlib import Path

from .common import read, validate

EXTENSION_SCHEMA = {
    "type": "object",
    "required": ["schema", "id", "version", "description"],
    "properties": {
        "schema": {"const": "astra_station_extension_v1"},
        "id": {"type": "string", "pattern": "[a-z][a-z0-9_.-]*"},
        "version": {"type": "string", "minLength": 1},
        "description": {"type": "string", "minLength": 1},
        "tools": {"type": "array", "items": {"type": "string", "minLength": 1}, "minItems": 1},
        "entrypoints": {"type": "object",
                        "additionalProperties": {"type": "array", "items": {"type": "string"}, "minItems": 2}},
        "source": {"type": "object"},
        "contracts": {"type": "object"},
    },
}


def _abs(path, base: Path) -> Path:
    q = Path(str(path)).expanduser()
    return q if q.is_absolute() else (base / q)


def discover(dirs, repo: Path) -> list:
    """Load and validate the extension manifests in the given directories (relative to `repo` or absolute)."""
    out, ids = [], set()
    for entry in dirs or []:
        d = _abs(entry, Path(repo))
        if not d.is_dir():
            raise ValueError(f"extension directory not found: {d}")
        for p in sorted(d.glob("*.json")):
            m = read(p)
            validate(m, EXTENSION_SCHEMA)
            if m["id"] in ids:
                raise ValueError(f"duplicate extension id {m['id']}")
            ids.add(m["id"])
            for rel in m.get("tools", []):
                tool_dir = _abs(rel, p.parent)
                if not tool_dir.is_dir():
                    raise ValueError(f"extension {m['id']} names a missing tool directory: {tool_dir}")
            out.append({"path": str(p), "base": str(p.parent), "manifest": m})
    return out


def tool_dirs(extensions: list) -> list:
    """The tool directories named by loaded extension manifests."""
    out = []
    for e in extensions:
        base = Path(e["base"])
        out.extend(_abs(rel, base) for rel in e["manifest"].get("tools", []))
    return out
