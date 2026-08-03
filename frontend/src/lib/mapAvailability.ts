import { useHasMapSet } from '@/api/datasets'
import { useMapByLocation } from '@/api/maps'

export const NO_MAP_SET_NOTICE  = 'このデータセットにはマップセットが紐付いていません'
export const NO_LOCATION_NOTICE = 'この location のマップは登録されていません'

/**
 * マップが表示できない理由を返す（表示できるなら null）。
 *
 * - データセットに map_set が紐付いていない
 * - map_set はあるが、その location の map_meta が無い
 *   （--allow-missing-locations で紐付けた場合に起こりうる）
 */
export function useMapUnavailableNotice(location: string | null): string | null {
  const hasMapSet = useHasMapSet()
  const { data: mapMeta, isSuccess } = useMapByLocation(location)

  if (hasMapSet === false) return NO_MAP_SET_NOTICE
  if (hasMapSet && isSuccess && !mapMeta) return NO_LOCATION_NOTICE
  return null
}
