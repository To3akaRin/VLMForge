from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import uuid4

from fastapi import UploadFile
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from vlmforge.dataset import DatasetBundle, DatasetError, load_dataset, safe_extract_zip
from vlmforge.domain.models import DatasetCase, DatasetManifest

from app.config.settings import Settings
from app.core.exceptions import BusinessException
from app.core.logging import logger
from app.core.object_store import ObjectStore
from app.db.models import ArtifactModel, DatasetCaseModel, DatasetModel
from app.repositories.datasets import DatasetRepository
from app.schemas.datasets import DatasetDetail, DatasetSummary, DatasetValidationResult


class DatasetService:
    def __init__(self, settings: Settings, object_store: ObjectStore) -> None:
        self.settings = settings
        self.object_store = object_store

    async def _save_upload(self, upload: UploadFile, path: Path) -> None:
        total = 0
        with path.open("xb") as target:
            while chunk := await upload.read(1024 * 1024):
                total += len(chunk)
                if total > self.settings.max_upload_bytes:
                    raise BusinessException(41301, "上传文件超过大小上限", http_status=413)
                target.write(chunk)

    async def _load_upload(self, upload: UploadFile, temporary: Path) -> DatasetBundle:
        if upload.content_type not in {
            "application/zip",
            "application/x-zip-compressed",
            "application/octet-stream",
        }:
            raise BusinessException(41501, "数据集必须是 ZIP 文件", http_status=415)
        archive = temporary / "dataset.zip"
        await self._save_upload(upload, archive)
        extracted = temporary / "dataset"
        try:
            safe_extract_zip(
                archive,
                extracted,
                max_total_bytes=self.settings.max_dataset_uncompressed_bytes,
            )
            roots = [extracted] + [path for path in extracted.iterdir() if path.is_dir()]
            dataset_root = next((path for path in roots if (path / "dataset.yaml").is_file()), None)
            if dataset_root is None:
                raise DatasetError("ZIP 根目录或唯一一级目录中缺少 dataset.yaml")
            return load_dataset(dataset_root)
        except DatasetError as exc:
            raise BusinessException(42210, str(exc), http_status=422) from exc

    async def validate(self, upload: UploadFile) -> DatasetValidationResult:
        with tempfile.TemporaryDirectory(prefix="vlmforge-validate-") as directory:
            bundle = await self._load_upload(upload, Path(directory))
            return DatasetValidationResult(
                valid=True,
                manifest=bundle.manifest,
                digest=bundle.digest,
                case_count=len(bundle.cases),
                image_count=len(bundle.assets),
            )

    async def import_dataset(
        self,
        session: AsyncSession,
        upload: UploadFile,
    ) -> DatasetSummary:
        uploaded_keys: list[str] = []
        with tempfile.TemporaryDirectory(prefix="vlmforge-import-") as directory:
            bundle = await self._load_upload(upload, Path(directory))
            repository = DatasetRepository(session)
            duplicate = await repository.find_duplicate(
                bundle.manifest.name, bundle.manifest.version, bundle.digest
            )
            if duplicate is not None:
                return self._summary(duplicate)

            dataset_id = str(uuid4())
            prefix = f"datasets/{dataset_id}"
            asset_by_path = {asset.relative_path: asset for asset in bundle.assets}
            object_by_path: dict[str, dict[str, str]] = {}
            object_by_hash: dict[str, dict[str, str]] = {}
            artifact_rows: list[ArtifactModel] = []
            try:
                for relative_path, asset in sorted(asset_by_path.items()):
                    existing_object = object_by_hash.get(asset.raw_sha256)
                    if existing_object is not None:
                        object_by_path[relative_path] = existing_object
                        continue
                    suffix = Path(relative_path).suffix.lower()
                    object_key = f"{prefix}/images/{asset.raw_sha256}{suffix}"
                    stored = await self.object_store.put_bytes(
                        object_key,
                        (bundle.root / relative_path).read_bytes(),
                        asset.media_type,
                    )
                    uploaded_keys.append(object_key)
                    metadata = {
                        "object_key": object_key,
                        "media_type": asset.media_type,
                        "raw_sha256": asset.raw_sha256,
                        "normalized_sha256": asset.normalized_sha256,
                    }
                    object_by_path[relative_path] = metadata
                    object_by_hash[asset.raw_sha256] = metadata
                    artifact_rows.append(
                        ArtifactModel(
                            dataset_id=dataset_id,
                            kind="dataset_image",
                            object_key=stored.object_key,
                            content_type=stored.content_type,
                            sha256=stored.sha256,
                            size_bytes=stored.size_bytes,
                            metadata_json={"relative_path": relative_path},
                        )
                    )

                dataset = DatasetModel(
                    id=dataset_id,
                    name=bundle.manifest.name,
                    version=bundle.manifest.version,
                    description=bundle.manifest.description,
                    digest=bundle.digest,
                    manifest_json=bundle.manifest.model_dump(mode="json"),
                    prompt_text=bundle.prompt,
                    schema_json=bundle.schema,
                    rules_json=[item.model_dump(mode="json") for item in bundle.rules],
                    object_prefix=prefix,
                    case_count=len(bundle.cases),
                )
                cases = [
                    DatasetCaseModel(
                        dataset_id=dataset_id,
                        case_id=case.case_id,
                        images_json=[object_by_path[path] for path in case.images],
                        variables_json=case.variables,
                        expected_json=case.expected,
                        tags_json=case.tags,
                    )
                    for case in bundle.cases
                ]
                await repository.add(dataset, cases)
                session.add_all(artifact_rows)
                await session.commit()
                logger.info(
                    "数据集导入完成 dataset_id={} cases={} images={}",
                    dataset_id,
                    len(cases),
                    len(object_by_path),
                )
                return self._summary(dataset)
            except IntegrityError as exc:
                await session.rollback()
                for key in uploaded_keys:
                    await self.object_store.remove(key)
                raise BusinessException(40910, "数据集版本已存在", http_status=409) from exc
            except Exception:
                await session.rollback()
                for key in uploaded_keys:
                    await self.object_store.remove(key)
                raise

    async def list(
        self, session: AsyncSession, page_no: int, page_size: int
    ) -> tuple[list[DatasetSummary], int]:
        rows, total = await DatasetRepository(session).list_page(page_no, page_size)
        return [self._summary(row) for row in rows], total

    async def get(self, session: AsyncSession, dataset_id: str) -> DatasetDetail:
        repository = DatasetRepository(session)
        row = await repository.get(dataset_id)
        if row is None:
            raise BusinessException(40410, "数据集不存在", http_status=404)
        cases = await repository.cases(dataset_id)
        summary = self._summary(row)
        return DatasetDetail(
            **summary.model_dump(),
            manifest=DatasetManifest.model_validate(row.manifest_json),
            cases=[
                DatasetCase(
                    case_id=case.case_id,
                    images=[str(image["object_key"]) for image in case.images_json],
                    variables=case.variables_json,
                    expected=case.expected_json,
                    tags=[str(tag) for tag in case.tags_json],
                )
                for case in cases
            ],
        )

    async def delete(self, session: AsyncSession, dataset_id: str) -> None:
        repository = DatasetRepository(session)
        row = await repository.get(dataset_id)
        if row is None:
            raise BusinessException(40410, "数据集不存在", http_status=404)
        prefix = row.object_prefix
        try:
            deleted = await repository.delete(dataset_id)
            if not deleted:
                raise BusinessException(40410, "数据集不存在", http_status=404)
            await session.commit()
        except IntegrityError as exc:
            await session.rollback()
            raise BusinessException(40911, "数据集已被实验引用，不能删除", http_status=409) from exc
        try:
            await self.object_store.delete_prefix(prefix)
        except Exception as exc:
            logger.warning(
                "数据集数据库记录已删除但对象清理失败 dataset_id={} error_type={}",
                dataset_id,
                type(exc).__name__,
            )

    @staticmethod
    def _summary(row: DatasetModel) -> DatasetSummary:
        return DatasetSummary(
            id=row.id,
            name=row.name,
            version=row.version,
            description=row.description,
            digest=row.digest,
            case_count=row.case_count,
            created_at=row.created_at,
        )
