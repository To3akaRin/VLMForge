"""VLMForge 数据集契约、路径安全与内容寻址。"""

from __future__ import annotations

import hashlib
import io
import json
import shutil
import stat
import zipfile
from dataclasses import dataclass
from pathlib import Path, PurePosixPath
from typing import Any

import yaml
from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError
from PIL import Image, ImageOps, UnidentifiedImageError
from pydantic import ValidationError

from vlmforge.domain.models import BusinessRule, DatasetCase, DatasetManifest

_DEFAULT_MAX_FILE_BYTES = 32 * 1024 * 1024
_DEFAULT_MAX_TOTAL_BYTES = 1024 * 1024 * 1024
_DEFAULT_MAX_MEMBERS = 10_000
_DEFAULT_MAX_IMAGE_PIXELS = 40_000_000
_ALLOWED_IMAGE_SUFFIXES = {".png", ".jpg", ".jpeg", ".webp"}


class DatasetError(ValueError):
    """数据集格式、内容或安全校验失败。"""


@dataclass(frozen=True, slots=True)
class ImageHashes:
    """图片原始字节与规范化像素表示的哈希。"""

    raw_sha256: str
    normalized_sha256: str


@dataclass(frozen=True, slots=True)
class DatasetAsset:
    """数据集图片的可审计内容标识。"""

    case_id: str
    relative_path: str
    media_type: str
    size_bytes: int
    raw_sha256: str
    normalized_sha256: str


@dataclass(frozen=True, slots=True)
class DatasetBundle:
    """加载并完整验证后的不可变数据集快照。"""

    root: Path
    manifest: DatasetManifest
    prompt: str
    schema: dict[str, Any]
    rules: tuple[BusinessRule, ...]
    cases: tuple[DatasetCase, ...]
    assets: tuple[DatasetAsset, ...]
    digest: str


def _canonical_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _media_type(path: Path) -> str:
    suffix = path.suffix.lower()
    mapping = {
        ".png": "image/png",
        ".jpg": "image/jpeg",
        ".jpeg": "image/jpeg",
        ".webp": "image/webp",
    }
    try:
        return mapping[suffix]
    except KeyError as exc:
        raise DatasetError(f"不支持的图片格式: {path.name}") from exc


def resolve_safe_path(root: Path, relative_path: str, *, must_exist: bool = True) -> Path:
    """把数据集相对路径解析到根目录内，拒绝绝对路径与符号链接逃逸。"""

    if not relative_path or "\x00" in relative_path:
        raise DatasetError("不安全路径: 路径为空或包含 NUL")
    candidate_input = Path(relative_path)
    if candidate_input.is_absolute() or any(part == ".." for part in candidate_input.parts):
        raise DatasetError(f"不安全路径: {relative_path}")
    root_resolved = root.resolve(strict=True)
    try:
        candidate = (root_resolved / candidate_input).resolve(strict=must_exist)
    except (FileNotFoundError, RuntimeError, OSError) as exc:
        raise DatasetError(f"路径不存在或无法解析: {relative_path}") from exc
    if not candidate.is_relative_to(root_resolved):
        raise DatasetError(f"不安全路径: {relative_path}")
    if must_exist and not candidate.is_file():
        raise DatasetError(f"路径不是普通文件: {relative_path}")
    return candidate


def hash_image(path: Path, *, max_pixels: int = _DEFAULT_MAX_IMAGE_PIXELS) -> ImageHashes:
    """计算原始文件与确定性 PNG 像素表示的 SHA-256。"""

    raw = path.read_bytes()
    try:
        with Image.open(io.BytesIO(raw)) as source:
            if source.width * source.height > max_pixels:
                raise DatasetError(f"图片像素数量超过安全上限 {max_pixels}: {path.name}")
            source.verify()
        with Image.open(io.BytesIO(raw)) as source:
            normalized = ImageOps.exif_transpose(source)
            target_mode = "RGBA" if "A" in normalized.getbands() else "RGB"
            normalized = normalized.convert(target_mode)
            buffer = io.BytesIO()
            normalized.save(buffer, format="PNG", optimize=False, compress_level=9)
    except DatasetError:
        raise
    except (UnidentifiedImageError, OSError, ValueError) as exc:
        raise DatasetError(f"图片无法解码: {path.name}") from exc
    return ImageHashes(
        raw_sha256=_sha256_bytes(raw), normalized_sha256=_sha256_bytes(buffer.getvalue())
    )


def _load_json(path: Path, label: str) -> Any:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, OSError) as exc:
        raise DatasetError(f"{label} 不是有效的 UTF-8 JSON: {path.name}") from exc


def _load_cases(path: Path) -> tuple[DatasetCase, ...]:
    cases: list[DatasetCase] = []
    seen: set[str] = set()
    try:
        with path.open("r", encoding="utf-8") as handle:
            for line_number, raw_line in enumerate(handle, start=1):
                if not raw_line.strip():
                    continue
                try:
                    case = DatasetCase.model_validate_json(raw_line)
                except ValidationError as exc:
                    raise DatasetError(f"cases.jsonl 第 {line_number} 行无效: {exc}") from exc
                if case.case_id in seen:
                    raise DatasetError(f"重复的 case_id: {case.case_id}")
                seen.add(case.case_id)
                cases.append(case)
    except (UnicodeDecodeError, OSError) as exc:
        raise DatasetError(f"无法读取 cases.jsonl: {path.name}") from exc
    if not cases:
        raise DatasetError("cases.jsonl 至少需要一个样本")
    return tuple(cases)


def _load_manifest(root: Path) -> DatasetManifest:
    path = root / "dataset.yaml"
    if not path.is_file():
        raise DatasetError("缺少 dataset.yaml")
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return DatasetManifest.model_validate(raw)
    except (yaml.YAMLError, UnicodeDecodeError, OSError, ValidationError) as exc:
        raise DatasetError(f"dataset.yaml 无效: {exc}") from exc


def _load_rules(path: Path | None) -> tuple[BusinessRule, ...]:
    if path is None:
        return ()
    raw = _load_json(path, "规则文件")
    if not isinstance(raw, list):
        raise DatasetError("规则文件顶层必须是数组")
    try:
        rules = tuple(BusinessRule.model_validate(item) for item in raw)
    except ValidationError as exc:
        raise DatasetError(f"业务规则无效: {exc}") from exc
    ids = [rule.id for rule in rules]
    if len(ids) != len(set(ids)):
        raise DatasetError("业务规则 id 不允许重复")
    return rules


def load_dataset(root: str | Path) -> DatasetBundle:
    """加载目录数据集，并对契约、Schema、路径、图片和哈希做完整预检。"""

    root_path = Path(root)
    if not root_path.is_dir():
        raise DatasetError(f"数据集目录不存在: {root_path}")
    root_path = root_path.resolve(strict=True)
    manifest = _load_manifest(root_path)

    prompt_path = resolve_safe_path(root_path, manifest.prompt_path)
    schema_path = resolve_safe_path(root_path, manifest.schema_path)
    cases_path = resolve_safe_path(root_path, manifest.cases_path)
    rules_path = (
        resolve_safe_path(root_path, manifest.rules_path)
        if manifest.rules_path is not None
        else None
    )
    try:
        prompt = prompt_path.read_text(encoding="utf-8")
    except (UnicodeDecodeError, OSError) as exc:
        raise DatasetError("Prompt 必须是 UTF-8 文本") from exc
    if not prompt.strip():
        raise DatasetError("Prompt 不允许为空")

    schema_raw = _load_json(schema_path, "JSON Schema")
    if not isinstance(schema_raw, dict):
        raise DatasetError("JSON Schema 顶层必须是对象")
    try:
        Draft202012Validator.check_schema(schema_raw)
    except SchemaError as exc:
        raise DatasetError(f"JSON Schema Draft 2020-12 校验失败: {exc}") from exc

    cases = _load_cases(cases_path)
    rules = _load_rules(rules_path)
    assets: list[DatasetAsset] = []
    for case in cases:
        for relative_image in case.images:
            image_path = resolve_safe_path(root_path, relative_image)
            if image_path.suffix.lower() not in _ALLOWED_IMAGE_SUFFIXES:
                raise DatasetError(f"不支持的图片格式: {relative_image}")
            size = image_path.stat().st_size
            if size > _DEFAULT_MAX_FILE_BYTES:
                raise DatasetError(f"图片超过 {_DEFAULT_MAX_FILE_BYTES} 字节: {relative_image}")
            hashes = hash_image(image_path)
            assets.append(
                DatasetAsset(
                    case_id=case.case_id,
                    relative_path=relative_image,
                    media_type=_media_type(image_path),
                    size_bytes=size,
                    raw_sha256=hashes.raw_sha256,
                    normalized_sha256=hashes.normalized_sha256,
                )
            )

    digest_payload = {
        "manifest": manifest.model_dump(mode="json"),
        "prompt_sha256": _sha256_bytes(prompt.encode("utf-8")),
        "schema": schema_raw,
        "rules": [rule.model_dump(mode="json") for rule in rules],
        "cases": [case.model_dump(mode="json") for case in cases],
        "assets": [
            {
                "case_id": item.case_id,
                "relative_path": item.relative_path,
                "raw_sha256": item.raw_sha256,
                "normalized_sha256": item.normalized_sha256,
            }
            for item in assets
        ],
    }
    return DatasetBundle(
        root=root_path,
        manifest=manifest,
        prompt=prompt,
        schema=schema_raw,
        rules=rules,
        cases=cases,
        assets=tuple(assets),
        digest=_sha256_bytes(_canonical_json(digest_payload).encode("utf-8")),
    )


def _validate_zip_member(name: str) -> PurePosixPath:
    if not name or "\x00" in name or "\\" in name:
        raise DatasetError(f"ZIP 包含不安全路径: {name!r}")
    path = PurePosixPath(name)
    if path.is_absolute() or any(part in {"", ".", ".."} for part in path.parts):
        raise DatasetError(f"ZIP 包含不安全路径: {name}")
    return path


def safe_extract_zip(
    archive: str | Path,
    destination: str | Path,
    *,
    max_file_bytes: int = _DEFAULT_MAX_FILE_BYTES,
    max_total_bytes: int = _DEFAULT_MAX_TOTAL_BYTES,
    max_members: int = _DEFAULT_MAX_MEMBERS,
) -> Path:
    """在资源上限内安全解压 ZIP，拒绝 Zip Slip、符号链接和重复目标。"""

    archive_path = Path(archive)
    destination_path = Path(destination)
    try:
        handle = zipfile.ZipFile(archive_path)
    except (OSError, zipfile.BadZipFile) as exc:
        raise DatasetError("不是有效的 ZIP 文件") from exc
    with handle:
        members = handle.infolist()
        if len(members) > max_members:
            raise DatasetError(f"ZIP 文件数量超过上限 {max_members}")
        total = 0
        planned: list[tuple[zipfile.ZipInfo, PurePosixPath]] = []
        seen: set[str] = set()
        for info in members:
            relative = _validate_zip_member(info.filename)
            mode = info.external_attr >> 16
            if stat.S_ISLNK(mode):
                raise DatasetError(f"ZIP 不允许符号链接: {info.filename}")
            if info.file_size > max_file_bytes:
                raise DatasetError(f"ZIP 单文件大小超过上限: {info.filename}")
            total += info.file_size
            if total > max_total_bytes:
                raise DatasetError(f"ZIP 解压总大小超过上限 {max_total_bytes}")
            normalized = relative.as_posix().rstrip("/")
            if normalized in seen:
                raise DatasetError(f"ZIP 包含重复路径: {normalized}")
            seen.add(normalized)
            planned.append((info, relative))

        destination_path.mkdir(parents=True, exist_ok=True)
        destination_resolved = destination_path.resolve(strict=True)
        for info, relative in planned:
            target = destination_resolved.joinpath(*relative.parts)
            if not target.resolve(strict=False).is_relative_to(destination_resolved):
                raise DatasetError(f"ZIP 包含不安全路径: {info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
                continue
            target.parent.mkdir(parents=True, exist_ok=True)
            try:
                with handle.open(info) as source, target.open("xb") as output:
                    shutil.copyfileobj(source, output, length=1024 * 1024)
            except zipfile.BadZipFile as exc:
                raise DatasetError(f"ZIP 文件内容损坏: {info.filename}") from exc
    return destination_path.resolve(strict=True)


__all__ = [
    "DatasetAsset",
    "DatasetBundle",
    "DatasetError",
    "ImageHashes",
    "hash_image",
    "load_dataset",
    "resolve_safe_path",
    "safe_extract_zip",
]
