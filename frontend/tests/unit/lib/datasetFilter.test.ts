import { describe, it, expect } from 'vitest'
import { filterDatasets } from '@/lib/datasetFilter'
import type { Dataset } from '@/types/dataset'

function ds(over: Partial<Dataset>): Dataset {
  return {
    id:           'id-1',
    name:         'nuscenes-mini',
    dataset_type: 'nuscenes',
    version:      'v1.0-mini',
    dataroot:     'nuscenes',
    description:  null,
    created_at:   '2026-01-01T00:00:00Z',
    map_set_id:   'ms-1',
    map_set_name: 'nuscenes-map-v1.3',
    ...over,
  }
}

const DATASETS: Dataset[] = [
  ds({ id: '1', name: 'nuscenes-trainval', version: 'v1.0-trainval' }),
  ds({ id: '2', name: 'nuscenes-mini' }),
  ds({ id: '3', name: 'my-carla-town01', dataset_type: 'carla', version: null,
       map_set_id: null, map_set_name: null }),
]

const names = (items: Dataset[]) => items.map((d) => d.name)

describe('filterDatasets', () => {
  it('空クエリなら全件返す', () => {
    expect(filterDatasets(DATASETS, '')).toHaveLength(3)
  })

  it('空白だけのクエリも全件返す', () => {
    expect(filterDatasets(DATASETS, '   ')).toHaveLength(3)
  })

  it('name の部分一致で絞り込む', () => {
    expect(names(filterDatasets(DATASETS, 'mini'))).toEqual(['nuscenes-mini'])
  })

  it('大文字小文字を無視する', () => {
    expect(names(filterDatasets(DATASETS, 'CARLA'))).toEqual(['my-carla-town01'])
  })

  it('前後の空白を無視する', () => {
    expect(names(filterDatasets(DATASETS, '  mini  '))).toEqual(['nuscenes-mini'])
  })

  it('dataset_type でも引ける', () => {
    expect(names(filterDatasets(DATASETS, 'nuscenes')))
      .toEqual(['nuscenes-trainval', 'nuscenes-mini'])
  })

  it('version でも引ける', () => {
    expect(names(filterDatasets(DATASETS, 'trainval'))).toEqual(['nuscenes-trainval'])
  })

  it('map_set_name でも引ける', () => {
    expect(names(filterDatasets(DATASETS, 'map-v1.3')))
      .toEqual(['nuscenes-trainval', 'nuscenes-mini'])
  })

  it('null フィールド（version / map_set_name）で落ちない', () => {
    expect(names(filterDatasets(DATASETS, 'town01'))).toEqual(['my-carla-town01'])
  })

  it('一致しなければ空配列', () => {
    expect(filterDatasets(DATASETS, 'zzz')).toEqual([])
  })

  it('元の配列を変更しない', () => {
    filterDatasets(DATASETS, 'mini')
    expect(DATASETS).toHaveLength(3)
  })
})
