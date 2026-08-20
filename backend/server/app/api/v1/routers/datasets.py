from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, File, Query, UploadFile

from app.core.dependencies import ContainerDep, SessionDep
from app.core.responses import ApiResponse, PageData, ok
from app.schemas.datasets import DatasetDetail, DatasetSummary, DatasetValidationResult
from app.services.datasets import DatasetService

router = APIRouter(prefix="/datasets", tags=["Datasets"])


@router.post(
    "/validate",
    response_model=ApiResponse[DatasetValidationResult],
    summary="校验数据集 ZIP，不持久化",
)
async def validate_dataset(
    container: ContainerDep,
    file: Annotated[UploadFile, File(description="VLMForge 数据集 ZIP")],
) -> ApiResponse[DatasetValidationResult]:
    result = await DatasetService(container.settings, container.object_store).validate(file)
    return ok(result, "数据集校验通过")


@router.post("", response_model=ApiResponse[DatasetSummary], summary="导入数据集 ZIP")
async def import_dataset(
    session: SessionDep,
    container: ContainerDep,
    file: Annotated[UploadFile, File(description="VLMForge 数据集 ZIP")],
) -> ApiResponse[DatasetSummary]:
    result = await DatasetService(container.settings, container.object_store).import_dataset(
        session, file
    )
    return ok(result, "数据集导入完成")


@router.get("", response_model=ApiResponse[PageData[DatasetSummary]], summary="分页查询数据集")
async def list_datasets(
    session: SessionDep,
    container: ContainerDep,
    page_no: Annotated[int, Query(alias="pageNo", ge=1)] = 1,
    page_size: Annotated[int, Query(alias="pageSize", ge=1, le=100)] = 20,
) -> ApiResponse[PageData[DatasetSummary]]:
    rows, total = await DatasetService(container.settings, container.object_store).list(
        session, page_no, page_size
    )
    return ok(PageData(pageNo=page_no, pageSize=page_size, total=total, list=rows))


@router.get("/{dataset_id}", response_model=ApiResponse[DatasetDetail], summary="查询数据集详情")
async def get_dataset(
    dataset_id: str, session: SessionDep, container: ContainerDep
) -> ApiResponse[DatasetDetail]:
    result = await DatasetService(container.settings, container.object_store).get(
        session, dataset_id
    )
    return ok(result)


@router.delete(
    "/{dataset_id}",
    response_model=ApiResponse[dict[str, bool]],
    summary="删除未被引用的数据集",
)
async def delete_dataset(
    dataset_id: str, session: SessionDep, container: ContainerDep
) -> ApiResponse[dict[str, bool]]:
    await DatasetService(container.settings, container.object_store).delete(session, dataset_id)
    return ok({"deleted": True}, "数据集已删除")
