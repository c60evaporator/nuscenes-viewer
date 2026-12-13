import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Sample } from '../types/scene'
import type { SensorDataMap, InstanceSummary } from '../types/sensor'
import type { Annotation } from '../types/annotation'

// GET /scenes/{sceneToken}/samples でシーン配下のサンプル一覧を取得
// バックエンドに GET /samples 一覧エンドポイントは存在しないため scene 経由
export function useSamples(sceneToken: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['samples', datasetId, sceneToken],
    queryFn:  () => apiFetch<Sample[]>(`/scenes/${sceneToken}/samples`),
    enabled:  !!sceneToken && !!datasetId,
  })
}

export function useSample(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['sample', datasetId, token],
    queryFn:  () => apiFetch<Sample>(`/samples/${token}`),
    enabled:  !!token && !!datasetId,
  })
}

/** サンプルのアノテーション一覧の queryOptions（useSampleAnnotations と動画生成プリフェッチでキー共有） */
export function sampleAnnotationsQueryOptions(datasetId: string, token: string) {
  return {
    queryKey: ['sample-annotations', datasetId, token] as const,
    queryFn:  () => apiFetch<Annotation[]>(`/samples/${token}/annotations`),
  }
}

export function useSampleAnnotations(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    ...sampleAnnotationsQueryOptions(datasetId ?? '', token ?? ''),
    enabled: !!token && !!datasetId,
  })
}

export function useSampleSensorData(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['sample-sensor-data', datasetId, token],
    queryFn:  () => apiFetch<SensorDataMap>(`/samples/${token}/sensor-data`),
    enabled:  !!token && !!datasetId,
  })
}

export function useSampleInstances(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['sample-instances', datasetId, token],
    queryFn:  () => apiFetch<InstanceSummary[]>(`/samples/${token}/instances`),
    enabled:  !!token && !!datasetId,
  })
}
