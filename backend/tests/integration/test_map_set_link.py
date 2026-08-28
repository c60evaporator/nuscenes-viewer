"""app/services/map_set_link_service.py の統合テスト.

CLI（link_map_set.py / import_nuscenes.py / import_nuscenes_map.py）が共有する
紐付けロジックを、DB を使って直接検証する。
"""
import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.map import MapMeta
from app.models.map_set import MapSet
from app.models.scene import Log
from app.repositories.dataset import DatasetRepository
from app.services.map_set_link_service import (
    MapSetLinkError,
    check_coverage,
    detach_map_set,
    link_map_set,
)

_OTHER_MAP_SET_ID = "00000000-0000-4000-8000-00000000ae01"


async def _make_log(db: AsyncSession, dataset_id: str, token: str, location: str) -> None:
    db.add(Log(
        token=token,
        dataset_id=dataset_id,
        source_token=token,
        logfile=f"{token}.log",
        vehicle="v1",
        date_captured="2026-01-01",
        location=location,
    ))
    await db.flush()


async def _get_dataset(db: AsyncSession, dataset_id: str) -> Dataset:
    ds = await DatasetRepository(db).get_by_id(dataset_id)
    assert ds is not None
    return ds


async def test_link_sets_map_set_id(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """logs の location が map_set にすべてあるとき紐付けられる。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    await detach_map_set(db_session, ds)
    await _make_log(db_session, ds.id, "log-link-001", map_meta.location)

    map_set = await db_session.get(MapSet, dataset["map_set_id"])
    coverage = await link_map_set(db_session, dataset=ds, map_set=map_set)

    assert ds.map_set_id == map_set.id
    assert coverage.missing == []
    assert coverage.covered == 1
    assert coverage.total == 1


async def test_link_lists_missing_locations(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """map_set に無い location は全件列挙してエラーになる。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    await detach_map_set(db_session, ds)
    await _make_log(db_session, ds.id, "log-link-002", "town01")
    await _make_log(db_session, ds.id, "log-link-003", "town02")

    map_set = await db_session.get(MapSet, dataset["map_set_id"])
    with pytest.raises(MapSetLinkError) as e:
        await link_map_set(db_session, dataset=ds, map_set=map_set)

    assert "town01" in str(e.value)
    assert "town02" in str(e.value)
    assert ds.map_set_id is None


async def test_link_allow_missing_locations(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """--allow-missing-locations 相当なら不足があっても紐付ける。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    await detach_map_set(db_session, ds)
    await _make_log(db_session, ds.id, "log-link-004", "town01")
    await _make_log(db_session, ds.id, "log-link-005", map_meta.location)

    map_set = await db_session.get(MapSet, dataset["map_set_id"])
    coverage = await link_map_set(
        db_session, dataset=ds, map_set=map_set, allow_missing_locations=True,
    )

    assert ds.map_set_id == map_set.id
    assert coverage.missing == ["town01"]
    assert (coverage.covered, coverage.total) == (1, 2)


async def test_link_requires_force_when_already_linked(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """別の map_set が既に紐付いている場合は force なしで失敗する。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])  # 既に test-map-set 紐付け済み
    other = MapSet(
        id=_OTHER_MAP_SET_ID, name="other-map-set", source="nuscenes",
        dataroot="other-map-root",
    )
    db_session.add(other)
    await db_session.flush()

    with pytest.raises(MapSetLinkError) as e:
        await link_map_set(db_session, dataset=ds, map_set=other)
    assert "--force" in str(e.value)
    assert ds.map_set_id == dataset["map_set_id"]

    # force を付ければ上書きされる（location 不足は別途許可）
    await link_map_set(
        db_session, dataset=ds, map_set=other, force=True, allow_missing_locations=True,
    )
    assert ds.map_set_id == other.id


async def test_link_same_map_set_is_noop(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """同じ map_set の再紐付けは force なしでも成功する。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    map_set = await db_session.get(MapSet, dataset["map_set_id"])
    await link_map_set(db_session, dataset=ds, map_set=map_set)
    assert ds.map_set_id == map_set.id


async def test_detach_clears_map_set(db_session: AsyncSession, dataset: dict[str, str]):
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    await detach_map_set(db_session, ds)
    await db_session.flush()
    assert ds.map_set_id is None


async def test_check_coverage_with_explicit_locations(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """インポート前検証用に、logs ではなく明示的な location 集合を渡せる。"""
    coverage = await check_coverage(
        db_session,
        map_set_id=dataset["map_set_id"],
        required_locations={map_meta.location, "town01"},
    )
    assert coverage.missing == ["town01"]
    assert map_meta.location in coverage.available


async def test_link_with_required_locations_argument(
    db_session: AsyncSession, dataset: dict[str, str], map_meta: MapMeta,
):
    """logs が空でも required_locations を渡せば検証できる（import 前の経路）。"""
    ds = await _get_dataset(db_session, dataset["dataset_id"])
    await detach_map_set(db_session, ds)
    map_set = await db_session.get(MapSet, dataset["map_set_id"])

    with pytest.raises(MapSetLinkError):
        await link_map_set(
            db_session, dataset=ds, map_set=map_set, required_locations={"town01"},
        )

    coverage = await link_map_set(
        db_session, dataset=ds, map_set=map_set, required_locations={map_meta.location},
    )
    assert coverage.missing == []
    assert ds.map_set_id == map_set.id
