# -*- coding: utf-8 -*-
"""Draft / Release YAML publishing with fixed naming, version compare
and archiving.

Two artifact classes, one naming module:

    Draft:   [Part#]_[Core ID]_[Batch#]_rev_1.x.x_Draft.yaml
    Release: [Part#]_[Core ID]_[Batch#]_HW-<hw>_SW-<sw>_rev-1.x.x.yaml

A Draft is an unfinished working file: it can be loaded and edited, but
it is never runnable.  A Release is Node 07's output - every required
upstream node was locked, the model validated, and the file carries
``plan.kind: release`` plus ``plan.locked: true``.  The runtime gate
reads ``plan.kind`` only (a file name can be renamed by the operator).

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
from mtkgui.project_config import clean_component, clean_release_component
from mtkgui.version_info import get_version_info

ARCHIVE_DIR = "archive/yamlbuild"

#: kind -> the ``plan.kind`` value written into the document
_KIND_VALUE = {"draft": "draft", "release": "release"}

_FILENAME_RE = re.compile(
    r"^(?P<part>.+)_(?P<core>[^_]+)_(?P<batch>[^_]+)"
    r"_rev_(?P<version>\d+\.\d+\.\d+)"
    r"_(?P<kind>Draft)\.yaml$")

_RELEASE_RE = re.compile(
    r"^(?P<part>.+)_(?P<core>[^_]+)_(?P<batch>[^_]+)"
    r"_HW-(?P<hw>.+)_SW-(?P<sw>.+)_rev-(?P<version>\d+\.\d+\.\d+)"
    r"\.yaml$")

#: the three plan scopes Node 07 can see
SCOPE_LABEL = {"full": "Full · ICT + FCT", "ict": "ICT only",
               "fct": "FCT only"}


def _check_kind(kind: str) -> str:
    """Normalise a plan kind or raise (``final`` is gone)."""
    value = str(kind or "").strip().lower()
    if value == "final":
        raise ValueError(
            "kind 'final' is no longer supported - Node 07 writes 'release'")
    if value not in _KIND_VALUE:
        raise ValueError(f"kind must be draft|release, got {kind!r}")
    return value


def _flag(design: dict, name: str) -> bool:
    """Read one Design Input block switch (default on)."""
    return str(design.get(name, "true")).lower() not in ("false", "0", "no")


def plan_scope(model: YamlBuildModel) -> str:
    """The plan scope derived from Design Input: full / ict / fct."""
    design = model.get_params("design_input") or {}
    ict_on, fct_on = _flag(design, "ict_block_enabled"), \
        _flag(design, "fct_block_enabled")
    if ict_on and fct_on:
        return "full"
    if ict_on:
        return "ict"
    if fct_on:
        return "fct"
    return "none"


def release_required_keys(model: YamlBuildModel) -> tuple[str, ...]:
    """The upstream node keys a release of this plan must have locked."""
    from mtkgui.gui.yamlbuild import steps_v2

    design = model.get_params("design_input") or {}
    keys = steps_v2.enabled_step_keys(
        _flag(design, "ict_block_enabled"),
        _flag(design, "fct_block_enabled"))
    return tuple(k for k in keys if k != "apply_save")


def plan_filename(model: YamlBuildModel, kind: str) -> str:
    """Build the compliant Draft / Release file name.

    Args:
        model: The data model (Core ID / Part # / Batch # come from
               the Design Input module).
        kind:  ``"draft"`` or ``"release"``.

    Returns:
        Draft:   ``MTK12345_IMXRT700_MP-(Production)_rev_1.0.0_Draft.yaml``
        Release: ``MTK12345_IMXRT700_MP-Production_HW-RevA_SW-1.3.2_rev-1.0.0.yaml``

    Raises:
        ValueError: kind is invalid or Design Input is missing.
    """
    value = _check_kind(kind)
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
    if value == "draft":
        return (f"{clean_component(part, 'PROJECT')}_"
                f"{clean_component(core, '00000')}_"
                f"{clean_component(batch, 'freebatch')}_"
                f"rev_{model.plan_version}_Draft.yaml")
    hw = str(design.get("hw_version") or "").strip()
    sw = str(design.get("sw_version") or "").strip()
    if not hw or not sw:
        raise ValueError(
            "Design Input must provide Hardware and Software versions "
            "before a release file can be named")
    return (f"{clean_release_component(part, 'PROJECT')}_"
            f"{clean_release_component(core, '00000')}_"
            f"{clean_release_component(batch, 'freebatch')}_"
            f"HW-{clean_release_component(hw, 'HW')}_"
            f"SW-{clean_release_component(sw, 'SW')}_"
            f"rev-{model.plan_version}.yaml")


def build_plan_document(model: YamlBuildModel, kind: str) -> dict:
    """Compose the plan document (header + effective modules).

    Args:
        model: The data model.
        kind:  ``"draft"`` or ``"release"``.

    Returns:
        Dict with the ``plan`` header plus the effective ``yaml_build``
        section (enabled modules only).  A release header additionally
        carries the identity fields and the release evidence
        (``scope`` / ``released_at`` / ``nodes_locked``).
    """
    value = _check_kind(kind)
    document = model.to_effective_dict()
    design = model.get_params("design_input")
    plan = {
        "kind": _KIND_VALUE[value],
        "plan_version": model.plan_version,
        # T7 mapping: Product ID carries the Core ID (legacy core_id
        # key kept as a fallback for old projects)
        "core_id": str(design.get("product_id")
                       or design.get("core_id") or "").strip(),
        "part_number": str(design.get("part_number") or "").strip(),
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "built_with": get_version_info().suffix(),
        "locked": value == "release",
    }
    if value == "release":
        required = release_required_keys(model)
        plan.update({
            "scope": plan_scope(model),
            "batch": str(design.get("batch") or "").strip(),
            "hw_version": str(design.get("hw_version") or "").strip(),
            "sw_version": str(design.get("sw_version") or "").strip(),
            "released_at": datetime.now().isoformat(timespec="seconds"),
            "nodes_locked": sum(1 for key in required
                                if model.is_locked(key)),
        })
    document["plan"] = plan
    return document


def publish(model: YamlBuildModel, kind: str, out_dir: str | Path) -> Path:
    """Generate and write one plan file (Draft or Release).

    This is the low-level writer; Node 07 is the only release entry and
    it validates the upstream locks before calling it.

    Args:
        model:   The data model.
        kind:    ``"draft"`` or ``"release"``.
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
        Draft:   ``{part, core, batch, version, kind: "Draft"}``.
        Release: ``{part, core, batch, hw, sw, version, kind: "Release"}``.
        ``None`` when the name is not compliant.
    """
    base = Path(name).name
    draft = _FILENAME_RE.match(base)
    if draft is not None:
        return draft.groupdict()
    release = _RELEASE_RE.match(base)
    if release is not None:
        parts = release.groupdict()
        parts["kind"] = "Release"
        return parts
    return None
