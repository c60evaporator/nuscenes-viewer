import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Instance, InstanceAnnotation } from '../types/annotation'
import type { PaginatedResponse } from '../types/common'

export function useInstances(params?: {
  sceneToken?:   string
  categoryName?: string
  limit?:        number
  offset?:       number
}) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  const limit  = params?.limit  ?? 50
  const offset = params?.offset ?? 0
  const qs = new URLSearchParams({ limit: String(limit), offset: String(offset) })
  if (params?.sceneToken)   qs.set('scene_token',   params.sceneToken)
  if (params?.categoryName) qs.set('category_name', params.categoryName)
  return useQuery({
    queryKey: ['instances', datasetId, params],
    queryFn:  () => apiFetch<PaginatedResponse<Instance>>(`/instances?${qs}`),
    enabled:  !!datasetId,
  })
}

export function useInstance(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['instance', datasetId, token],
    queryFn:  () => apiFetch<Instance>(`/instances/${token}`),
    enabled:  !!token && !!datasetId,
  })
}

export function useInstanceAnnotations(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['instance-annotations', datasetId, token],
    queryFn:  () => apiFetch<InstanceAnnotation[]>(`/instances/${token}/annotations`),
    enabled:  !!token && !!datasetId,
  })
}
