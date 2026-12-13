import { useQuery, useQueries, useMutation, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Scene, Sample, SceneListResponse } from '../types/scene'
import type { SceneDeleteResult } from '../types/sceneDelete'
import type { EgoPosePoint, SceneSampleSensorData } from '../types/sensor'

export function useScenes(params?: { limit?: number; offset?: number }) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  const limit  = params?.limit  ?? 50
  const offset = params?.offset ?? 0
  return useQuery({
    queryKey: ['scenes', datasetId, limit, offset],
    queryFn:  () => apiFetch<SceneListResponse>(`/scenes?limit=${limit}&offset=${offset}`),
    enabled:  !!datasetId,
  })
}

export function useScene(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['scene', datasetId, token],
    queryFn:  () => apiFetch<Scene>(`/scenes/${token}`),
    enabled:  !!token && !!datasetId,
  })
}

export function useSceneSamples(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['scene-samples', datasetId, token],
    queryFn:  () => apiFetch<Sample[]>(`/scenes/${token}/samples`),
    enabled:  !!token && !!datasetId,
  })
}

/** シーンの ego-poses の queryOptions（単発取得と並列取得でキー共有） */
export function sceneEgoPosesQueryOptions(datasetId: string, token: string) {
  return {
    queryKey: ['scene-ego-poses', datasetId, token] as const,
    queryFn:  () => apiFetch<EgoPosePoint[]>(`/scenes/${token}/ego-poses`),
  }
}

export function useSceneEgoPoses(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    ...sceneEgoPosesQueryOptions(datasetId ?? '', token ?? ''),
    enabled: !!token && !!datasetId,
  })
}

/** scene 内全 sample のセンサーデータマップを一括取得する queryOptions（動画生成用） */
export function sceneSensorDataQueryOptions(
  datasetId: string,
  token: string,
  channels: string[],
) {
  const channelsCsv = [...channels].sort().join(',')
  return {
    queryKey: ['scene-sensor-data', datasetId, token, channelsCsv] as const,
    queryFn: () =>
      apiFetch<SceneSampleSensorData[]>(
        `/scenes/${token}/sensor-data?channels=${encodeURIComponent(channelsCsv)}`,
      ),
    staleTime: Infinity,
  }
}

/** ユーザ追加 scene を関連レコードごと削除する（DELETE /scenes/{token}） */
export function useDeleteScene() {
  const queryClient = useQueryClient()
  return useMutation({
    mutationFn: (token: string) =>
      apiFetch<SceneDeleteResult>(`/scenes/${token}`, { method: 'DELETE' }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['scenes'] })
    },
  })
}

/** シーントークン付きの Ego-pose グループ */
export interface SceneEgoPoseGroup {
  token: string
  poses: EgoPosePoint[]
}

/** 複数シーンの Ego-poses を並列取得し、シーントークン付きグループ配列で返す */
export function useAllScenesEgoPoses(sceneTokens: string[]) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  const results = useQueries({
    queries: sceneTokens.map((token) => ({
      ...sceneEgoPosesQueryOptions(datasetId ?? '', token),
      staleTime: Infinity,
      enabled:   !!datasetId,
    })),
  })
  // useQueries は入力順を保証するので、filter 前に token とペア化して対応を保つ
  const groups = results
    .map((r, i) => ({ token: sceneTokens[i], poses: r.data }))
    .filter((g): g is SceneEgoPoseGroup => g.poses !== undefined)
  const isLoading = results.some((r) => r.isLoading)
  return { data: groups, isLoading }
}
