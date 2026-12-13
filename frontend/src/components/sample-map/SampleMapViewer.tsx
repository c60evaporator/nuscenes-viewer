import { useQueries } from '@tanstack/react-query'
import { Group, Panel, Separator } from 'react-resizable-panels'
import CameraImageCanvas from '@/components/common/CameraImageCanvas'
import PointCloudCanvas from '@/components/common/PointCloudCanvas'
import MapViewer from '@/components/map/MapViewer'
import { mapGeoJSONQueryOptions } from '@/api/maps'
import { useMapLayerStore, ALL_MAP_LAYERS } from '@/store/mapLayerStore'
import { useViewerStore } from '@/store/viewerStore'
import type { CalibratedSensor, EgoPosePoint, SensorDataMap } from '@/types/sensor'
import type { GeoJSONFeatureCollection, GeoJSONMapFeature, MapLayer, MapMeta } from '@/types/map'

const H_SEP = 'h-1 bg-[#374151] hover:bg-blue-400 cursor-row-resize transition-colors'
const V_SEP = 'w-1 bg-[#374151] hover:bg-blue-400 cursor-col-resize transition-colors'

interface SampleMapViewerProps {
  selectedChannel:     string
  sampleDataMap:       SensorDataMap
  calibSensorMap:      Record<string, CalibratedSensor>
  egoPose:             EgoPosePoint | undefined
  mapToken:            string | null
  location:            string | null
  mapMeta:             MapMeta | null   // canvas_edge / GPS 原点（GET /maps 由来）
  onFeatureClick:      (feature: GeoJSONMapFeature, layer: MapLayer) => void
  selectedFeature?:    GeoJSONMapFeature | null
  selectedLayer?:      MapLayer | null
  egoPoses?:           EgoPosePoint[]
  currentSampleToken?: string | null
}

function Placeholder({ text }: { text: string }) {
  return (
    <div className="w-full h-full flex items-center justify-center bg-gray-900 text-gray-600 text-xs">
      {text}
    </div>
  )
}

export default function SampleMapViewer({
  selectedChannel,
  sampleDataMap,
  calibSensorMap,
  egoPose,
  mapToken,
  location,
  mapMeta,
  onFeatureClick,
  selectedFeature,
  selectedLayer,
  egoPoses,
  currentSampleToken,
}: SampleMapViewerProps) {
  const sensorBrief  = sampleDataMap[selectedChannel]
  const cameraCalib  = calibSensorMap[selectedChannel]
  const lidarCalib   = calibSensorMap[selectedChannel]
  const isCamera     = selectedChannel.startsWith('CAM_')
  const isLidar      = selectedChannel === 'LIDAR_TOP' || selectedChannel === 'FUSED_RADER'

  const lidarCalibArray = lidarCalib ? {
    translation: lidarCalib.translation,
    rotation:    lidarCalib.rotation,
  } : undefined

  // 有効レイヤーの GeoJSON を並列フェッチ（MapViewer と同じキーのため TanStack Query がキャッシュ共有）
  const enabledLayers = useMapLayerStore((s) => s.enabledLayers)
  const datasetId     = useViewerStore((s) => s.currentDatasetId)
  const results = useQueries({
    queries: ALL_MAP_LAYERS.map((layer) => ({
      ...mapGeoJSONQueryOptions(datasetId ?? '', mapToken ?? '', layer),
      enabled: !!mapToken && !!datasetId && enabledLayers.has(layer),
    })),
  })
  const mapLayerData = ALL_MAP_LAYERS
    .map((layer, i) => (results[i].data && enabledLayers.has(layer)) ? { layer, collection: results[i].data! } : null)
    .filter((x): x is { layer: MapLayer; collection: GeoJSONFeatureCollection } => x !== null)

  return (
    <Group orientation="vertical" className="w-full h-full">
      {/* 上 2/3: センサー画像 */}
      <Panel defaultSize={67}>
        <div className="w-full h-full relative overflow-hidden bg-gray-900">
          <div style={{ position: 'absolute', top: 0, left: 0, right: 0, zIndex: 10, background: 'rgba(0,0,0,0.55)', padding: '1px 4px', fontSize: 9, color: '#aaa', pointerEvents: 'none' }}>
            {selectedChannel}
          </div>

          {isCamera && sensorBrief && cameraCalib ? (
            <CameraImageCanvas
              sampleDataToken={sensorBrief.token}
              calibratedSensor={cameraCalib}
              egoPose={sensorBrief.ego_pose ?? egoPose}
              annotations={[]}
              onFeatureClick={onFeatureClick}
              selectedFeature={selectedFeature ?? null}
              mapLayerData={mapLayerData}
              location={location}
              mapMeta={mapMeta}
              className="w-full h-full"
            />
          ) : isLidar && sensorBrief ? (
            <PointCloudCanvas
              sampleDataToken={sensorBrief.token}
              egoPose={{
                sample_token: currentSampleToken ?? '',
                timestamp:    0,
                translation:  sensorBrief.ego_pose.translation,
                rotation:     sensorBrief.ego_pose.rotation,
              }}
              lidarCalibSensor={lidarCalibArray}
              annotations={[]}
              className="w-full h-full"
            />
          ) : (
            <Placeholder text={sensorBrief ? 'Loading...' : `No ${selectedChannel}`} />
          )}
        </div>
      </Panel>

      <Separator className={H_SEP} />

      {/* 下 1/3 */}
      <Panel defaultSize={33}>
        <Group orientation="horizontal" className="h-full">
          {/* 左: MapViewer（Map expansion + Ego Pose） */}
          <Panel defaultSize={50}>
            <div className="w-full h-full overflow-hidden">
              <MapViewer
                mapToken={mapToken}
                location={location}
                mapMeta={mapMeta}
                onFeatureClick={onFeatureClick}
                selectedFeature={selectedFeature ?? null}
                selectedLayer={selectedLayer ?? null}
                egoPoses={egoPoses}
                currentSampleToken={currentSampleToken}
              />
            </div>
          </Panel>

          <Separator className={V_SEP} />

          {/* 右: 将来のアノテーションツール用スペース */}
          <Panel defaultSize={50}>
            <div className="w-full h-full flex items-center justify-center bg-gray-900">
              <span style={{ color: '#555', fontSize: 11 }}>Annotation Tool (Coming Soon)</span>
            </div>
          </Panel>
        </Group>
      </Panel>
    </Group>
  )
}
