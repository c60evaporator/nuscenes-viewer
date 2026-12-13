import { useMemo, useState } from 'react'
import MainLayout from '@/components/layout/MainLayout'
import LeftPane from '@/components/layout/LeftPane'
import RightPane from '@/components/layout/RightPane'
import SampleFilter from '@/components/sample/SampleFilter'
import SampleList from '@/components/sample/SampleList'
import SensorSelector from '@/components/sample-map/SensorSelector'
import LayerCheckboxes from '@/components/map/LayerCheckboxes'
import SampleMapViewer from '@/components/sample-map/SampleMapViewer'
import MapAnnotationInfo from '@/components/map/MapAnnotationInfo'
import { useScenes, useSceneEgoPoses } from '@/api/scenes'
import { useLogsByLocation } from '@/api/logs'
import { useSamples, useSampleSensorData } from '@/api/samples'
import { useCalibratedSensors } from '@/api/sensors'
import { useMapByLocation } from '@/api/maps'
import { useMapUnavailableNotice } from '@/lib/mapAvailability'
import { useViewerStore } from '@/store/viewerStore'
import { useNavigationStore } from '@/store/navigationStore'
import { getSampleEgoPose } from '@/lib/egoPoseUtils'
import type { CalibratedSensor } from '@/types/sensor'
import type { GeoJSONMapFeature, MapLayer } from '@/types/map'
import type { TabId } from '@/components/layout/Header'

interface SampleMapPageProps {
  activeTab:   TabId
  onTabChange: (tab: TabId) => void
}

const DEFAULT_CHANNEL = 'CAM_FRONT'

export default function SampleMapPage({ activeTab, onTabChange }: SampleMapPageProps) {
  const currentMapLocation = useViewerStore((s) => s.currentMapLocation)
  const currentDatasetId   = useViewerStore((s) => s.currentDatasetId)
  const currentSampleToken = useViewerStore((s) => s.currentSampleToken)
  const setSample          = useViewerStore((s) => s.setSample)
  const lockedSceneToken   = useNavigationStore((s) => s.lockedSceneToken)

  const [selectedSceneToken, setSelectedSceneToken] = useState<string | null>(lockedSceneToken ?? null)
  const [selectedChannel,    setSelectedChannel]    = useState<string>(DEFAULT_CHANNEL)
  const [selectedFeature,    setSelectedFeature]    = useState<GeoJSONMapFeature | null>(null)
  const [selectedLayer,      setSelectedLayer]      = useState<MapLayer | null>(null)

  // ロケーション内のシーンリスト
  const { data: logsData   } = useLogsByLocation(currentMapLocation)
  const { data: scenesData } = useScenes({ limit: 500 })

  const locationLogTokens = useMemo(
    () => new Set((logsData ?? []).map((l) => l.token)),
    [logsData],
  )

  const locationScenes = useMemo(() => {
    return (scenesData?.items ?? [])
      .filter((s) => locationLogTokens.has(s.log_token))
      .sort((a, b) => a.name.localeCompare(b.name))
  }, [scenesData, locationLogTokens])

  // データセット変更時にリセット（派生 state）
  // 前データセットの scene/sample token とフィーチャーは新データセットに存在しないため、
  // ロックの有無に関わらず必ずリセットする
  const [prevDatasetId, setPrevDatasetId] = useState(currentDatasetId)
  if (prevDatasetId !== currentDatasetId) {
    setPrevDatasetId(currentDatasetId)
    setSelectedSceneToken(null)
    setSelectedChannel(DEFAULT_CHANNEL)
    setSelectedFeature(null)
    setSelectedLayer(null)
    setSample(null)
  }

  // 初期 Scene の設定（派生 state）
  const sceneInitKey = `${lockedSceneToken ?? ''}-${locationScenes.map((s) => s.token).join(',')}`
  const [prevSceneInit, setPrevSceneInit] = useState('')
  if (prevSceneInit !== sceneInitKey) {
    setPrevSceneInit(sceneInitKey)
    if (lockedSceneToken) {
      setSelectedSceneToken(lockedSceneToken)
    } else {
      const isValidScene = locationScenes.some((s) => s.token === selectedSceneToken)
      if (!isValidScene && locationScenes.length > 0) {
        setSelectedSceneToken(locationScenes[0].token)
      }
    }
  }

  // サンプルリスト
  const { data: samplesRaw } = useSamples(selectedSceneToken)
  const samples = useMemo(
    () => [...(samplesRaw ?? [])].sort((a, b) => a.timestamp - b.timestamp),
    [samplesRaw],
  )

  // センサーデータ
  const { data: sensorDataMap } = useSampleSensorData(currentSampleToken)

  // 選択チャンネルが利用可能かチェック（利用不可なら DEFAULT_CHANNEL に戻す、派生 state）
  const channelKey = `${selectedChannel}-${Object.keys(sensorDataMap ?? {}).join(',')}`
  const [prevChannelKey, setPrevChannelKey] = useState(channelKey)
  if (prevChannelKey !== channelKey) {
    setPrevChannelKey(channelKey)
    if (sensorDataMap && !(selectedChannel in sensorDataMap)) {
      const fallback = DEFAULT_CHANNEL in sensorDataMap
        ? DEFAULT_CHANNEL
        : Object.keys(sensorDataMap)[0] ?? DEFAULT_CHANNEL
      setSelectedChannel(fallback)
    }
  }

  // Calibrated Sensors
  const { data: calibSensorsData } = useCalibratedSensors()
  const calibSensorMap = useMemo<Record<string, CalibratedSensor>>(() => {
    const map: Record<string, CalibratedSensor> = {}
    calibSensorsData?.items.forEach((cs) => { map[cs.channel] = cs })
    return map
  }, [calibSensorsData])

  // Ego Poses
  const { data: egoPoses } = useSceneEgoPoses(selectedSceneToken)

  // 現在サンプルの ego pose（LIDAR_TOP優先、フォールバックでsceneEgoPoses）
  const currentEgoPose = getSampleEgoPose(sensorDataMap, egoPoses ?? [], currentSampleToken)

  // Map メタ
  const { data: mapMeta } = useMapByLocation(currentMapLocation)
  // マップが無い場合はセンサー画像だけ表示し、理由をバナーで知らせる
  const mapNotice = useMapUnavailableNotice(currentMapLocation)

  const handleFeatureClick = (feature: GeoJSONMapFeature, layer: MapLayer) => {
    setSelectedFeature(feature)
    setSelectedLayer(layer)
  }

  return (
    <MainLayout
      activeTab={activeTab}
      onTabChange={onTabChange}
      left={
        <LeftPane
          filter={
            <div className="space-y-3">
              <SampleFilter
                scenes={locationScenes}
                selectedSceneToken={selectedSceneToken}
                onFilterChange={setSelectedSceneToken}
                locked={!!lockedSceneToken}
              />
              <SensorSelector
                sampleDataMap={sensorDataMap ?? {}}
                selectedChannel={selectedChannel}
                onChannelChange={setSelectedChannel}
              />
            </div>
          }
          noChildrenScroll
        >
          <div className="flex flex-col h-full">
            <div style={{ flex: 2 }} className="min-h-0 overflow-y-auto">
              <SampleList
                samples={samples}
                currentSampleToken={currentSampleToken}
                onSelect={setSample}
              />
            </div>
            <div style={{ flex: 1 }} className="min-h-0 overflow-y-auto border-t border-gray-700">
              <LayerCheckboxes />
            </div>
          </div>
        </LeftPane>
      }
      right={
        <RightPane>
          <MapAnnotationInfo feature={selectedFeature} layer={selectedLayer} />
        </RightPane>
      }
    >
      {mapNotice && (
        <div className="flex-shrink-0 bg-yellow-900/40 text-yellow-200 text-xs px-2 py-1">
          {mapNotice}
        </div>
      )}
      <div className="flex-1 min-h-0">
        <SampleMapViewer
          selectedChannel={selectedChannel}
          sampleDataMap={sensorDataMap ?? {}}
          calibSensorMap={calibSensorMap}
          egoPose={currentEgoPose}
          mapToken={mapMeta?.token ?? null}
          location={currentMapLocation}
          mapMeta={mapMeta ?? null}
          onFeatureClick={handleFeatureClick}
          selectedFeature={selectedFeature}
          selectedLayer={selectedLayer}
          egoPoses={egoPoses ?? []}
          currentSampleToken={currentSampleToken}
        />
      </div>
    </MainLayout>
  )
}
