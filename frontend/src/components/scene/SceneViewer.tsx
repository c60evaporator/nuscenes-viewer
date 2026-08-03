import MapCanvas from '@/components/common/MapCanvas'
import { useSceneEgoPoses, useAllScenesEgoPoses } from '@/api/scenes'
import { WAYPOINTS } from '@/config/settings'

interface SceneViewerProps {
  sceneToken:      string | null
  location:        string | null
  allSceneTokens?: string[]   // 同一ロケーション内の全シーントークン（背景表示用）
  onSceneClick?:   (sceneToken: string) => void  // 背景 Waypoint クリックでシーン選択
}

export default function SceneViewer({ sceneToken, location, allSceneTokens, onSceneClick }: SceneViewerProps) {
  const { data: egoPoses } = useSceneEgoPoses(sceneToken)
  const { data: bgGroups } = useAllScenesEgoPoses(allSceneTokens ?? [])

  // location 未選択時のみプレースホルダ。マップ未登録（basemap なし）でも
  // MapCanvas は黒背景に軌跡を描けるのでそのまま描画する
  if (!location) {
    return (
      <div className="flex-1 flex items-center justify-center text-gray-400 text-sm">
        Please select a scene to view the map.
      </div>
    )
  }

  return (
    <MapCanvas
      location={location}
      egoPoses={egoPoses ?? []}
      showStartEnd={true}
      centerPoint={null}
      fitToMap={true}
      backgroundEgoPoseGroups={bgGroups.map((g) => g.poses)}
      waypointSizePx={WAYPOINTS.SCENE_WAYPOINT_SIZE}
      onBackgroundGroupClick={
        onSceneClick
          ? (i) => { if (bgGroups[i]) onSceneClick(bgGroups[i].token) }
          : undefined
      }
      className="flex-1 w-full h-full"
    />
  )
}
