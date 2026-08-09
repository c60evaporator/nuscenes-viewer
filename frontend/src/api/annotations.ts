import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Annotation, Attribute, Visibility } from '../types/annotation'
import type { PaginatedResponse } from '../types/common'

export function useAnnotations(params?: { limit?: number; offset?: number }) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  const limit  = params?.limit  ?? 50
  const offset = params?.offset ?? 0
  return useQuery({
    queryKey: ['annotations', datasetId, limit, offset],
    queryFn:  () =>
      apiFetch<PaginatedResponse<Annotation>>(`/annotations?limit=${limit}&offset=${offset}`),
    enabled:  !!datasetId,
  })
}

export function useAnnotation(token: string | null) {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['annotation', datasetId, token],
    queryFn:  () => apiFetch<Annotation>(`/annotations/${token}`),
    enabled:  !!token && !!datasetId,
  })
}

export function useVisibilities() {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['visibilities', datasetId],
    queryFn:  () => apiFetch<Visibility[]>('/visibilities'),
    enabled:  !!datasetId,
    staleTime: Infinity,
  })
}

export function useAttributes() {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['attributes', datasetId],
    queryFn:  () => apiFetch<Attribute[]>('/attributes'),
    enabled:  !!datasetId,
    staleTime: Infinity,
  })
}

// PATCH /annotations/{token} — アノテーション部分更新
export interface UpdateAnnotationBody {
  translation?:      number[]
  rotation?:         number[]
  size?:             number[]
  visibility_token?: string | null
  attribute_tokens?: string[]
  version?:          number | null   // 楽観的ロック用
}

export function useUpdateAnnotation() {
  const queryClient = useQueryClient()
  const datasetId   = useViewerStore((s) => s.currentDatasetId)
  return useMutation({
    mutationFn: ({ token, body }: { token: string; body: UpdateAnnotationBody }) =>
      apiFetch<Annotation>(`/annotations/${token}`, {
        method: 'PATCH',
        body:   JSON.stringify(body),
      }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['annotation', datasetId, data.token] })
      queryClient.invalidateQueries({ queryKey: ['annotations'] })
      queryClient.invalidateQueries({ queryKey: ['sample-annotations', datasetId, data.sample_token] })
      queryClient.invalidateQueries({ queryKey: ['instance-annotations', datasetId, data.instance_token] })
      queryClient.invalidateQueries({ queryKey: ['sample-instances', datasetId, data.sample_token] })
    },
  })
}

// POST /annotations — 新規 BBox 追加
export interface CreateAnnotationBody {
  sample_token:      string
  instance_token?:   string | null
  new_instance?:     { category_token: string } | null
  translation:       number[]
  rotation:          number[]
  size:              number[]
  prev?:             string | null
  next?:             string | null
  visibility_token?: string | null
  attribute_tokens?: string[]
}

export function useCreateAnnotation() {
  const queryClient = useQueryClient()
  const datasetId   = useViewerStore((s) => s.currentDatasetId)
  return useMutation({
    mutationFn: (body: CreateAnnotationBody) =>
      apiFetch<Annotation>('/annotations', {
        method: 'POST',
        body:   JSON.stringify(body),
      }),
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['annotations'] })
      queryClient.invalidateQueries({ queryKey: ['sample-annotations', datasetId, data.sample_token] })
      queryClient.invalidateQueries({ queryKey: ['instance-annotations', datasetId, data.instance_token] })
      queryClient.invalidateQueries({ queryKey: ['sample-instances', datasetId, data.sample_token] })
      queryClient.invalidateQueries({ queryKey: ['instances'] })
    },
  })
}

// DELETE /annotations/{token} — アノテーション論理削除
export interface DeleteAnnotationVariables {
  token:          string
  sample_token:   string
  instance_token: string
}

export function useDeleteAnnotation() {
  const queryClient = useQueryClient()
  const datasetId   = useViewerStore((s) => s.currentDatasetId)
  return useMutation({
    mutationFn: ({ token }: DeleteAnnotationVariables) =>
      apiFetch<void>(`/annotations/${token}`, { method: 'DELETE' }),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['annotation', datasetId, variables.token] })
      queryClient.invalidateQueries({ queryKey: ['annotations'] })
      queryClient.invalidateQueries({ queryKey: ['sample-annotations', datasetId, variables.sample_token] })
      queryClient.invalidateQueries({ queryKey: ['instance-annotations', datasetId, variables.instance_token] })
      queryClient.invalidateQueries({ queryKey: ['sample-instances', datasetId, variables.sample_token] })
      queryClient.invalidateQueries({ queryKey: ['instances'] })
    },
  })
}
