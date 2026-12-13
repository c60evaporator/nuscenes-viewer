import { useCallback } from 'react'
import { useQueryClient } from '@tanstack/react-query'

import { useEditStore } from '@/store/editStore'
import { useNavigationStore } from '@/store/navigationStore'
import { useViewerStore } from '@/store/viewerStore'

/**
 * 使用中データセットを切り替える。
 *
 * setDataset だけでは前データセットの状態が残るため、後始末をここ 1 箇所に集約する。
 * 呼び出し口が複数（現状は Change Dataset モーダル）に増えても規約が割れないようにする。
 */
export function useSwitchDataset() {
  const queryClient = useQueryClient()
  const setDataset  = useViewerStore((s) => s.setDataset)
  const unlock      = useNavigationStore((s) => s.unlock)
  const endSession  = useEditStore((s) => s.endSession)

  return useCallback((datasetId: string) => {
    // viewerStore: token / location はデータセットを跨ぐと意味が変わるので全リセット
    setDataset(datasetId)
    // navigationStore: 画面遷移ロック（Scene→Sample 等）は前データセットの token を握っている
    unlock()
    // editStore: 編集セッションも前データセットの annotation を握っているので破棄する
    endSession()
    // 安全網: queryKey に datasetId を入れ忘れた経路があっても
    // 前データセットのキャッシュが表示されないようにする（datasets 一覧だけは残す）
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'datasets' })
  }, [setDataset, unlock, endSession, queryClient])
}
