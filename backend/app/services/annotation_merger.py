"""SampleAnnotation と AnnotationEdit のマージロジック.

責務:
  - 'modify' edit を base SampleAnnotation に適用 (apply_modify)
  - 'add' edit から SampleAnnotation を合成 (synthesize_from_add)
  - 'delete' edit を考慮して結果から除外 (merge_annotations)
  - Instance + InstanceEdit のマージと nbr_annotations / first/last_annotation_token の動的計算

dataset スコープについて:
    このモジュールの関数は dataset_id を引数に取らない。すべて uuid5 で名前空間化済みの
    単一 token（instance_token / sample_token / visibility_token 等）を起点にした引き当てで、
    token はデータセットを跨いで衝突しない。かつ、呼び出し元（AnnotationRepository /
    エンドポイント）が必ず dataset スコープ済みの token だけを渡す。
    そのためここに dataset_id 条件を足しても冗長になるだけなので追加しない。
"""
from typing import Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
from sqlalchemy.orm.attributes import set_committed_value

from app.models.annotation import Attribute, Instance, SampleAnnotation, Visibility
from app.models.annotation_edit import AnnotationEdit, InstanceEdit
from app.models.scene import Sample


# ── 単体マージ ─────────────────────────────────────────────────────────────────

def apply_modify(base: SampleAnnotation, edit: AnnotationEdit) -> SampleAnnotation:
    """base SampleAnnotation に modify edit を適用したオブジェクトを返す.

    各フィールドの挙動:
    - translation/rotation/size/visibility_token: edit が None なら base を維持
    - prev/next: 3 段階
        * edit.prev_cleared=True なら base.prev を None に上書き
        * edit.prev が非 None なら base.prev を edit.prev に上書き
        * それ以外 (edit.prev=None かつ prev_cleared=False) は base.prev を維持
        * next も同様
    - set_committed_value を使うことで属性を上書きするが,SQLAlchemy セッションには dirty として記録されない (= 後の flush で DB に書き出されない).これにより transient なマージ操作と DB 永続化を分離する.
    """
    if edit.translation is not None:
        set_committed_value(base, 'translation', edit.translation)
    if edit.rotation is not None:
        set_committed_value(base, 'rotation', edit.rotation)
    if edit.size is not None:
        set_committed_value(base, 'size', edit.size)

    # prev: 3 段階処理
    if edit.prev_cleared:
        set_committed_value(base, 'prev', None)
    elif edit.prev is not None:
        set_committed_value(base, 'prev', edit.prev)
    # else: base.prev を維持

    # next: 3 段階処理
    if edit.next_cleared:
        set_committed_value(base, 'next', None)
    elif edit.next is not None:
        set_committed_value(base, 'next', edit.next)
    # else: base.next を維持

    if edit.visibility_token is not None:
        set_committed_value(base, 'visibility_token', edit.visibility_token)

    # edit_version は SQLAlchemy 属性ではない (動的属性) ので普通の代入で OK
    base.edit_version = edit.version  # type: ignore[attr-defined]
    return base


async def apply_attribute_tokens(
    db: AsyncSession,
    ann: SampleAnnotation,
    attribute_tokens: list[str] | None,
) -> None:
    """ann.attributes リレーションを attribute_tokens のリストに置き換える.

    attribute_tokens が None の場合は何もしない (= 既存の attributes を維持).
    通常の代入だと ann が dirty になり, PATCH 後の commit で元データの
    annotation_attributes まで書き換わるため set_committed_value を使う.
    """
    if attribute_tokens is None:
        return
    result = await db.execute(
        select(Attribute).where(Attribute.token.in_(attribute_tokens))
    )
    set_committed_value(ann, 'attributes', list(result.scalars().all()))


async def apply_visibility(
    db: AsyncSession,
    ann: SampleAnnotation,
    visibility_token: str | None,
) -> None:
    """ann.visibility リレーションを visibility_token に応じて置き換える.

    visibility_token が None の場合は何もしない (= 既存の visibility を維持).
    set_committed_value を使う理由は apply_attribute_tokens と同じ.
    """
    if visibility_token is None:
        return
    result = await db.execute(
        select(Visibility).where(Visibility.token == visibility_token)
    )
    set_committed_value(ann, 'visibility', result.scalar_one_or_none())


async def synthesize_from_add(
    db: AsyncSession,
    edit: AnnotationEdit,
) -> SampleAnnotation | None:
    """add edit から SampleAnnotation インスタンスを合成する.

    DB の sample_annotations には INSERT しない (transient なオブジェクト).
    関連リレーション (instance, visibility, attributes, sample) は edit のフィールドから組み立てる.
    
    リレーション属性は set_committed_value で設定することで, back-population の警告を回避する.

    Returns: None if 必須フィールドが欠けている場合 (= 不正な add edit)
    """
    if edit.edit_type != 'add':
        raise ValueError(f"Expected edit_type='add', got '{edit.edit_type}'")
    if edit.sample_token is None or edit.instance_token is None:
        return None
    if edit.translation is None or edit.rotation is None or edit.size is None:
        return None

    ann = SampleAnnotation(
        token=edit.token,
        sample_token=edit.sample_token,
        instance_token=edit.instance_token,
        translation=edit.translation,
        rotation=edit.rotation,
        size=edit.size,
        prev=edit.prev,
        next=edit.next,
        num_lidar_pts=0,
        num_radar_pts=0,
        visibility_token=edit.visibility_token,
    )

    # ── instance リレーションを設定 ──
    instance_result = await db.execute(
        select(Instance)
        .options(selectinload(Instance.category))
        .where(Instance.token == edit.instance_token)
    )
    instance = instance_result.scalar_one_or_none()
    if instance is None:
        # InstanceEdit から仮想 Instance を作る
        ie_result = await db.execute(
            select(InstanceEdit).where(InstanceEdit.token == edit.instance_token)
        )
        ie = ie_result.scalar_one_or_none()
        if ie is None:
            return None
        from app.models.annotation import Category
        cat_result = await db.execute(
            select(Category).where(Category.token == ie.category_token)
        )
        category = cat_result.scalar_one_or_none()
        if category is None:
            return None
        instance = Instance(
            token=ie.token,
            category_token=ie.category_token,
            nbr_annotations=0,
            first_annotation_token=None,
            last_annotation_token=None,
        )
        set_committed_value(instance, "category", category)
    set_committed_value(ann, "instance", instance)

    # ── visibility リレーション ──
    visibility = None
    if edit.visibility_token is not None:
        vis_result = await db.execute(
            select(Visibility).where(Visibility.token == edit.visibility_token)
        )
        visibility = vis_result.scalar_one_or_none()
    set_committed_value(ann, "visibility", visibility)

    # ── attributes リレーション ──
    attrs: list[Attribute] = []
    if edit.attribute_tokens:
        attr_result = await db.execute(
            select(Attribute).where(Attribute.token.in_(edit.attribute_tokens))
        )
        attrs = list(attr_result.scalars().all())
    set_committed_value(ann, "attributes", attrs)

    # ── sample リレーション ──
    sample_result = await db.execute(
        select(Sample).where(Sample.token == edit.sample_token)
    )
    sample = sample_result.scalar_one_or_none()
    set_committed_value(ann, "sample", sample)

    ann.edit_version = edit.version  # type: ignore[attr-defined]
    return ann


# ── リストマージ ────────────────────────────────────────────────────────────────

async def merge_annotations(
    db: AsyncSession,
    base_annotations: Sequence[SampleAnnotation],
    edits: Sequence[AnnotationEdit],
) -> list[SampleAnnotation]:
    """base_annotations と edits をマージして結果のリストを返す.

    手順:
      1. 'delete' edits の base_token を集合化 → 除外
      2. 'modify' edits を base_token でインデックス化 → 各 base に適用
      3. 'add' edits を SampleAnnotation に合成 → 結果に追加

    NOTE: 戻り値の順序は base_annotations の順 + add の順.
    """
    delete_set     = {e.base_token for e in edits if e.edit_type == 'delete' and e.base_token}
    modify_by_base = {e.base_token: e for e in edits if e.edit_type == 'modify' and e.base_token}
    adds           = [e for e in edits if e.edit_type == 'add']

    result: list[SampleAnnotation] = []
    with db.no_autoflush:
        for base in base_annotations:
            if base.token in delete_set:
                continue
            edit = modify_by_base.get(base.token)
            if edit is not None:
                apply_modify(base, edit)
                await apply_attribute_tokens(db, base, edit.attribute_tokens)
                await apply_visibility(db, base, edit.visibility_token)
            result.append(base)

        for add_edit in adds:
            synthesized = await synthesize_from_add(db, add_edit)
            if synthesized is not None:
                result.append(synthesized)

    return result


# ── Instance 関連の動的計算 ────────────────────────────────────────────────────

async def compute_instance_stats(
    db: AsyncSession,
    instance_token: str,
) -> tuple[int, str | None, str | None]:
    """instance_token に紐づく annotations (マージ済み) から
    (nbr_annotations, first_annotation_token, last_annotation_token) を計算する.
    """
    # base annotations (Sample を eager-load)
    base_result = await db.execute(
        select(SampleAnnotation)
        .options(selectinload(SampleAnnotation.sample))
        .join(Sample, Sample.token == SampleAnnotation.sample_token)
        .where(SampleAnnotation.instance_token == instance_token)
        .order_by(Sample.timestamp)
    )
    base_anns = list(base_result.scalars().all())

    # edits (この instance の全 edits)
    edits_result = await db.execute(
        select(AnnotationEdit).where(AnnotationEdit.instance_token == instance_token)
    )
    edits = list(edits_result.scalars().all())

    delete_set = {e.base_token for e in edits if e.edit_type == 'delete' and e.base_token}
    adds       = [e for e in edits if e.edit_type == 'add']

    # delete を除外した base_anns
    visible_base = [a for a in base_anns if a.token not in delete_set]

    # add edits の sample をバッチで取得 (1クエリ)
    add_sample_tokens = [a.sample_token for a in adds if a.sample_token is not None]
    sample_ts_map: dict[str, int] = {}
    if add_sample_tokens:
        sample_result = await db.execute(
            select(Sample).where(Sample.token.in_(add_sample_tokens))
        )
        sample_ts_map = {s.token: s.timestamp for s in sample_result.scalars().all()}

    add_anns_with_ts: list[tuple[int, str]] = []
    for add in adds:
        if add.sample_token is None:
            continue
        ts = sample_ts_map.get(add.sample_token)
        if ts is None:
            continue
        add_anns_with_ts.append((ts, add.token))

    # マージして時系列に並べる
    all_with_ts: list[tuple[int, str]] = [
        (a.sample.timestamp if a.sample else 0, a.token) for a in visible_base
    ]
    all_with_ts.extend(add_anns_with_ts)
    all_with_ts.sort(key=lambda x: x[0])

    nbr = len(all_with_ts)
    first_token = all_with_ts[0][1] if nbr > 0 else None
    last_token  = all_with_ts[-1][1] if nbr > 0 else None
    return nbr, first_token, last_token
