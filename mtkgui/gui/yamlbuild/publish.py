# -*- coding: utf-8 -*-
"""Draft / Final YAML publishing with fixed naming, version compare
and archiving (V4.0 rule 5.4).

Fixed naming (unified with the project Save-as name, user direction
2026-10-13):

    Draft: [Project Part#]_[Core ID]_[Batch#]_rev_1.x.x_Draft.yaml
    Final: [Project Part#]_[Core ID]_[Batch#]_rev_1.x.x_Final.yaml

The dynamic build version (interface_spec.md section 33) is embedded
in the YAML header (``built_with``) and in the archive copy file
names, keeping the canonical file names exactly compliant.
"""

from __future__ import annotations

import difflib
import os
import re
import shutil
from datetime import datetime
from pathlib import Path

import yaml

from mtkgui.gui.yamlbuild.model import YamlBuildModel
from mtkgui.project_config import clean_component
from mtkgui.version_info import get_version_info

ARCHIVE_DIR = "archive/yamlbuild"

_KIND_LABEL = {"draft": "Draft", "final": "Final"}

_FILENAME_RE = re.compile(
    r"^(?P<part>.+)_(?P<core>[^_]+)_(?P<batch>[^_]+)"
    r"_rev_(?P<version>\d+\.\d+\.\d+)"
    r"_(?P<kind>Draft|Final)\.yaml$")


def plan_filename(model: YamlBuildModel, kind: str) -> str:
    """Build the compliant Draft/Final file name.

    Args:
        model: The data model (Core ID / Part # / Batch # come from
               the Design Input module).
        kind:  ``"draft"`` or ``"final"``.

    Returns:
        e.g. ``MTK12345_IMXRT700_MP-(Production)_rev_1.0.0_Draft.yaml``.

    Raises:
        ValueError: kind is invalid or Design Input is missing.
    """
    if kind not in ("draft", "final"):
        raise ValueError(f"kind must be draft|final, got {kind!r}")
    design = model.get_params("design_input")
    # T7 field mapping: Product ID carries the Core ID (legacy files
    # keep the old core_id key - read it as a fallback)
    core = str(design.get("product_id")
               or design.get("core_id") or "").strip()
    part = str(design.get("part_number") or "").strip()
    if not core or not part:
        raise ValueError(
            "Design Input must provide Core ID and Project Part # "
            "before building a plan file")
    batch = str(design.get("batch") or "").strip() or "freebatch"
    return (f"{clean_component(part, 'PROJECT')}_"
            f"{clean_component(core, '00000')}_"
            f"{clean_component(batch, 'freebatch')}_"
            f"rev_{model.plan_version}_{_KIND_LABEL[kind]}.yaml")


def build_plan_document(model: YamlBuildModel, kind: str) -> dict:
    """Compose the full plan document (header + effective modules).

    Args:
        model: The data model.
        kind:  ``"draft"`` or ``"final"``.

    Returns:
        Dict with a ``plan`` header (kind, plan_version, core/part,
        created_at, built_with dynamic version) plus the effective
        ``yaml_build`` section (enabled modules only).
    """
    document = model.to_effective_dict()
    design = model.get_params("design_input")
    document["plan"] = {
        "kind": kind,
        "plan_version": model.plan_version,
        # T7 mapping: Product ID carries the Core ID (legacy core_id
        # key kept as a fallback for old projects)
        "core_id": str(design.get("product_id")
                       or design.get("core_id") or "").strip(),
        "part_number": str(design.get("part_number") or "").strip(),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "built_with": get_version_info().suffix(),
        "locked": kind == "final",
    }
    return document


def publish(model: YamlBuildModel, kind: str, out_dir: str | Path) -> Path:
    """Generate and write one plan file (Draft or Final).

    Args:
        model:   The data model (must be valid; the page validates
                 before calling).
        kind:    ``"draft"`` or ``"final"``.
        out_dir: Target directory (created when missing).

    Returns:
        The written file path.

    Raises:
        ValueError: Design Input incomplete or invalid kind.
        OSError:    The file could not be written.
    """
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    path = out / plan_filename(model, kind)
    document = build_plan_document(model, kind)
    path.write_text(
        yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
        encoding="utf-8")
    return path


def write_plan_document(document: dict, path: str | Path) -> Path:
    """Write *document* to *path* atomically (temp file + replace).

    M170: the padlock commit uses this so a failure (a read-only folder,
    a full disk) never leaves a half-written deliverable behind - the
    target either keeps its previous content or receives the complete
    document.
    """
    target = Path(path)
    if target.suffix.lower() not in (".yaml", ".yml"):
        target = target.with_suffix(".yaml")
    target.parent.mkdir(parents=True, exist_ok=True)
    temp = target.with_name(f"{target.name}.tmp")
    try:
        temp.write_text(
            yaml.safe_dump(document, sort_keys=False, allow_unicode=True),
            encoding="utf-8")
        os.replace(temp, target)
    finally:
        if temp.exists():
            temp.unlink()
    return target


def verify_plan_roundtrip(path: str | Path,
                          document: dict | None = None) -> tuple[bool, str]:
    """Read *path* back with the normal loader and compare (M170).

    A ``locked`` module must mean "the file on disk reads back": the
    written file is loaded into a FRESH model and the plan version, the
    module count and every key of every module are compared against what
    was written (``document``) or, when it is omitted, against the fresh
    model's own effective document.

    Returns ``(ok, reason)``; ``reason`` is empty when the round trip is
    faithful.
    """
    from mtkgui import project_config

    try:
        config = project_config.load_config(str(path))
    except Exception as exc:                    # noqa: BLE001 - report it
        return False, f"cannot read it back: {exc}"
    if not isinstance(config, dict) or "yaml_build" not in config:
        return False, "the file has no yaml_build section"
    fresh = YamlBuildModel()
    errors = fresh.apply_yaml_dict(config, validate_no_ui=False)
    if errors:
        return False, "; ".join(errors)
    written = document if isinstance(document, dict) else None
    expected_plan = str(((written or {}).get("plan") or {})
                        .get("plan_version", ""))
    loaded_plan = str((config.get("plan") or {}).get("plan_version", ""))
    if written is not None and loaded_plan != expected_plan:
        return False, (f"plan version {loaded_plan!r} != {expected_plan!r}")
    written_section = ((written or {}).get("yaml_build")
                       or fresh.to_effective_dict().get("yaml_build") or {})
    loaded_section = config.get("yaml_build") or {}
    if str(written_section.get("plan_version")) != \
            str(loaded_section.get("plan_version")):
        return False, (f"plan version {loaded_section.get('plan_version')!r}"
                       f" != {written_section.get('plan_version')!r}")
    written_modules = written_section.get("modules") or {}
    loaded_modules = loaded_section.get("modules") or {}
    if len(written_modules) != len(loaded_modules):
        return False, (f"module count {len(loaded_modules)} != "
                       f"{len(written_modules)}")
    for key, params in written_modules.items():
        other = loaded_modules.get(key)
        if not isinstance(other, dict):
            return False, f"module {key!r} missing after the reload"
        if set(params) != set(other):
            missing = sorted(set(params) - set(other))
            extra = sorted(set(other) - set(params))
            return False, (f"module {key!r} keys differ "
                           f"(missing {missing}, extra {extra})")
        for name, value in params.items():
            if other[name] != value:
                return False, f"module {key!r}.{name} differs"
    return True, ""


def archive_copy(path: str | Path, archive_root: str | Path,
                 project_key: str = "") -> Path:
    """Copy a published plan into the archive, suffixed with the
    dynamic build version and a timestamp (audit trail).

    Copies are stored under the project key sub-directory, so version
    records survive restarts and project switches without mixing
    tenants.

    Args:
        path:         Published plan file.
        archive_root: Archive base directory (created when missing).
        project_key:  Tenant/project identity for isolation.

    Returns:
        The archive copy path.
    """
    src = Path(path)
    dest_dir = Path(archive_root) / ARCHIVE_DIR
    if project_key:
        dest_dir = dest_dir / re.sub(r"[^A-Za-z0-9._-]", "_", project_key)
    dest_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    dest = dest_dir / f"{src.stem}_{stamp}_{get_version_info().suffix()}"
    dest = dest.with_suffix(".yaml")
    shutil.copy2(src, dest)
    return dest


def compare_plans(left_path: str | Path, right_path: str | Path) -> str:
    """Unified diff of two plan files (version compare).

    Args:
        left_path:  Baseline plan file.
        right_path: Candidate plan file.

    Returns:
        Unified diff text (empty when identical).
    """
    left = Path(left_path).read_text(encoding="utf-8").splitlines()
    right = Path(right_path).read_text(encoding="utf-8").splitlines()
    return "\n".join(difflib.unified_diff(
        left, right,
        fromfile=Path(left_path).name, tofile=Path(right_path).name,
        lineterm=""))


def parse_plan_name(name: str) -> dict | None:
    """Parse a compliant plan file name into its parts.

    Args:
        name: File name (with or without directories).

    Returns:
        Dict with part / core / batch / version / kind keys (kind is
        ``"Draft"`` / ``"Final"``), or ``None`` when the name is not
        compliant.  Legacy ``Plan_..._build_...`` names no longer
        parse (best-effort by design).
    """
    match = _FILENAME_RE.match(Path(name).name)
    if match is None:
        return None
    return match.groupdict()
