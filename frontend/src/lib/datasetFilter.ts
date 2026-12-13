import type { Dataset } from '@/types/dataset'

/**
 * Change Dataset モーダルの検索フィルタ。
 *
 * 件数が少ないうちはサーバー検索を挟まずクライアント側で絞る。
 * コンポーネントテストの土台が無い（vitest が environment: 'node'）ため、
 * ロジックだけでも単体テストできるよう純関数として切り出している。
 *
 * name / dataset_type / version / map_set_name を対象に、
 * 大文字小文字を無視した部分一致で絞り込む。
 */
export function filterDatasets(datasets: Dataset[], query: string): Dataset[] {
  const q = query.trim().toLowerCase()
  if (!q) return datasets
  return datasets.filter((d) =>
    [d.name, d.dataset_type, d.version, d.map_set_name]
      .some((field) => field != null && field.toLowerCase().includes(q))
  )
}
