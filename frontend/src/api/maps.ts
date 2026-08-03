import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { MapMeta, MapLayer, GeoJSONFeatureCollection } from '../types/map'
import type { PaginatedResponse } from '../types/common'

// マップは dataset が参照する map_set に属するため、maps 系 API は dataset_id 必須。
// キャッシュがデータセットをまたいで再利用されないよう queryKey にも必ず含める。

/** ベースマップ画像の queryOptions（useBasemap と動画生成プリフェッチでキー共有） */
export function basemapQueryOptions(datasetId: string, location: string) {
  return {
    queryKey: ['basemap', datasetId, location] as const,
    queryFn: async () => {
      const res = await fetch(
        `/api/v1/maps/${location}/basemap?dataset_id=${encodeURIComponent(datasetId)}`,
      )
      if (!res.ok) throw new Error('basemap fetch failed')
      const blob = await res.blob()
      return createImageBitmap(blob)
    },
    staleTime: Infinity,
    gcTime:    Infinity,
    // マップ未紐付け / 未登録 location では 404 が正常系なのでリトライしない
    retry:     false,
  }
}

export function useBasemap(location: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    ...basemapQueryOptions(datasetId ?? '', location ?? ''),
    enabled: !!location && !!datasetId,
  })
}

export function useMaps(params?: { limit?: number; offset?: number }) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  const limit  = params?.limit  ?? 100
  const offset = params?.offset ?? 0
  return useQuery({
    queryKey: ['maps', datasetId, limit, offset],
    queryFn:  () =>
      apiFetch<PaginatedResponse<MapMeta>>(
        `/maps?dataset_id=${encodeURIComponent(datasetId ?? '')}&limit=${limit}&offset=${offset}`,
      ),
    enabled: !!datasetId,
  })
}

// location 文字列でマップメタを取得（全件取得してフロントでフィルタ）
export function useMapByLocation(location: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['map-by-location', datasetId, location],
    queryFn:  async () => {
      const res = await apiFetch<PaginatedResponse<MapMeta>>(
        `/maps?dataset_id=${encodeURIComponent(datasetId ?? '')}&limit=100&offset=0`,
      )
      return res.items.find((m) => m.location === location) ?? null
    },
    enabled: !!location && !!datasetId,
  })
}

/** レイヤー GeoJSON の queryOptions（Map / Sample&Map の並列フェッチとキー共有） */
export function mapGeoJSONQueryOptions(
  datasetId: string,
  mapToken: string,
  layer: MapLayer,
) {
  return {
    queryKey: ['map-geojson', datasetId, mapToken, layer] as const,
    queryFn:  () =>
      apiFetch<GeoJSONFeatureCollection>(
        `/maps/${mapToken}/geojson?layer=${layer}&dataset_id=${encodeURIComponent(datasetId)}`,
      ),
    staleTime: 5 * 60 * 1000,
  }
}

export function useMapGeoJSON(token: string | null, layer: MapLayer | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    ...mapGeoJSONQueryOptions(datasetId ?? '', token ?? '', layer as MapLayer),
    enabled: !!token && !!layer && !!datasetId,
  })
}
