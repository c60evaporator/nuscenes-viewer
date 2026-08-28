// バックエンドの schemas/dataset.py と対応させる

export interface Dataset {
  id:           string
  name:         string
  dataset_type: string
  version:      string | null
  /** DATA_ROOT からの相対パス（例: 'nuscenes', 'tractor'） */
  dataroot:     string
  description:  string | null
  created_at:   string
  /** マップ未紐付けの場合は null（Map / Sample&Map が使えない状態） */
  map_set_id:   string | null
  map_set_name: string | null
}

/**
 * データセットの統計情報（GET /datasets/{id}/stats）。
 * 各件数は対応する一覧エンドポイントの total と一致する定義。
 */
export interface DatasetStats {
  scene_count:      number
  sample_count:     number
  instance_count:   number
  annotation_count: number
  log_count:        number
  locations:        string[]
  map_set_name:     string | null
  sensor_channels:  string[]
}

export interface MapSet {
  id:          string
  name:        string
  source:      string
  version:     string | null
  /** DATA_ROOT からの相対パス（例: 'nuscenes', 'maps1'） */
  dataroot:    string
  description: string | null
  created_at:  string
}
