import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Dataset, DatasetStats } from '../types/dataset'
import type { PaginatedResponse } from '../types/common'

export function useDatasets() {
  return useQuery({
    queryKey: ['datasets'],
    queryFn:  () => apiFetch<PaginatedResponse<Dataset>>('/datasets?limit=500&offset=0'),
  })
}

/**
 * 指定データセットの統計情報。Change Dataset モーダルの詳細ペインで使う。
 *
 * `/datasets/...` は dataset スコープ外なので、apiUrl は URL を書き換えず
 * ここで渡した ID がそのまま使われる（＝選択中でないデータセットも参照できる）。
 * 件数はサーバ側で COUNT するため、一覧をクリックして回るたびに数え直さないよう
 * staleTime を長めに取る。
 */
export function useDatasetStats(datasetId: string | null) {
  return useQuery({
    queryKey: ['dataset-stats', datasetId],
    queryFn:  () => apiFetch<DatasetStats>(`/datasets/${datasetId}/stats`),
    enabled:  !!datasetId,
    staleTime: 5 * 60 * 1000,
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
