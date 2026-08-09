import { useEffect, useMemo, useRef, useState, useLayoutEffect } from 'react'
import { useBasemap, useMapByLocation } from '@/api/maps'
import { WAYPOINTS } from '@/config/settings'
import { drawEgoPoses, drawEgoPosesBackground, hitTestEgoPoseGroups } from '@/lib/canvasUtils'
import { makeMapProjection } from '@/lib/coordinateUtils'
import type { EgoPosePoint } from '@/types/sensor'

interface MapCanvasProps {
  location:       string | null           // マップ未紐付け / 未登録 location では null
  egoPoses:       EgoPosePoint[]
  currentIndex?:  number                   // 強調する点のインデックス（デフォルト -1）
  cropToContent?: boolean                  // ego pose 範囲に自動ズーム（デフォルト false）
  showStartEnd?:  boolean                  // Start/End ラベル（デフォルト true）
  centerPoint?:   [number, number] | null  // センタリングしたいメートル座標 [x, y]
  backgroundEgoPoseGroups?: EgoPosePoint[][] // 背景として薄く表示するシーングループ
  onBackgroundGroupClick?: (groupIndex: number) => void // 背景グループの Waypoint クリック時（省略時は非インタラクティブ）
  waypointSizePx?: number                  // 前景 Waypoint の点半径px（幅3000px基準。デフォルト: sample_waypoint_size）
  fitToMap?: boolean                       // true → 初期ズームを地図全体表示に固定
  className?:     string
}

export default function MapCanvas({
  location,
  egoPoses,
  currentIndex  = -1,
  cropToContent = false,
  showStartEnd  = true,
  centerPoint,
  backgroundEgoPoseGroups,
  onBackgroundGroupClick,
  waypointSizePx = WAYPOINTS.SAMPLE_WAYPOINT_SIZE,
  fitToMap      = false,
  className,
}: MapCanvasProps) {
  const canvasRef    = useRef<HTMLCanvasElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const dragStartRef = useRef({ x: 0, y: 0 })
  const mouseDownPosRef = useRef({ x: 0, y: 0 })
  const [zoom, setZoom]               = useState(1)
  const [offset, setOffset]           = useState({ x: 0, y: 0 })
  const [isDragging, setIsDragging]   = useState(false)
  const [isHoveringGroup, setIsHoveringGroup] = useState(false)
  const [containerSize, setContainerSize] = useState({ w: 0, h: 0 })
  const { data: bitmap }  = useBasemap(location)
  // canvas_edge（投影の基準）は GET /maps 由来。取得できなければフィット投影になる
  const { data: mapMeta } = useMapByLocation(location)
  const [pendingReset, setPendingReset] = useState(false)

  // basemap が取れない（マップ未紐付け / この location のマップが未登録）場合は
  // コンテナサイズの黒背景に軌跡だけを描く
  const displaySize = useMemo<[number, number]>(
    () => (bitmap ? [bitmap.width, bitmap.height] : [containerSize.w, containerSize.h]),
    [bitmap, containerSize.w, containerSize.h],
  )

  // basemap なしのときは ego pose の範囲を canvas にフィットさせる投影を使う
  const project = useMemo(
    () => makeMapProjection(
      bitmap ? mapMeta ?? null : null,
      [
        ...egoPoses.map((p) => p.translation),
        ...(backgroundEgoPoseGroups ?? []).flatMap((g) => g.map((p) => p.translation)),
      ],
    ),
    [bitmap, mapMeta, egoPoses, backgroundEgoPoseGroups],
  )

  // zoom を ref でも保持（centerPoint effect から stale closure なしで参照するため）
  const zoomRef = useRef(zoom)
  useLayoutEffect(() => { zoomRef.current = zoom })

  // basemap 全体がコンテナに収まる最小ズームを計算
  const calcMinZoom = () => {
    if (containerSize.w === 0 || containerSize.h === 0) return 0.05
    if (!bitmap) return 1  // canvas = コンテナサイズなので等倍が最小
    return Math.min(containerSize.w / bitmap.width, containerSize.h / bitmap.height)
  }

  // コンテナサイズを ResizeObserver で監視
  useEffect(() => {
    const container = containerRef.current
    if (!container) return
    const observer = new ResizeObserver((entries) => {
      const { width, height } = entries[0].contentRect
      if (width > 0 && height > 0) setContainerSize({ w: width, h: height })
    })
    observer.observe(container)
    return () => observer.disconnect()
  }, [])

  // ズーム変更時にアンカー点が動かないようオフセットを補正する
  const applyZoom = (newZoom: number, anchorX: number, anchorY: number) => {
    const ratio = newZoom / zoom
    setZoom(newZoom)
    setOffset({
      x: anchorX - (anchorX - offset.x) * ratio,
      y: anchorY - (anchorY - offset.y) * ratio,
    })
  }

  // basemap（あれば） + ego poses を単一 canvas に描画
  useEffect(() => {
    const canvas = canvasRef.current
    if (!canvas) return

    const ctx = canvas.getContext('2d')
    if (!ctx) return

    const [dispW, dispH] = displaySize
    if (dispW === 0 || dispH === 0) return

    canvas.width  = dispW
    canvas.height = dispH

    if (bitmap) {
      ctx.drawImage(bitmap, 0, 0)
    } else {
      ctx.fillStyle = '#111'
      ctx.fillRect(0, 0, dispW, dispH)
    }

    // 背景シーン群を薄く先に描画
    if (backgroundEgoPoseGroups && backgroundEgoPoseGroups.length > 0) {
      drawEgoPosesBackground(ctx, backgroundEgoPoseGroups, displaySize, project)
    }

    if (egoPoses.length === 0) return

    drawEgoPoses(ctx, egoPoses, currentIndex, displaySize, project, showStartEnd, waypointSizePx)
  }, [bitmap, egoPoses, currentIndex, showStartEnd, project, backgroundEgoPoseGroups, waypointSizePx, displaySize])

  // cropToContent: ego poses の範囲にズームし、重心をコンテナ中央にセンタリング（派生 state）
  // basemap が無い場合はフィット投影で既に範囲全体が収まっているため何もしない
  const cropDepsKey = cropToContent && bitmap
    ? `${location}-${egoPoses[0]?.sample_token ?? ''}-${egoPoses.length}-${containerSize.w}x${containerSize.h}-${bitmap.width}`
    : ''
  const [prevCropDepsKey, setPrevCropDepsKey] = useState(cropDepsKey)

  if (cropDepsKey && prevCropDepsKey !== cropDepsKey && bitmap && containerSize.w > 0 && containerSize.h > 0 && egoPoses.length > 0) {
    setPrevCropDepsKey(cropDepsKey)
    const pixels = egoPoses.map((p) => project(p.translation, displaySize))
    const pxs    = pixels.map(([px]) => px)
    const pys    = pixels.map(([, py]) => py)
    const minX = Math.min(...pxs), maxX = Math.max(...pxs)
    const minY = Math.min(...pys), maxY = Math.max(...pys)
    const rangeX = (maxX - minX) || 1
    const rangeY = (maxY - minY) || 1
    const padding = 40
    const scaleX  = (bitmap.width  - padding * 2) / rangeX
    const scaleY  = (bitmap.height - padding * 2) / rangeY
    const newZoom = Math.min(Math.min(scaleX, scaleY), 5)
    const cx = (minX + maxX) / 2
    const cy = (minY + maxY) / 2
    setZoom(newZoom)
    setOffset({ x: containerSize.w / 2 - cx * newZoom, y: containerSize.h / 2 - cy * newZoom })
  }

  // centerPoint: 指定座標をコンテナ中央に合わせる（cropToContent=true / fitToMap=true のときは除外）
  useEffect(() => {
    if (!centerPoint || !bitmap || cropToContent || fitToMap) return
    if (containerSize.w === 0 || containerSize.h === 0) return
    const [cx, cy] = project([centerPoint[0], centerPoint[1], 0], displaySize)
    setOffset({
      x: containerSize.w / 2 - cx * zoomRef.current,
      y: containerSize.h / 2 - cy * zoomRef.current,
    })
    // displaySize / project は bitmap と location から導出されるため依存に含めない
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [centerPoint, bitmap, location, cropToContent, fitToMap, containerSize])

  // location または軌跡（先頭 ego pose）が変わったらリセット（派生 state）
  const trajectoryKey = egoPoses[0]?.sample_token ?? ''
  const locationKey   = `${location}-${trajectoryKey}-${bitmap ? 'bmp' : 'nobmp'}`
  const [prevLocationKey, setPrevLocationKey] = useState('')

  if (prevLocationKey !== locationKey) {
    setPrevLocationKey(locationKey)
    setPendingReset(true)
  }

  // basemap と containerSize が揃ったらリセットを実行（派生 state）
  if (pendingReset && containerSize.w > 0) {
    if (!bitmap) {
      // フィット投影＝コンテナ全体に収まっているので等倍・原点でよい
      setZoom(1)
      setOffset({ x: 0, y: 0 })
      setPendingReset(false)
    } else {
      const minZ = Math.min(containerSize.w / bitmap.width, containerSize.h / bitmap.height) || 0.05

      if (fitToMap || cropToContent) {
        setZoom(minZ)
        setOffset({ x: 0, y: 0 })
        setPendingReset(false)
      } else if (egoPoses.length < 2) {
        if (!centerPoint) setOffset({ x: 0, y: 0 })
        setZoom(minZ)
        setPendingReset(false)
      } else {
        const pixels = egoPoses.map((p) => project(p.translation, displaySize))
        const pxs    = pixels.map(([px]) => px)
        const pys    = pixels.map(([, py]) => py)
        const minX = Math.min(...pxs), maxX = Math.max(...pxs)
        const minY = Math.min(...pys), maxY = Math.max(...pys)
        const maxRange = Math.max((maxX - minX) || 1, (maxY - minY) || 1)
        const newZoom  = Math.min(Math.max(containerSize.w / (maxRange * 3), minZ), 5)
        const [cx, cy] = centerPoint
          ? project([centerPoint[0], centerPoint[1], 0], displaySize)
          : [(minX + maxX) / 2, (minY + maxY) / 2]
        setZoom(newZoom)
        setOffset({ x: containerSize.w / 2 - cx * newZoom, y: containerSize.h / 2 - cy * newZoom })
        setPendingReset(false)
      }
    }
  }

  // マウスイベント位置の背景グループヒットテスト（onBackgroundGroupClick 指定時のみ）
  const hitTestAtEvent = (e: React.MouseEvent): number | null => {
    if (!onBackgroundGroupClick || !backgroundEgoPoseGroups) return null
    if (displaySize[0] === 0) return null
    const rect = e.currentTarget.getBoundingClientRect()
    const canvasX = (e.clientX - rect.left - offset.x) / zoom
    const canvasY = (e.clientY - rect.top  - offset.y) / zoom
    // 画面上で約8pxのクリック許容（背景ドット半径より少し大きめを下限に）
    const sizeScale   = displaySize[0] / 3000
    const hitRadiusPx = Math.max(8 / zoom, (WAYPOINTS.SCENE_WAYPOINT_SIZE + 1) * sizeScale)
    return hitTestEgoPoseGroups(
      backgroundEgoPoseGroups,
      [canvasX, canvasY],
      displaySize,
      project,
      hitRadiusPx,
    )
  }

  const handleMouseDown = (e: React.MouseEvent) => {
    setIsDragging(true)
    dragStartRef.current    = { x: e.clientX - offset.x, y: e.clientY - offset.y }
    mouseDownPosRef.current = { x: e.clientX, y: e.clientY }
  }

  const handleMouseMove = (e: React.MouseEvent) => {
    if (!isDragging) {
      if (onBackgroundGroupClick) setIsHoveringGroup(hitTestAtEvent(e) !== null)
      return
    }
    setOffset({ x: e.clientX - dragStartRef.current.x, y: e.clientY - dragStartRef.current.y })
  }

  const handleMouseUp = (e: React.MouseEvent) => {
    const wasDragging = isDragging
    setIsDragging(false)
    if (!wasDragging || !onBackgroundGroupClick) return
    // 移動量が小さければクリックとみなす（ドラッグでは選択を発火させない）
    const dx = e.clientX - mouseDownPosRef.current.x
    const dy = e.clientY - mouseDownPosRef.current.y
    if (dx * dx + dy * dy >= 25) return
    const groupIndex = hitTestAtEvent(e)
    if (groupIndex !== null) onBackgroundGroupClick(groupIndex)
  }

  const handleMouseLeave = () => {
    setIsDragging(false)
    setIsHoveringGroup(false)
  }

  const handleWheel = (e: React.WheelEvent) => {
    e.preventDefault()
    const minZoom = calcMinZoom()
    const newZoom = Math.min(Math.max(zoom * (e.deltaY > 0 ? 0.9 : 1.1), minZoom), 10)
    const rect    = e.currentTarget.getBoundingClientRect()
    applyZoom(newZoom, e.clientX - rect.left, e.clientY - rect.top)
  }

  const zoomAtCenter = (delta: number) => {
    const container = containerRef.current
    if (!container) return
    const minZoom = calcMinZoom()
    const newZoom = Math.min(Math.max(zoom * delta, minZoom), 10)
    applyZoom(newZoom, container.clientWidth / 2, container.clientHeight / 2)
  }

  return (
    <div
      className={className}
      style={{ position: 'relative', overflow: 'hidden', background: '#1a1a1a' }}
    >
      {/* ズームボタン */}
      <div style={{ position: 'absolute', top: 8, right: 8, zIndex: 10, display: 'flex', flexDirection: 'column', gap: 4 }}>
        <button
          onClick={() => zoomAtCenter(1.25)}
          style={{ width: 28, height: 28, background: 'rgba(0,0,0,0.6)', color: '#fff', border: '1px solid #555', borderRadius: 4, cursor: 'pointer', fontSize: 16, lineHeight: 1 }}
        >+</button>
        <button
          onClick={() => zoomAtCenter(0.8)}
          style={{ width: 28, height: 28, background: 'rgba(0,0,0,0.6)', color: '#fff', border: '1px solid #555', borderRadius: 4, cursor: 'pointer', fontSize: 16, lineHeight: 1 }}
        >−</button>
      </div>

      <div
        ref={containerRef}
        style={{ overflow: 'hidden', width: '100%', height: '100%', cursor: isDragging ? 'grabbing' : isHoveringGroup ? 'pointer' : 'grab' }}
        onMouseDown={handleMouseDown}
        onMouseMove={handleMouseMove}
        onMouseUp={handleMouseUp}
        onMouseLeave={handleMouseLeave}
        onWheel={handleWheel}
      >
        <canvas
          ref={canvasRef}
          style={{
            display: 'block',
            transform: `translate(${offset.x}px, ${offset.y}px) scale(${zoom})`,
            transformOrigin: 'top left',
          }}
        />
      </div>
    </div>
  )
}
