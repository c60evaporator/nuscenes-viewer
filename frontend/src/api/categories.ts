import { useQuery } from '@tanstack/react-query'
import { apiFetch } from './client'
import { useViewerStore } from '@/store/viewerStore'
import type { Category } from '../types/annotation'

export function useCategories() {
  const datasetId = useViewerStore((s) => s.currentDatasetId)
  return useQuery({
    queryKey: ['categories', datasetId],
    queryFn:  () => apiFetch<Category[]>('/categories'),
    enabled:  !!datasetId,
    staleTime: Infinity,   // カテゴリはデータセット内で変化しないため無期限キャッシュ
  })
}
