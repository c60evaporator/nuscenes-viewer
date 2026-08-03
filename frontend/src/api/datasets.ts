import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Dataset } from '../types/dataset'
import type { PaginatedResponse } from '../types/common'

export function useDatasets() {
  return useQuery({
    queryKey: ['datasets'],
    queryFn:  () => apiFetch<PaginatedResponse<Dataset>>('/datasets?limit=500&offset=0'),
  })
}

/** 選択中のデータセット（未選択・未ロード時は null） */
export function useCurrentDataset(): Dataset | null {
  const currentDatasetId = useViewerStore((s) => s.currentDatasetId)
  const { data } = useDatasets()
  if (!currentDatasetId) return null
  return data?.items.find((d) => d.id === currentDatasetId) ?? null
}

/**
 * 選択中データセットにマップ一式が紐付いているか。
 * 判定できない（未選択・未ロード）間は false ではなく null を返し、
 * 呼び出し側が「まだ分からない」を区別できるようにする。
 */
export function useHasMapSet(): boolean | null {
  const dataset = useCurrentDataset()
  if (!dataset) return null
  return dataset.map_set_id !== null
}
