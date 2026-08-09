import { useCallback, useEffect, useMemo } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { useLogs } from '@/api/logs'
import { useDatasets, useHasMapSet } from '@/api/datasets'
import { basemapQueryOptions } from '@/api/maps'
import { useViewerStore } from '@/store/viewerStore'
import { useNavigationStore } from '@/store/navigationStore'
import HamburgerMenu from './HamburgerMenu'

import SceneIcon      from '@/assets/icons/scene.svg?react'
import SampleIcon     from '@/assets/icons/sample.svg?react'
import InstanceIcon   from '@/assets/icons/instance.svg?react'
import AnnotationIcon from '@/assets/icons/annotation.svg?react'
import MapIcon        from '@/assets/icons/map.svg?react'
import SampleMapIcon  from '@/assets/icons/sample_map.svg?react'

export type TabId = 'scene' | 'sample' | 'instance' | 'annotation' | 'map' | 'sample-map'

const ACTIVE_COLOR   = '#4A90D9'
const INACTIVE_COLOR = '#ffffff'
const DISABLED_COLOR = '#6b7280'

/** マップ一式（map_set）が紐付いていないと使えないタブ */
const MAP_TABS: TabId[] = ['map', 'sample-map']
const NO_MAP_HINT = 'このデータセットにはマップが登録されていません'

export const TABS: {
  id:    TabId
  label: string
  Icon:  React.FC<React.SVGProps<SVGSVGElement>>
}[] = [
  { id: 'scene',      label: 'Scene',      Icon: SceneIcon },
  { id: 'sample',     label: 'Sample',     Icon: SampleIcon },
  { id: 'instance',   label: 'Instance',   Icon: InstanceIcon },
  { id: 'annotation', label: 'Annotation', Icon: AnnotationIcon },
  { id: 'map',        label: 'Map',        Icon: MapIcon },
  { id: 'sample-map', label: 'Sample&Map', Icon: SampleMapIcon },
]

interface HeaderProps {
  activeTab:    TabId
  onTabChange:  (tab: TabId) => void
}

export default function Header({ activeTab, onTabChange }: HeaderProps) {
  const queryClient        = useQueryClient()
  const { data: logsData } = useLogs({ limit: 500 })
  const { data: datasetsData } = useDatasets()
  // null = まだ判定できない（データセット未選択 / 一覧ロード中）
  const hasMapSet          = useHasMapSet()
  const currentDatasetId   = useViewerStore(s => s.currentDatasetId)
  const setDataset         = useViewerStore(s => s.setDataset)
  const currentMapLocation = useViewerStore(s => s.currentMapLocation)
  const setMapLocation     = useViewerStore(s => s.setMapLocation)
  const unlock             = useNavigationStore(s => s.unlock)

  const datasets = useMemo(() => datasetsData?.items ?? [], [datasetsData])
  // マップ未紐付けが確定したときだけ Map / Sample&Map を無効化する
  // （null = ロード中に一瞬 disabled になるのを避ける）
  const noMapSet = hasMapSet === false

  // location は logs の属性であり map_set の有無とは独立（マップなしでも選択できる）
  const locations = useMemo(
    () => [...new Set((logsData?.items ?? []).map(l => l.location))].sort(),
    [logsData],
  )

  const handleLocationChange = useCallback((location: string) => {
    setMapLocation(location)
    unlock()
    if (currentDatasetId) {
      queryClient.prefetchQuery(basemapQueryOptions(currentDatasetId, location))
    }
  }, [setMapLocation, unlock, queryClient, currentDatasetId])

  // 初期データセットを自動選択
  useEffect(() => {
    if (!currentDatasetId && datasets.length > 0) {
      setDataset(datasets[0].id)
    }
  }, [datasets, currentDatasetId, setDataset])

  // データ取得後に初期 location をセット（プリフェッチも実行）
  useEffect(() => {
    if (!currentMapLocation && locations.length > 0) {
      handleLocationChange(locations[0])
    }
  }, [locations, currentMapLocation, handleLocationChange])

  // マップなしデータセットに切り替わったら Map 系タブから離脱する
  useEffect(() => {
    if (noMapSet && MAP_TABS.includes(activeTab)) {
      onTabChange('scene')
    }
  }, [noMapSet, activeTab, onTabChange])

  const handleDatasetChange = useCallback((datasetId: string) => {
    setDataset(datasetId)
    // 画面遷移ロック（Scene→Sample 等）は前データセットの token を握っているため必ず解除する
    unlock()
    // 安全網: queryKey に datasetId を入れ忘れた経路があっても
    // 前データセットのキャッシュが表示されないようにする（datasets 一覧だけは残す）
    queryClient.removeQueries({ predicate: (q) => q.queryKey[0] !== 'datasets' })
  }, [setDataset, unlock, queryClient])

  const handleTabChange = (tab: TabId) => {
    unlock()
    onTabChange(tab)
  }

  return (
    // relative + z-50: ハンバーガーメニューを地図やセンサー画像の上に重ねるため
    <header className="relative z-50 flex items-center h-12 bg-black px-3 gap-3 flex-shrink-0">
      {/* Dataset プルダウン */}
      <div className="flex-shrink-0 w-48">
        <Select
          value={currentDatasetId ?? ''}
          onValueChange={handleDatasetChange}
        >
          <SelectTrigger className="h-8 text-xs bg-gray-800 border-gray-600 text-white">
            <SelectValue placeholder="Dataset" />
          </SelectTrigger>
          <SelectContent>
            {datasets.map(ds => (
              <SelectItem key={ds.id} value={ds.id} className="text-xs">
                {ds.name}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* Location プルダウン（logs 由来。マップの有無に関わらず常に有効） */}
      <div className="flex-shrink-0 w-48">
        <Select
          value={currentMapLocation ?? ''}
          onValueChange={handleLocationChange}
        >
          <SelectTrigger className="h-8 text-xs bg-gray-800 border-gray-600 text-white">
            <SelectValue placeholder="Location" />
          </SelectTrigger>
          <SelectContent>
            {locations.map(loc => (
              <SelectItem key={loc} value={loc} className="text-xs">
                {loc}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      </div>

      {/* タブ */}
      <nav className="flex items-center gap-1">
        {TABS.map(({ id, label, Icon }) => {
          const disabled = MAP_TABS.includes(id) && noMapSet
          const isActive = activeTab === id
          const color    = disabled ? DISABLED_COLOR : isActive ? ACTIVE_COLOR : INACTIVE_COLOR
          return (
            <button
              key={id}
              onClick={() => handleTabChange(id)}
              disabled={disabled}
              title={disabled ? NO_MAP_HINT : undefined}
              className="flex flex-col items-center px-3 py-1 rounded transition-colors gap-0.5 disabled:cursor-not-allowed"
            >
              <Icon
                width={22}
                height={22}
                style={{ fill: color, color }}
              />
              <span
                className="text-xs font-medium"
                style={{ color }}
              >
                {label}
              </span>
            </button>
          )
        })}
      </nav>

      {/* ハンバーガーメニュー（右端） */}
      <div className="ml-auto flex-shrink-0">
        <HamburgerMenu />
      </div>
    </header>
  )
}
