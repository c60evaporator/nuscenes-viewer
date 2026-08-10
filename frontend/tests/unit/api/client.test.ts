import { describe, it, expect, beforeEach } from 'vitest'
import { apiUrl, ApiError } from '@/api/client'
import { useViewerStore } from '@/store/viewerStore'

const DS = '11111111-2222-4333-8444-555555555555'

describe('apiUrl', () => {
  beforeEach(() => {
    useViewerStore.setState({ currentDatasetId: DS })
  })

  it('データセットを URL の階層として差し込む', () => {
    expect(apiUrl('/scenes')).toBe(`/api/v1/datasets/${DS}/scenes`)
  })

  it('クエリはパスの末尾にそのまま残る', () => {
    expect(apiUrl('/scenes?limit=50')).toBe(`/api/v1/datasets/${DS}/scenes?limit=50`)
  })

  it('入れ子のパスでもデータセットは先頭に入る', () => {
    expect(apiUrl('/samples/abc/annotations')).toBe(`/api/v1/datasets/${DS}/samples/abc/annotations`)
  })

  it('dataset スコープ外のパス（/datasets, /map-sets）には差し込まない', () => {
    expect(apiUrl('/datasets')).toBe('/api/v1/datasets')
    expect(apiUrl('/datasets?limit=500')).toBe('/api/v1/datasets?limit=500')
    expect(apiUrl(`/datasets/${DS}`)).toBe(`/api/v1/datasets/${DS}`)
    expect(apiUrl('/map-sets?limit=500')).toBe('/api/v1/map-sets?limit=500')
  })

  it('/datasets で始まる別リソースには誤って除外を適用しない', () => {
    // 前方一致だけで判定すると /datasets-foo まで除外されてしまう
    expect(apiUrl('/datasets-foo')).toBe(`/api/v1/datasets/${DS}/datasets-foo`)
  })

  it('データセット未選択ならリクエストを組み立てず ApiError を投げる', () => {
    useViewerStore.setState({ currentDatasetId: null })
    expect(() => apiUrl('/scenes')).toThrow(ApiError)
  })

  it('データセット未選択でも /datasets は組み立てられる（初期ロード用）', () => {
    useViewerStore.setState({ currentDatasetId: null })
    expect(apiUrl('/datasets?limit=500&offset=0')).toBe('/api/v1/datasets?limit=500&offset=0')
  })

  it('データセット ID はパスセグメントとしてエンコードされる', () => {
    // 実際の ID は UUID なのでエンコード対象は出ないが、区切り文字が
    // そのまま URL に漏れて別のパスに化けないことを担保する
    useViewerStore.setState({ currentDatasetId: 'a b/c' })
    expect(apiUrl('/scenes')).toBe('/api/v1/datasets/a%20b%2Fc/scenes')
  })
})
