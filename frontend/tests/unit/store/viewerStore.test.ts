import { describe, it, expect, beforeEach } from 'vitest'
import { useViewerStore } from '@/store/viewerStore'

beforeEach(() => {
  useViewerStore.setState({
    currentDatasetId:       null,
    currentMapLocation:     null,
    currentSceneToken:      null,
    currentSampleToken:     null,
    currentInstanceToken:   null,
    currentAnnotationToken: null,
  })
})

describe('viewerStore - setDataset()', () => {
  it('データセット ID を設定する', () => {
    useViewerStore.getState().setDataset('ds-1')
    expect(useViewerStore.getState().currentDatasetId).toBe('ds-1')
  })

  it('データセット切り替え時に location / 各選択トークンを全てリセットする', () => {
    useViewerStore.setState({
      currentDatasetId:       'ds-1',
      currentMapLocation:     'boston-seaport',
      currentSceneToken:      'scene-1',
      currentSampleToken:     'sample-1',
      currentInstanceToken:   'inst-1',
      currentAnnotationToken: 'ann-1',
    })
    useViewerStore.getState().setDataset('ds-2')
    const s = useViewerStore.getState()
    expect(s.currentDatasetId).toBe('ds-2')
    expect(s.currentMapLocation).toBeNull()
    expect(s.currentSceneToken).toBeNull()
    expect(s.currentSampleToken).toBeNull()
    expect(s.currentInstanceToken).toBeNull()
    expect(s.currentAnnotationToken).toBeNull()
  })
})
