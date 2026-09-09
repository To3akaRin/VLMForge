from __future__ import annotations

import io
import json
import zipfile
from pathlib import Path

import pytest
from PIL import Image

from vlmforge.dataset import DatasetError, hash_image, load_dataset, safe_extract_zip


def _write_png(path: Path, color: tuple[int, int, int] = (20, 80, 140)) -> None:
    image = Image.new("RGB", (2, 2), color)
    image.save(path, format="PNG")


def _write_dataset(root: Path) -> None:
    (root / "images").mkdir(parents=True, exist_ok=True)
    _write_png(root / "images" / "shirt.png")
    (root / "prompt.txt").write_text("提取商品属性", encoding="utf-8")
    (root / "schema.json").write_text(
        json.dumps(
            {
                "$schema": "https://json-schema.org/draft/2020-12/schema",
                "type": "object",
                "properties": {"category": {"type": "string"}},
                "required": ["category"],
                "additionalProperties": False,
            }
        ),
        encoding="utf-8",
    )
    (root / "rules.json").write_text(
        json.dumps(
            [
                {
                    "id": "category_required",
                    "severity": "critical",
                    "description": "品类不能为空",
                    "logic": {"!=": [{"var": "category"}, ""]},
                }
            ]
        ),
        encoding="utf-8",
    )
    (root / "cases.jsonl").write_text(
        json.dumps(
            {
                "case_id": "case-1",
                "images": ["images/shirt.png"],
                "expected": {"category": "shirt"},
            }
        )
        + "\n",
        encoding="utf-8",
    )
    (root / "dataset.yaml").write_text(
        """schema_version: 1
name: retail
version: '1.0'
prompt_path: prompt.txt
schema_path: schema.json
rules_path: rules.json
cases_path: cases.jsonl
""",
        encoding="utf-8",
    )


def test_load_dataset_validates_and_hashes_images(tmp_path: Path) -> None:
    _write_dataset(tmp_path)

    bundle = load_dataset(tmp_path)

    assert bundle.manifest.name == "retail"
    assert bundle.cases[0].case_id == "case-1"
    assert bundle.assets[0].raw_sha256 == hash_image(tmp_path / "images/shirt.png").raw_sha256
    assert len(bundle.assets[0].normalized_sha256) == 64
    assert bundle.digest == load_dataset(tmp_path).digest


def test_load_dataset_rejects_duplicate_case_id(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    case = (tmp_path / "cases.jsonl").read_text(encoding="utf-8")
    (tmp_path / "cases.jsonl").write_text(case + case, encoding="utf-8")

    with pytest.raises(DatasetError, match="重复的 case_id"):
        load_dataset(tmp_path)


def test_dataset_paths_cannot_escape_root(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    outside = tmp_path.parent / "secret.txt"
    outside.write_text("secret", encoding="utf-8")
    manifest = (tmp_path / "dataset.yaml").read_text(encoding="utf-8")
    (tmp_path / "dataset.yaml").write_text(
        manifest.replace("prompt.txt", "../secret.txt"), encoding="utf-8"
    )

    with pytest.raises(DatasetError, match="不安全路径"):
        load_dataset(tmp_path)


def test_safe_extract_zip_rejects_zip_slip(tmp_path: Path) -> None:
    archive = tmp_path / "bad.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("../escape.txt", "bad")

    with pytest.raises(DatasetError, match="不安全路径"):
        safe_extract_zip(archive, tmp_path / "output")


def test_safe_extract_zip_rejects_oversized_archive(tmp_path: Path) -> None:
    archive = tmp_path / "large.zip"
    buffer = io.BytesIO(b"x" * 20)
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("file.bin", buffer.getvalue())

    with pytest.raises(DatasetError, match="总大小"):
        safe_extract_zip(archive, tmp_path / "output", max_total_bytes=10)


def test_safe_extract_zip_extracts_valid_archive(tmp_path: Path) -> None:
    archive = tmp_path / "valid.zip"
    with zipfile.ZipFile(archive, "w") as handle:
        handle.writestr("dataset/prompt.txt", "提取属性")
        handle.writestr("dataset/nested/", "")

    output = safe_extract_zip(archive, tmp_path / "output")

    assert (output / "dataset/prompt.txt").read_text(encoding="utf-8") == "提取属性"
    assert (output / "dataset/nested").is_dir()


def test_safe_extract_zip_rejects_corrupt_crc(tmp_path: Path) -> None:
    archive = tmp_path / "corrupt.zip"
    with zipfile.ZipFile(archive, "w", compression=zipfile.ZIP_STORED) as handle:
        handle.writestr("dataset.yaml", b"original-content")
    archive.write_bytes(archive.read_bytes().replace(b"original-content", b"modified-content"))

    with pytest.raises(DatasetError, match="ZIP 文件内容损坏"):
        safe_extract_zip(archive, tmp_path / "output")


def test_dataset_rejects_symlink_escape_and_corrupt_image(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    outside = tmp_path.parent / "outside.png"
    _write_png(outside)
    image = tmp_path / "images/shirt.png"
    image.unlink()
    image.symlink_to(outside)

    with pytest.raises(DatasetError, match="不安全路径"):
        load_dataset(tmp_path)

    image.unlink()
    image.write_bytes(b"not-an-image")
    with pytest.raises(DatasetError, match="无法解码"):
        load_dataset(tmp_path)


def test_dataset_rejects_invalid_schema_rules_and_empty_prompt(tmp_path: Path) -> None:
    _write_dataset(tmp_path)
    (tmp_path / "schema.json").write_text('{"type":"unknown"}', encoding="utf-8")
    with pytest.raises(DatasetError, match="JSON Schema Draft"):
        load_dataset(tmp_path)

    _write_dataset(tmp_path)
    (tmp_path / "rules.json").write_text("{}", encoding="utf-8")
    with pytest.raises(DatasetError, match="顶层必须是数组"):
        load_dataset(tmp_path)

    _write_dataset(tmp_path)
    (tmp_path / "prompt.txt").write_text("   ", encoding="utf-8")
    with pytest.raises(DatasetError, match="不允许为空"):
        load_dataset(tmp_path)


def test_hash_image_enforces_pixel_limit(tmp_path: Path) -> None:
    image = tmp_path / "image.png"
    _write_png(image)

    with pytest.raises(DatasetError, match="像素数量"):
        hash_image(image, max_pixels=3)
