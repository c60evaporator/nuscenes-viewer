/**
 * 色ユーティリティ
 *
 * settings.yml では「色（#RRGGBB）」と「不透明度（0.0〜1.0）」を別項目で持つ。
 * 濃さと透明度を独立に調整できるようにするためで、ここでは描画 API が要求する
 * 形式（Canvas 2D の CSS 文字列 / Deck.gl の RGBA 配列）へ変換する。
 */

export type RGBA = [number, number, number, number]

/** 解釈できない色指定のフォールバック（黒） */
const FALLBACK_RGB: [number, number, number] = [0, 0, 0]

/**
 * #RRGGBB / RRGGBB / #RGB を [r, g, b] に分解する。
 * 解釈できない場合は警告して黒を返す（設定ミスで画面が落ちないようにする）。
 */
function hexToRgb(hex: string): [number, number, number] {
  const h = hex.trim().replace(/^#/, '')

  // 3 桁短縮形（#1AF → #11AAFF）を展開する
  const full = h.length === 3
    ? h.split('').map((c) => c + c).join('')
    : h

  if (!/^[0-9a-fA-F]{6}$/.test(full)) {
    console.warn(
      `[colorUtils] 色として解釈できません: ${JSON.stringify(hex)}。` +
      'config/settings.yml の色指定を #RRGGBB 形式にしてください。',
    )
    return FALLBACK_RGB
  }

  return [
    parseInt(full.slice(0, 2), 16),
    parseInt(full.slice(2, 4), 16),
    parseInt(full.slice(4, 6), 16),
  ]
}

/** 0.0〜1.0 の範囲に丸める（設定値の書き間違いを吸収する） */
function clampAlpha(alpha: number): number {
  if (!Number.isFinite(alpha)) return 1
  return Math.min(Math.max(alpha, 0), 1)
}

/**
 * hex 色 + 不透明度 → CSS の rgba 文字列（Canvas 2D の fillStyle / strokeStyle 用）
 *
 * @example withAlpha('#1E6FD9', 0.7) // 'rgba(30, 111, 217, 0.7)'
 */
export function withAlpha(hex: string, alpha: number = 1): string {
  const [r, g, b] = hexToRgb(hex)
  return `rgba(${r}, ${g}, ${b}, ${clampAlpha(alpha)})`
}

/**
 * hex 色 + 不透明度 → RGBA 配列（Deck.gl の getFillColor 用。alpha は 0-255）
 *
 * @example toRgbaArray('#1E6FD9', 0.7) // [30, 111, 217, 179]
 */
export function toRgbaArray(hex: string, alpha: number = 1): RGBA {
  const [r, g, b] = hexToRgb(hex)
  return [r, g, b, Math.round(clampAlpha(alpha) * 255)]
}
