import { describe, it, expect, vi, afterEach } from 'vitest'
import { withAlpha, toRgbaArray } from '@/lib/colorUtils'

afterEach(() => {
  vi.restoreAllMocks()
})

describe('withAlpha', () => {
  it('#RRGGBB + 不透明度 → rgba 文字列', () => {
    expect(withAlpha('#1E6FD9', 0.7)).toBe('rgba(30, 111, 217, 0.7)')
  })

  it('# なしでも受け付ける', () => {
    expect(withAlpha('1E6FD9', 0.7)).toBe('rgba(30, 111, 217, 0.7)')
  })

  it('3 桁短縮形を展開する', () => {
    expect(withAlpha('#1AF', 1)).toBe('rgba(17, 170, 255, 1)')
  })

  it('大文字小文字を問わない', () => {
    expect(withAlpha('#8fb8e8', 0.5)).toBe(withAlpha('#8FB8E8', 0.5))
  })

  it('alpha 省略時は不透明', () => {
    expect(withAlpha('#000000')).toBe('rgba(0, 0, 0, 1)')
  })

  it('alpha は 0.0〜1.0 に丸める', () => {
    expect(withAlpha('#FFFFFF', -1)).toBe('rgba(255, 255, 255, 0)')
    expect(withAlpha('#FFFFFF', 2)).toBe('rgba(255, 255, 255, 1)')
  })

  it('前後の空白を無視する', () => {
    expect(withAlpha('  #1E6FD9  ', 0.7)).toBe('rgba(30, 111, 217, 0.7)')
  })

  it('解釈できない色は黒にフォールバックし警告する', () => {
    const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
    expect(withAlpha('not-a-color', 0.5)).toBe('rgba(0, 0, 0, 0.5)')
    expect(warn).toHaveBeenCalledOnce()
  })
})

describe('toRgbaArray', () => {
  it('alpha を 0-255 にスケールする', () => {
    expect(toRgbaArray('#1E6FD9', 0.7)).toEqual([30, 111, 217, 179])
  })

  it('alpha=1 は 255', () => {
    expect(toRgbaArray('#FF4444', 1)).toEqual([255, 68, 68, 255])
  })

  it('alpha=0 は 0', () => {
    expect(toRgbaArray('#FF4444', 0)).toEqual([255, 68, 68, 0])
  })

  it('withAlpha と同じ RGB を返す', () => {
    const [r, g, b] = toRgbaArray('#8FB8E8', 0.5)
    expect(withAlpha('#8FB8E8', 0.5)).toBe(`rgba(${r}, ${g}, ${b}, 0.5)`)
  })

  it('解釈できない色は黒にフォールバックする', () => {
    vi.spyOn(console, 'warn').mockImplementation(() => {})
    expect(toRgbaArray('#12345', 1)).toEqual([0, 0, 0, 255])
  })
})
