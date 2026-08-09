from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.converters.annotation import AnnotationConverter
from app.dependencies import CurrentDataset, get_db
from app.models.dataset import Dataset
from app.repositories.annotation import AnnotationRepository
from app.repositories.annotation_edit import AnnotationEditRepository, InstanceEditRepository
from app.repositories.exceptions import OptimisticLockError
from app.repositories.scene import SceneRepository
from app.schemas.annotation import AnnotationResponse, AnnotationUpdate, AnnotationCreate
from app.schemas.common import PaginatedResponse
from app.services.annotation_edit_service import create_chain_modify

router = APIRouter(prefix="/annotations", tags=["annotations"])

# 「存在しない」と「他データセットに存在する」は区別せず同一の 404 を返す
# （区別すると他データセットのレコードの存在有無が漏れるため）
_NOT_FOUND = "Annotation not found"


async def _require_sample_in_dataset(
    db: AsyncSession, sample_token: str, dataset: Dataset
) -> str:
    """sample が選択中データセットに属することを確認し dataset_id を返す（新規 BBox 追加時）."""
    sample = await SceneRepository(db).get_sample_by_token(sample_token, dataset.id)
    if sample is None:
        raise HTTPException(status_code=404, detail=f"Sample not found: {sample_token}")
    return sample.dataset_id


async def _require_annotation_in_dataset(
    db: AsyncSession, token: str, dataset: Dataset
) -> str:
    """アノテーション token が選択中データセットに属することを確認し dataset_id を返す.

    既存 SampleAnnotation でも AnnotationEdit('add') でもよい。どちらでもない場合と
    他データセットの token だった場合は、区別せず同じ 404 を返す。
    """
    base = await AnnotationRepository(db).get_raw_by_token(token, dataset.id)
    if base is not None:
        return base.dataset_id
    add_edit = await AnnotationEditRepository(db).get_add_by_token(token, dataset.id)
    if add_edit is not None:
        return add_edit.dataset_id
    raise HTTPException(status_code=404, detail=_NOT_FOUND)


@router.get("", response_model=PaginatedResponse[AnnotationResponse])
async def list_annotations(
    dataset: CurrentDataset,
    limit: int = Query(50, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db),
):
    repo = AnnotationRepository(db)
    total, annotations = await repo.get_all(dataset.id, limit, offset)
    return PaginatedResponse(
        total=total,
        limit=limit,
        offset=offset,
        items=[AnnotationConverter.to_response(a) for a in annotations],
    )


@router.get("/{token}", response_model=AnnotationResponse)
async def get_annotation(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    ann = await AnnotationRepository(db).get_by_token(token, dataset.id)
    if not ann:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    return AnnotationConverter.to_response(ann)


@router.patch("/{token}", response_model=AnnotationResponse)
async def update_annotation(
    token: str,
    data: AnnotationUpdate,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    # 編集差分（annotation_edits）に入れる dataset_id をハンドラで解決して渡す。
    # ここで選択中データセットに属さない token は 404 で弾く。
    dataset_id = await _require_annotation_in_dataset(db, token, dataset)
    try:
        ann = await AnnotationRepository(db).update(token, data, dataset_id)
    except OptimisticLockError as e:
        raise HTTPException(
            status_code=409,
            detail={
                "message":          "Optimistic lock conflict",
                "current_version":  e.current_version,
                "expected_version": e.expected_version,
            },
        )
    if not ann:
        raise HTTPException(status_code=404, detail=_NOT_FOUND)
    await db.commit()
    return AnnotationConverter.to_response(ann)

@router.post("", response_model=AnnotationResponse, status_code=status.HTTP_201_CREATED)
async def create_annotation(
    data: AnnotationCreate,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    """新規 BBox を追加. (...省略...)"""
    if (data.instance_token is None) == (data.new_instance is None):
        raise HTTPException(
            status_code=400,
            detail="Exactly one of 'instance_token' or 'new_instance' must be provided",
        )

    edit_repo          = AnnotationEditRepository(db)
    instance_edit_repo = InstanceEditRepository(db)

    # 0. 追加先 sample から dataset_id を解決（instance_edit / add edit の両方で使う）
    #    選択中データセットに属さない sample_token はここで 404
    dataset_id = await _require_sample_in_dataset(db, data.sample_token, dataset)

    # 1. instance を準備
    if data.new_instance is not None:
        # new instanceかつcategory_token未指定はエラー
        if not data.new_instance.category_token:
            raise HTTPException(
                status_code=400,
                detail="category_token is required when creating a new instance",
            )
        # new instance の場合: instance_edit を作成して instance_token を取得
        new_instance_edit = await instance_edit_repo.create(
            category_token=data.new_instance.category_token,
            dataset_id=dataset_id,
        )
        instance_token = new_instance_edit.token
    else:
        instance_token = data.instance_token

    # 2. add edit を作成
    add_edit = await edit_repo.create_add(
        sample_token=data.sample_token,
        instance_token=instance_token,
        dataset_id=dataset_id,
        translation=data.translation,
        rotation=data.rotation,
        size=data.size,
        prev=data.prev,
        next_=data.next,
        visibility_token=data.visibility_token,
        attribute_tokens=data.attribute_tokens,
    )

    # 3. 隣接 chain の書き換え
    if data.prev is not None:
        await create_chain_modify(
            db, target_token=data.prev, field='next',
            new_value=add_edit.token, dataset_id=dataset_id,
        )
    if data.next is not None:
        await create_chain_modify(
            db, target_token=data.next, field='prev',
            new_value=add_edit.token, dataset_id=dataset_id,
        )

    await db.commit()

    # マージ済み結果を返す
    repo = AnnotationRepository(db)
    merged = await repo.get_by_token(add_edit.token, dataset_id)
    if merged is None:
        raise HTTPException(status_code=500, detail="Failed to synthesize new annotation")
    return AnnotationConverter.to_response(merged)


@router.delete("/{token}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_annotation(
    token: str,
    dataset: CurrentDataset,
    db: AsyncSession = Depends(get_db),
):
    """BBox を論理削除 (or add edit の物理削除).

    削除対象の prev/next を読み取り, それぞれの隣接 annotation の
    next/prev も更新して chain の整合性を保つ.

    > annotationが0になった孤立instanceは削除しない（Undoしたくなったときのため残す）
    > 孤立instanceはDB上に残り続けることに注意が必要だが、GETエンドポイントのレスポンスやJSON出力から除外する等で対応済
    """
    ann_repo  = AnnotationRepository(db)
    edit_repo = AnnotationEditRepository(db)

    # 既存 SampleAnnotation の場合: delete edit を作成 + 隣接 chain 書き換え
    # （選択中データセットに属さない token は base / add edit のどちらにも当たらず末尾で 404）
    base = await ann_repo.get_raw_by_token(token, dataset.id)
    if base is not None:
        existing_delete = await edit_repo.get_delete_by_base(token, dataset.id)
        if existing_delete is not None:
            # 既に delete edit がある: 冪等で何もしない
            await db.commit()
            return

        # マージ済みデータから最新の prev/next を取得
        merged = await ann_repo.get_by_token(token, dataset.id)
        if merged is None:
            # 通常あり得ない (base が存在するのに merged が None)
            await db.commit()
            return
        prev_token = merged.prev
        next_token = merged.next

        # delete edit を作成（dataset_id は削除対象 SampleAnnotation から引き継ぐ）
        await edit_repo.create_delete(
            base_token=token,
            sample_token=base.sample_token,
            instance_token=base.instance_token,
            dataset_id=base.dataset_id,
        )

        # 隣接 chain の書き換え
        if prev_token is not None:
            # prev 側の next を, 削除対象の next (削除後の連結先) に書き換え
            await create_chain_modify(
                db, target_token=prev_token, field='next',
                new_value=next_token, dataset_id=dataset.id,
            )
        if next_token is not None:
            # next 側の prev を, 削除対象の prev (削除後の連結先) に書き換え
            await create_chain_modify(
                db, target_token=next_token, field='prev',
                new_value=prev_token, dataset_id=dataset.id,
            )

        await db.commit()
        return

    # AnnotationEdit (add) の場合: そのレコード自体を物理削除
    add_edit = await edit_repo.get_add_by_token(token, dataset.id)
    if add_edit is not None:
        prev_token = add_edit.prev
        next_token = add_edit.next

        await edit_repo.delete_edit(add_edit)

        # 隣接 chain の書き換え
        if prev_token is not None:
            await create_chain_modify(
                db, target_token=prev_token, field='next',
                new_value=next_token, dataset_id=dataset.id,
            )
        if next_token is not None:
            await create_chain_modify(
                db, target_token=next_token, field='prev',
                new_value=prev_token, dataset_id=dataset.id,
            )

        await db.commit()
        return

    raise HTTPException(status_code=404, detail=_NOT_FOUND)
