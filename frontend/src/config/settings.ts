import rawSettings from '../../config/settings.yml'

interface SettingsYml {
  map_projection: { max_distance_m: number }
  layer_display_order: string[]
  annotation: {
    editing_original_opacity: number
    category_order: string[]
    default_bbox_sizes: Record<string, [number, number, number]>
    translation_extrapolation_max: number
    default_forward_distance: number
    ground_height_detection: {
      lower_margin: number
      upper_margin: number
      search_radii: number[]
      bin_size: number
      refine_half_width: number
      min_points: number
      max_deviation: number
    }
  }
  waypoints: {
    scene_waypoint_size: number
    sample_waypoint_size: number
    colors: Record<WaypointRole, WaypointColor>
  }
}

/** waypoint の配色における役割。settings.yml の waypoints.colors のキーと 1:1 */
export type WaypointRole = 'selected' | 'unselected' | 'current' | 'start' | 'end'

export interface WaypointColor {
  color:        string   // #RRGGBB
  dot_opacity:  number   // 0.0〜1.0
  line_opacity?: number  // 線を描かない役割（current / start / end）では省略される
}

const s = rawSettings as unknown as SettingsYml

export const MAP_PROJECTION = {
  MAX_DISTANCE_M: s.map_projection.max_distance_m,
} as const

export const ANNOTATION = {
  EDITING_ORIGINAL_OPACITY: s.annotation.editing_original_opacity,
  CATEGORY_ORDER:            s.annotation.category_order as string[],
  DEFAULT_BBOX_SIZES:        s.annotation.default_bbox_sizes as Record<string, [number, number, number]>,
  TRANSLATION_EXTRAPOLATION_MAX: s.annotation.translation_extrapolation_max,
  DEFAULT_FORWARD_DISTANCE:      s.annotation.default_forward_distance,
  GROUND_HEIGHT_DETECTION:       s.annotation.ground_height_detection,
} as const

export const WAYPOINTS = {
  SCENE_WAYPOINT_SIZE:  s.waypoints.scene_waypoint_size,
  SAMPLE_WAYPOINT_SIZE: s.waypoints.sample_waypoint_size,
  COLORS:               s.waypoints.colors,
} as const

export const LAYER_DISPLAY_ORDER = s.layer_display_order as string[]
