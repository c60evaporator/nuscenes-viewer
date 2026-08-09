import { describe, it, expect, beforeEach } from 'vitest'
import { apiUrl, ApiError } from '@/api/client'
import { useViewerStore } from '@/store/viewerStore'

const DS = '11111111-2222-4333-8444-555555555555'

describe('apiUrl', () => {
  beforeEach(() => {
    useViewerStore.setState({ currentDatasetId: DS })
  })

  it('dataset_id をクエリに付与する', () => {
    expect(apiUrl('/scenes')).toBe(`/api/v1/scenes?dataset_id=${DS}`)
  })

  it('既にクエリがある場合は & で連結する', () => {
    expect(apiUrl('/scenes?limit=50')).toBe(`/api/v1/scenes?limit=50&dataset_id=${DS}`)
  })

  it('dataset スコープ外のパス（/datasets, /map-sets）には付与しない', () => {
    expect(apiUrl('/datasets')).toBe('/api/v1/datasets')
    expect(apiUrl('/datasets?limit=500')).toBe('/api/v1/datasets?limit=500')
    expect(apiUrl(`/datasets/${DS}`)).toBe(`/api/v1/datasets/${DS}`)
    expect(apiUrl('/map-sets?limit=500')).toBe('/api/v1/map-sets?limit=500')
  })

  it('/datasets で始まる別リソースには誤って除外を適用しない', () => {
    // 前方一致だけで判定すると /datasets-foo まで除外されてしまう
    expect(apiUrl('/datasets-foo')).toBe(`/api/v1/datasets-foo?dataset_id=${DS}`)
  })

  it('データセット未選択ならリクエストを組み立てず ApiError を投げる', () => {
    useViewerStore.setState({ currentDatasetId: null })
    expect(() => apiUrl('/scenes')).toThrow(ApiError)
  })

  it('データセット未選択でも /datasets は組み立てられる（初期ロード用）', () => {
    useViewerStore.setState({ currentDatasetId: null })
    expect(apiUrl('/datasets?limit=500&offset=0')).toBe('/api/v1/datasets?limit=500&offset=0')
  })

  it('dataset_id は URL エンコードされる', () => {
    useViewerStore.setState({ currentDatasetId: 'a b/c' })
    expect(apiUrl('/scenes')).toBe('/api/v1/scenes?dataset_id=a%20b%2Fc')
  })
})
