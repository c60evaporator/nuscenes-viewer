// baseURLとエラーハンドリングを一元化
import { useViewerStore } from '@/store/viewerStore'

const BASE_URL = import.meta.env.VITE_API_BASE_PATH ?? '/api/v1'

/**
 * dataset スコープの外側にあるパス（/datasets/{id} を挟まない）。
 * これ以外の全 API は URL に /datasets/{id} が必要（バックエンドの get_dataset 依存）。
 */
const NO_DATASET_PATHS = ['/datasets', '/map-sets']

export class ApiError extends Error {
  status: number
  detail: unknown
  constructor(status: number, detail: unknown, message: string) {
    super(message)
    this.name   = 'ApiError'
    this.status = status
    this.detail = detail
  }
}

/**
 * API の URL を組み立て、選択中データセットを URL の階層として差し込む。
 * 例: '/scenes?limit=50' → '/api/v1/datasets/<id>/scenes?limit=50'
 *
 * 画像 / basemap / export ZIP のように apiFetch（JSON 前提）を通せない
 * 生 fetch からも使えるよう公開している。差し込みの実装をここ 1 箇所に集約し、
 * 呼び出し側でデータセットを手書きしない。
 */
export function apiUrl(path: string): string {
  // 前方一致だけで判定すると /datasets-foo のような別リソースまで除外されるため、
  // セグメント境界（末尾 / クエリ開始 / 完全一致）まで見る
  if (NO_DATASET_PATHS.some((p) => path === p || path.startsWith(`${p}/`) || path.startsWith(`${p}?`))) {
    return `${BASE_URL}${path}`
  }
  const datasetId = useViewerStore.getState().currentDatasetId
  if (!datasetId) {
    // 各フックの enabled で防ぐのが基本。ここは二重の防御（データセット無しの
    // URL を組み立てて 404 を撃つより、投げる前に落とす）
    throw new ApiError(0, null, 'データセットが選択されていません')
  }
  return `${BASE_URL}/datasets/${encodeURIComponent(datasetId)}${path}`
}

export async function apiFetch<T>(
  path: string,
  options?: RequestInit
): Promise<T> {
  // FormData 送信時は Content-Type を付けない（ブラウザが multipart boundary を付与）
  const isFormData = options?.body instanceof FormData
  const res = await fetch(apiUrl(path), {
    ...options,
    headers: {
      ...(isFormData ? {} : { 'Content-Type': 'application/json' }),
      ...options?.headers,
    },
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    const detailStr = typeof err.detail === 'string'
      ? err.detail
      : JSON.stringify(err.detail)
    throw new ApiError(res.status, err.detail, detailStr ?? 'API error')
  }
  if (res.status === 204) return undefined as T
  return res.json() as Promise<T>
}
