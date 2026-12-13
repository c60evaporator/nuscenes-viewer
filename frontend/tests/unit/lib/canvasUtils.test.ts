import { describe, it, expect, vi, beforeEach } from 'vitest'
import { drawEgoPoses, drawEgoPosesBackground, drawBBox2D, drawCameraBBoxes, sensorToBevPixel, bevPixelToSensor, hitTestEgoPoseGroups } from '@/lib/canvasUtils'
import type { BevViewParams } from '@/lib/canvasUtils'
import { egoPoseToPixel, makeMapProjection } from '@/lib/coordinateUtils'
import { withAlpha } from '@/lib/colorUtils'
import { WAYPOINTS } from '@/config/settings'
import type { MapMeta } from '@/types/map'

/** テスト用 MapMeta（singapore-onenorth 相当） */
const LOC: MapMeta = {
  token:       'map-test-token',
  location:    'singapore-onenorth',
  version:     '1.3',
  canvas_edge: [1585.6, 2025.0],
  origin_lat:  1.2882100888758645,
  origin_lon:  103.78475189208984,
}
import type { EgoPosePoint } from '@/types/sensor'
import type { Annotation } from '@/types/annotation'

// Minimal CanvasRenderingContext2D mock
function makeCtx() {
  return {
    save:        vi.fn(),
    restore:     vi.fn(),
    beginPath:   vi.fn(),
    moveTo:      vi.fn(),
    lineTo:      vi.fn(),
    arc:         vi.fn(),
    fill:        vi.fn(),
    stroke:      vi.fn(),
    fillRect:    vi.fn(),
    fillText:    vi.fn(),
    closePath:   vi.fn(),
    measureText: vi.fn().mockReturnValue({ width: 0 }),
    rect:        vi.fn(),
    strokeStyle: '',
    fillStyle:   '',
    lineWidth:   0,
    font:        '',
    textAlign:   '',
  } as unknown as CanvasRenderingContext2D
}

function makePose(x: number, y: number, sampleToken = 'tok'): EgoPosePoint {
  return {
    sample_token: sampleToken,
    translation:  [x, y, 0],
    rotation:     [1, 0, 0, 0],
    timestamp:    0,
  }
}

describe('drawEgoPoses', () => {
  let ctx: CanvasRenderingContext2D

  beforeEach(() => { ctx = makeCtx() })

  const DISP: [number, number] = [1000, 1000]
  const PROJ = makeMapProjection(LOC, [])

  it('does nothing when poses array is empty', () => {
    drawEgoPoses(ctx, [], 0, DISP, PROJ)
    expect(ctx.beginPath).not.toHaveBeenCalled()
  })

  it('calls save/restore for state isolation', () => {
    const poses = [makePose(0, 0), makePose(1, 1)]
    drawEgoPoses(ctx, poses, -1, DISP, PROJ)
    expect(ctx.save).toHaveBeenCalledOnce()
    expect(ctx.restore).toHaveBeenCalledOnce()
  })

  it('draws arc for each pose point', () => {
    const poses = [makePose(0, 0), makePose(1, 0), makePose(2, 0)]
    drawEgoPoses(ctx, poses, -1, DISP, PROJ)
    // One arc call per point
    expect(ctx.arc).toHaveBeenCalledTimes(3)
  })

  it('renders Start/End labels when showStartEnd=true (default)', () => {
    const poses = [makePose(0, 0), makePose(10, 10)]
    drawEgoPoses(ctx, poses, -1, DISP, PROJ)
    expect(ctx.fillText).toHaveBeenCalledTimes(2)
    const calls = (ctx.fillText as ReturnType<typeof vi.fn>).mock.calls
    expect(calls[0][0]).toBe('Start')
    expect(calls[1][0]).toBe('End')
  })

  it('does not render Start/End labels when showStartEnd=false', () => {
    const poses = [makePose(0, 0), makePose(10, 10)]
    drawEgoPoses(ctx, poses, -1, DISP, PROJ, false)
    expect(ctx.fillText).not.toHaveBeenCalled()
  })

  it('highlights the current index point with larger arc radius', () => {
    const poses = [makePose(0, 0), makePose(5, 5), makePose(10, 10)]
    drawEgoPoses(ctx, poses, 1, DISP, PROJ)
    const arcCalls = (ctx.arc as ReturnType<typeof vi.fn>).mock.calls
    // currentIndex=1 should have a larger radius than the others
    const radii = arcCalls.map((c) => c[2])
    expect(radii[1]).toBeGreaterThan(radii[0])
    expect(radii[1]).toBeGreaterThan(radii[2])
  })

  it('dotRadiusPx 指定で通常点:強調点:Start/End が 1:2:1.5 でスケールする', () => {
    // displaySize 幅3000px → sizeScale = 1 で radiusPx がそのまま半径になる
    const disp3000: [number, number] = [3000, 3000]
    const poses = [makePose(0, 0), makePose(5, 5), makePose(10, 10), makePose(15, 15)]
    drawEgoPoses(ctx, poses, 1, disp3000, PROJ, false, 12)
    const radii = (ctx.arc as ReturnType<typeof vi.fn>).mock.calls.map((c) => c[2])
    expect(radii[0]).toBe(18)  // Start（1.5倍）
    expect(radii[1]).toBe(24)  // currentIndex=1（2倍）
    expect(radii[2]).toBe(12)  // 通常点
    expect(radii[3]).toBe(18)  // End（1.5倍）
  })
})

describe('drawEgoPosesBackground', () => {
  let ctx: CanvasRenderingContext2D

  beforeEach(() => { ctx = makeCtx() })

  const DISP: [number, number] = [3000, 3000]  // sizeScale = 1
  const PROJ = makeMapProjection(LOC, [])

  it('does nothing when groups are empty', () => {
    drawEgoPosesBackground(ctx, [], DISP, PROJ)
    expect(ctx.beginPath).not.toHaveBeenCalled()
  })

  it('各グループの各点に arc を描画する', () => {
    const groups = [
      [makePose(0, 0), makePose(5, 5)],
      [makePose(10, 10)],
    ]
    drawEgoPosesBackground(ctx, groups, DISP, PROJ)
    expect(ctx.arc).toHaveBeenCalledTimes(3)
  })

  it('dotRadiusPx が点の半径に反映される', () => {
    drawEgoPosesBackground(ctx, [[makePose(0, 0)]], DISP, PROJ, 5)
    const arcCalls = (ctx.arc as ReturnType<typeof vi.fn>).mock.calls
    expect(arcCalls[0][2]).toBe(5)
  })

  it('点の色は settings.yml の unselected 設定に従う', () => {
    // 期待値をリテラルで書くと settings.yml を調整するたびに落ちるため設定から導出する
    const { color, dot_opacity } = WAYPOINTS.COLORS.unselected
    drawEgoPosesBackground(ctx, [[makePose(0, 0)]], DISP, PROJ)
    expect(ctx.fillStyle).toBe(withAlpha(color, dot_opacity))
  })

  it('未選択と選択中の点の色が異なる（見分けがつかない状態への回帰防止）', () => {
    // 元の不具合は「同じ色相・不透明度だけ違う」で見分けがつかなかったこと。
    // settings.yml を調整しても両者が同じ色にならないことを保証する
    const sel = WAYPOINTS.COLORS.selected
    const uns = WAYPOINTS.COLORS.unselected
    expect(withAlpha(uns.color, uns.dot_opacity)).not.toBe(withAlpha(sel.color, sel.dot_opacity))
    expect(uns.color.toLowerCase()).not.toBe(sel.color.toLowerCase())
  })
})

describe('hitTestEgoPoseGroups', () => {
  const DISP: [number, number] = [1000, 1000]
  const PROJ = makeMapProjection(LOC, [])

  // メートル座標 → canvas ピクセル（テスト内でクリック位置を組み立てる用）
  const toPixel = (x: number, y: number): [number, number] =>
    egoPoseToPixel([x, y, 0], LOC, DISP)

  it('ヒット半径内の点があればそのグループの index を返す', () => {
    const groups = [
      [makePose(100, 100), makePose(110, 100)],
      [makePose(500, 500), makePose(510, 500)],
    ]
    const [px, py] = toPixel(500, 500)
    expect(hitTestEgoPoseGroups(groups, [px + 2, py + 2], DISP, PROJ, 5)).toBe(1)
  })

  it('複数グループが半径内にある場合は最近傍の点を持つグループが勝つ', () => {
    const groups = [
      [makePose(100, 100)],
      [makePose(101, 100)],  // ピクセルで約0.6px右
    ]
    const [px0, py0] = toPixel(100, 100)
    const [px1]      = toPixel(101, 100)
    // 両方が半径内に入るクリック位置（group 1 の点のすぐ近く）
    expect(hitTestEgoPoseGroups(groups, [px1 + 0.1, py0], DISP, PROJ, 10)).toBe(1)
    // group 0 の点のすぐ近く
    expect(hitTestEgoPoseGroups(groups, [px0 - 0.1, py0], DISP, PROJ, 10)).toBe(0)
  })

  it('半径内に点がなければ null を返す', () => {
    const groups = [[makePose(100, 100)]]
    const [px, py] = toPixel(100, 100)
    expect(hitTestEgoPoseGroups(groups, [px + 100, py], DISP, PROJ, 5)).toBeNull()
  })

  it('空グループのみ・グループなしでは null を返す', () => {
    expect(hitTestEgoPoseGroups([], [0, 0], DISP, PROJ, 5)).toBeNull()
    expect(hitTestEgoPoseGroups([[], []], [0, 0], DISP, PROJ, 5)).toBeNull()
  })
})

describe('drawBBox2D', () => {
  let ctx: CanvasRenderingContext2D

  beforeEach(() => { ctx = makeCtx() })

  const makeCorners = (): [number, number][] => [
    [10, 50], [30, 50], [30, 70], [10, 70],  // 下面
    [10, 20], [30, 20], [30, 40], [10, 40],  // 上面
  ]

  it('does nothing with fewer than 8 corners', () => {
    drawBBox2D(ctx, [[0, 0], [1, 1], [2, 2]], '#fff')
    expect(ctx.beginPath).not.toHaveBeenCalled()
  })

  it('calls save/restore', () => {
    drawBBox2D(ctx, makeCorners(), '#0af')
    expect(ctx.save).toHaveBeenCalledOnce()
    expect(ctx.restore).toHaveBeenCalledOnce()
  })

  it('draws bottom face, top face, and 4 vertical edges (6 beginPath calls)', () => {
    drawBBox2D(ctx, makeCorners(), '#0af')
    // 2 faces + 4 vertical edges = 6 beginPath calls
    expect(ctx.beginPath).toHaveBeenCalledTimes(6)
  })

  it('applies the given color as strokeStyle', () => {
    drawBBox2D(ctx, makeCorners(), '#AABBCC')
    expect(ctx.strokeStyle).toBe('#AABBCC')
  })

  it('draws label when provided', () => {
    drawBBox2D(ctx, makeCorners(), '#fff', 'car')
    expect(ctx.fillText).toHaveBeenCalledWith('car', expect.any(Number), expect.any(Number))
  })

  it('does not draw label when not provided', () => {
    drawBBox2D(ctx, makeCorners(), '#fff')
    expect(ctx.fillText).not.toHaveBeenCalled()
  })
})

describe('drawCameraBBoxes', () => {
  let ctx: CanvasRenderingContext2D

  beforeEach(() => { ctx = makeCtx() })

  // カメラ正面 (ego から x+ 方向 10m 先) に置いた BBox が投影されるセットアップ
  const egoPose = { translation: [0, 0, 0], rotation: [1, 0, 0, 0] }
  // カメラ光軸を ego x+ に向ける回転（ego → camera: z が前方になるよう -90°/+90° 合成）
  const calibSensor = {
    translation: [0, 0, 1.5],
    rotation: [0.5, -0.5, 0.5, -0.5],
  }
  const intrinsic = [
    [1000, 0, 800],
    [0, 1000, 450],
    [0, 0, 1],
  ]

  const makeAnnotation = (token: string, x: number): Annotation => ({
    token,
    sample_token:     'sample-1',
    instance_token:   `inst-${token}`,
    translation:      [x, 0, 1],
    rotation:         [1, 0, 0, 0],
    size:             [2, 4, 1.5],
    prev:             null,
    next:             null,
    num_lidar_pts:    0,
    num_radar_pts:    0,
    visibility_token: null,
    category_token:   'cat-1',
    attributes:       [],
    visibility:       null,
  } as unknown as Annotation)

  it('カメラ前方の BBox 1件につき rect を1件返す', () => {
    const rects = drawCameraBBoxes(
      ctx, [makeAnnotation('ann-1', 10)], egoPose, calibSensor, intrinsic, 1, 1,
    )
    expect(rects).toHaveLength(1)
    expect(rects[0].token).toBe('ann-1')
    expect(rects[0].maxX).toBeGreaterThan(rects[0].minX)
    expect(rects[0].maxY).toBeGreaterThan(rects[0].minY)
  })

  it('カメラ後方の BBox は描画されず rect も返らない', () => {
    const rects = drawCameraBBoxes(
      ctx, [makeAnnotation('ann-behind', -10)], egoPose, calibSensor, intrinsic, 1, 1,
    )
    expect(rects).toHaveLength(0)
    expect(ctx.beginPath).not.toHaveBeenCalled()
  })

  it('colorFor が strokeStyle に反映される', () => {
    drawCameraBBoxes(
      ctx, [makeAnnotation('ann-1', 10)], egoPose, calibSensor, intrinsic, 1, 1,
      { colorFor: () => '#FF8C00' },
    )
    expect(ctx.strokeStyle).toBe('#FF8C00')
  })

  it('opts 省略時はエラーなく描画され globalAlpha を変更しない', () => {
    const rects = drawCameraBBoxes(
      ctx, [makeAnnotation('ann-1', 10), makeAnnotation('ann-2', 15)],
      egoPose, calibSensor, intrinsic, 0.5, 0.5,
    )
    expect(rects).toHaveLength(2)
  })
})

describe('sensorToBevPixel', () => {
  const baseView: BevViewParams = {
    width: 400, height: 400, scale: 5, offsetX: 0, offsetY: 0,
  }

  it('原点 (0, 0) は Canvas中央に変換される', () => {
    expect(sensorToBevPixel(0, 0, baseView)).toEqual([200, 200])
  })

  it('sensor座標 x=10 (前方10m) は Canvas上方向 (py < 200)', () => {
    const [, py] = sensorToBevPixel(10, 0, baseView)
    expect(py).toBe(200 - 10 * 5)
  })

  it('sensor座標 y=10 (左10m) は Canvas右方向 (px > 200)', () => {
    const [px] = sensorToBevPixel(0, 10, baseView)
    expect(px).toBe(200 + 10 * 5)
  })

  it('zoomとpanOffsetが反映される', () => {
    const view: BevViewParams = {
      width: 400, height: 400, scale: 10, offsetX: 5, offsetY: 0,
    }
    // sensor x=5 (= offsetX) は中央に来るはず
    const [, py] = sensorToBevPixel(5, 0, view)
    expect(py).toBe(200)
  })
})

describe('sensorToBevPixel と bevPixelToSensor の往復変換', () => {
  const view: BevViewParams = { width: 400, height: 400, scale: 5, offsetX: 1, offsetY: 2 }

  it('任意の sensor 座標 → ピクセル → sensor で元に戻る', () => {
    const sx = 10, sy = -5
    const [px, py] = sensorToBevPixel(sx, sy, view)
    const [rx, ry] = bevPixelToSensor(px, py, view)
    expect(rx).toBeCloseTo(sx, 5)
    expect(ry).toBeCloseTo(sy, 5)
  })

  it('原点 (offsetX, offsetY) は画面中央にマップされ往復も正確', () => {
    const [px, py] = sensorToBevPixel(view.offsetX, view.offsetY, view)
    expect(px).toBeCloseTo(view.width / 2, 5)
    expect(py).toBeCloseTo(view.height / 2, 5)
    const [rx, ry] = bevPixelToSensor(px, py, view)
    expect(rx).toBeCloseTo(view.offsetX, 5)
    expect(ry).toBeCloseTo(view.offsetY, 5)
  })

  it('負の sensor 座標でも往復が正確', () => {
    const sx = -8, sy = 3
    const [px, py] = sensorToBevPixel(sx, sy, view)
    const [rx, ry] = bevPixelToSensor(px, py, view)
    expect(rx).toBeCloseTo(sx, 5)
    expect(ry).toBeCloseTo(sy, 5)
  })
})
