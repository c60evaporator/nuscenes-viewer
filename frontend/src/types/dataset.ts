// バックエンドの schemas/dataset.py と対応させる

export interface Dataset {
  id:           string
  name:         string
  dataset_type: string
  version:      string | null
  dataroot:     string | null
  description:  string | null
  created_at:   string
  /** マップ未紐付けの場合は null（Map / Sample&Map が使えない状態） */
  map_set_id:   string | null
  map_set_name: string | null
}

export interface MapSet {
  id:          string
  name:        string
  source:      string
  version:     string | null
  description: string | null
  created_at:  string
}
