import { create } from 'zustand'

interface ViewerState {
  currentDatasetId:       string | null
  currentMapLocation:     string | null
  currentSceneToken:      string | null
  currentSampleToken:     string | null
  currentInstanceToken:   string | null
  currentAnnotationToken: string | null

  setDataset:     (datasetId: string | null) => void
  setMapLocation: (location: string | null) => void
  setScene:       (token: string | null) => void
  setSample:      (token: string | null) => void
  setInstance:    (token: string | null) => void
  setAnnotation:  (token: string | null) => void
}

export const useViewerStore = create<ViewerState>((set) => ({
  currentDatasetId:       null,
  currentMapLocation:     null,
  currentSceneToken:      null,
  currentSampleToken:     null,
  currentInstanceToken:   null,
  currentAnnotationToken: null,

  // データセットが変わると token / location の意味が変わるため選択状態を全てリセットする
  setDataset: (datasetId) => set({
    currentDatasetId:       datasetId,
    currentMapLocation:     null,
    currentSceneToken:      null,
    currentSampleToken:     null,
    currentInstanceToken:   null,
    currentAnnotationToken: null,
  }),

  setMapLocation: (location) => set({
    currentMapLocation:     location,
    currentSceneToken:      null,
    currentSampleToken:     null,
    currentInstanceToken:   null,
    currentAnnotationToken: null,
  }),
  // シーン変更時はサンプル選択をリセット
  setScene:       (token)    => set({ currentSceneToken: token, currentSampleToken: null }),
  setSample:      (token)    => set({ currentSampleToken: token }),
  setInstance:    (token)    => set({ currentInstanceToken: token }),
  setAnnotation:  (token)    => set({ currentAnnotationToken: token }),
}))
