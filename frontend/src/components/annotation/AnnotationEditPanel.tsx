import { useState, useRef, useMemo } from 'react'
import { useVisibilities, useAttributes, useUpdateAnnotation, useCreateAnnotation } from '@/api/annotations'
import { ApiError } from '@/api/client'
import { useCategories } from '@/api/categories'
import { useInstances } from '@/api/instances'
import { useSceneSamples } from '@/api/scenes'
import { quaternionToEulerDeg, eulerDegToQuaternion } from '@/lib/coordinateUtils'
import { useLongPressButton } from '@/hooks/useLongPressButton'
import {
    translateAnnotation,
    rotateAnnotation,
    resizeAnnotation,
    SIZE_MIN,
} from '@/lib/bboxEditOps'
import { resolveDefaultSize } from '@/lib/bboxDefaults'
import { useEditStore } from '@/store/editStore'
import { compareCategoryOrder } from '@/lib/categoryOrder'
import type { Annotation } from '@/types/annotation'
import type { EgoPosePoint } from '@/types/sensor'

interface Props {
  annotation:             Annotation | null
  sceneToken:             string | null
  allowedInstanceTokens?: Set<string> | null
  egoPose?:               EgoPosePoint | null
  addModePrev?:           string | null
  addModeNext?:           string | null
}

// ── スタイル定数 ────────────────────────────────────────────────────────────

const BTN: React.CSSProperties = {
  padding:         '5px 0',
  background:      '#374151',
  color:           '#6B7280',
  border:          '1px solid #4B5563',
  borderRadius:    '3px',
  cursor:          'not-allowed',
  fontSize:        '13px',
  fontWeight:      'bold',
  lineHeight:      1,
}

const INPUT: React.CSSProperties = {
  flex:            1,
  minWidth:        0,
  padding:         '2px 4px',
  background:      '#1F2937',
  color:           '#9CA3AF',
  border:          '1px solid #374151',
  borderRadius:    '3px',
  fontSize:        '11px',
  textAlign:       'right' as const,
}

const SELECT: React.CSSProperties = {
  width:           '100%',
  padding:         '2px 4px',
  background:      '#1F2937',
  color:           '#9CA3AF',
  border:          '1px solid #374151',
  borderRadius:    '3px',
  fontSize:        '11px',
}

const LABEL: React.CSSProperties = {
  width:           '72px',
  flexShrink:      0,
  fontSize:        '11px',
  color:           '#9CA3AF',
  paddingTop:      '2px',
}

const ROW: React.CSSProperties = {
  display:         'flex',
  alignItems:      'flex-start',
  gap:             '4px',
  marginBottom:    '5px',
}

const READONLY_VAL: React.CSSProperties = {
  flex:            1,
  fontSize:        '11px',
  color:           '#6B7280',
  wordBreak:       'break-all',
  paddingTop:      '2px',
}

// ── 有効/無効に応じたスタイルヘルパー ──────────────────────────────────────

const inputFor = (enabled: boolean): React.CSSProperties => ({
  ...INPUT,
  color:  enabled ? '#D1D5DB' : INPUT.color,
  border: enabled ? '1px solid #4B5563' : INPUT.border,
  cursor: enabled ? 'text' : 'not-allowed',
})

const selectFor = (enabled: boolean): React.CSSProperties => ({
  ...SELECT,
  color:  enabled ? '#D1D5DB' : SELECT.color,
  border: enabled ? '1px solid #4B5563' : SELECT.border,
  cursor: enabled ? 'pointer' : 'not-allowed',
})

const ctrlBtnFor = (enabled: boolean): React.CSSProperties => ({
  ...BTN,
  background: enabled ? '#2563EB' : BTN.background,
  color:  enabled ? '#FFFFFF' : BTN.color,
  cursor: enabled ? 'pointer' : 'not-allowed',
})

// ── サブコンポーネント ───────────────────────────────────────────────────────

function BBoxButtonRow({ children, last = false }: { children: React.ReactNode; last?: boolean }) {
  return (
    <div style={{
      display:             'grid',
      gridTemplateColumns: 'repeat(3, 1fr)',
      gap:                 '4px',
      marginBottom:        last ? 0 : '4px',
    }}>
      {children}
    </div>
  )
}

function CtrlButton({
  label, enabled, onTick, onRelease,
}: {
  label:     string
  enabled:   boolean
  onTick:    () => void
  onRelease: () => void
}) {
  const press = useLongPressButton({
    onTick:    enabled ? onTick    : () => {},
    onRelease: enabled ? onRelease : () => {},
  })
  return (
    <button
      disabled={!enabled}
      style={ctrlBtnFor(enabled)}
      {...(enabled ? press : {})}
    >
      {label}
    </button>
  )
}

interface EditableInputProps {
  value:       number | undefined
  placeholder: string
  enabled:     boolean
  onCommit:    (parsed: number) => void
}

function EditableInput({ value, placeholder, enabled, onCommit }: EditableInputProps) {
  const fmt = (v: number | undefined) => (v !== undefined ? v.toFixed(3) : '')
  const [localValue, setLocalValue] = useState(fmt(value))
  const [isTyping,   setIsTyping]   = useState(false)
  const [prevValue,  setPrevValue]  = useState(value)
  const inputRef     = useRef<HTMLInputElement>(null)
  const cancelingRef = useRef(false)

  // 派生 state: 外部の value が変わり、かつ入力中でなければ表示値を同期する
  if (!isTyping && prevValue !== value) {
    setPrevValue(value)
    setLocalValue(fmt(value))
  }

  const commit = () => {
    if (cancelingRef.current) {
      cancelingRef.current = false
      return
    }
    const parsed = parseFloat(localValue)
    if (Number.isFinite(parsed)) {
      onCommit(parsed)
    } else {
      setLocalValue(fmt(value))
    }
    setIsTyping(false)
  }

  const cancel = () => {
    cancelingRef.current = true
    setLocalValue(fmt(value))
    setIsTyping(false)
    inputRef.current?.blur()
  }

  return (
    <input
      ref={inputRef}
      disabled={!enabled}
      value={localValue}
      placeholder={placeholder}
      style={{ ...inputFor(enabled), textAlign: 'center' }}
      onFocus={() => setIsTyping(true)}
      onChange={(e) => setLocalValue(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter')  { e.preventDefault(); commit() }
        if (e.key === 'Escape') { e.preventDefault(); cancel() }
      }}
      onBlur={commit}
    />
  )
}

function EditableTripleRow({ label, values, placeholders, enabled, onCommit }: {
  label:        string
  values:       (number | undefined)[]
  placeholders: string[]
  enabled:      boolean
  onCommit:     (index: 0 | 1 | 2, parsed: number) => void
}) {
  return (
    <div style={{ marginBottom: '5px' }}>
      <span style={{ fontSize: '11px', color: '#9CA3AF', display: 'block', marginBottom: '2px' }}>
        {label}
      </span>
      <div style={{ display: 'grid', gridTemplateColumns: 'repeat(3, 1fr)', gap: '3px' }}>
        {values.map((v, i) => (
          <EditableInput
            key={i}
            value={v}
            placeholder={placeholders[i]}
            enabled={enabled}
            onCommit={(parsed) => onCommit(i as 0 | 1 | 2, parsed)}
          />
        ))}
      </div>
    </div>
  )
}

function ReadOnlyRow({ label, value }: { label: string; value?: string | null }) {
  return (
    <div style={ROW}>
      <span style={LABEL}>{label}</span>
      <span style={READONLY_VAL}>{value ?? '—'}</span>
    </div>
  )
}

// ── メインコンポーネント ────────────────────────────────────────────────────

export default function AnnotationEditPanel({
  annotation, sceneToken, allowedInstanceTokens, egoPose, addModePrev, addModeNext,
}: Props) {
  const { data: visibilities = [] } = useVisibilities()
  const { data: attributes   = [] } = useAttributes()
  const { data: categories   = [] } = useCategories()
  const sortedCategories = useMemo(
    () => [...categories].sort((a, b) => compareCategoryOrder(a.name, b.name)),
    [categories],
  )
  const { data: samples      = [] } = useSceneSamples(sceneToken)
  const { data: instancesRes }      = useInstances({ sceneToken: sceneToken ?? undefined, limit: 500 })
  const instances = instancesRes?.items ?? []

  // editStore
  const editMode            = useEditStore((s) => s.mode)
  const editSession         = useEditStore((s) => s.session)
  const currentAnnotation   = useEditStore((s) => s.getCurrentAnnotation())
  const isDirty             = useEditStore((s) => s.isDirty())
  const endSession          = useEditStore((s) => s.endSession)
  const updateSessionLive   = useEditStore((s) => s.updateSessionLive)
  const commitChange        = useEditStore((s) => s.commitChange)

  const updateAnnotation = useUpdateAnnotation()
  const createAnnotation = useCreateAnnotation()
  const isSaving = updateAnnotation.isPending || createAnnotation.isPending

  // session中はストア優先、それ以外はprops.annotation
  const displayAnnotation = currentAnnotation ?? annotation

  // sessionからの派生値
  const fixedSampleToken     = editSession?.fixedSampleToken     ?? null
  const fixedInstanceToken   = editSession?.fixedInstanceToken   ?? null
  const isInstanceSelectable = editSession?.isInstanceSelectable ?? false

  const euler = displayAnnotation?.rotation && displayAnnotation.rotation.length === 4
    ? quaternionToEulerDeg(displayAnnotation.rotation)
    : null

  const checkedAttrTokens = new Set((displayAnnotation?.attributes ?? []).map((a) => a.token))

  // PATCH は visibility_token=null を「変更なし」と扱うため、設定済みの値は解除できない。
  // 選べると保存後に元の値へ戻ってしまうので、編集モードでは「—」を選択不可にする
  const visibilityClearable =
    editSession?.mode !== 'edit' || editSession.history[0].visibility_token === null

  // ── 有効/無効の判定値 ─────────────────────────────────────────────────────
  const isEditing          = editMode !== 'view'
  const isAdd              = editMode === 'add'
  const ctrlButtonsEnabled = isEditing && currentAnnotation !== null && egoPose != null
  const inputsEnabled      = isEditing && currentAnnotation !== null

  // instance ドロップダウンの表示値・有効状態・選択肢
  const instanceEnabled = isAdd && isInstanceSelectable
  const instanceSelectValue = isEditing
    ? (instanceEnabled
        ? (displayAnnotation?.instance_token === '' ? '__new__' : (displayAnnotation?.instance_token ?? '__new__'))
        : (fixedInstanceToken ?? '__new__'))
    : (displayAnnotation?.instance_token ?? '')
  const instanceOptions = (instanceEnabled && allowedInstanceTokens != null)
    ? instances.filter((i) => allowedInstanceTokens.has(i.token))
    : instances

  // category: instance が '__new__' のときのみ有効
  const categoryEnabled = isEditing && instanceSelectValue === '__new__'
  const fixedInstance   = fixedInstanceToken
    ? (instances.find((i) => i.token === fixedInstanceToken) ?? null)
    : null
  const categorySelectValue = (!categoryEnabled && isEditing)
    ? (fixedInstance?.category_token ?? displayAnnotation?.category_token ?? '')
    : (displayAnnotation?.category_token ?? '')

  // sample: 常に無効だが編集・追加モード時は固定値を表示
  const sampleSelectValue = isEditing
    ? (fixedSampleToken ?? displayAnnotation?.sample_token ?? '')
    : (displayAnnotation?.sample_token ?? '')

  const sampleLabel = (token: string) => {
    const s = samples.find((s) => s.token === token)
    if (!s) return token.substring(0, 12) + '...'
    const d = new Date(s.timestamp / 1000)
    return d.toISOString().substring(11, 23)
  }

  const handleSaveBBox = async () => {
    if (!currentAnnotation || !editSession) return

    // Add モード + new instance の場合, category_token が空でないかチェック
    if (editSession.mode === 'add') {
        const isNewInstance =
            currentAnnotation.instance_token === '' ||
            currentAnnotation.instance_token === '__new__'
        if (isNewInstance && !currentAnnotation.category_token) {
            alert('Please select a category for the new instance.')
            return
        }
    }
    
    try {
      if (editSession.mode === 'edit') {
        await updateAnnotation.mutateAsync({
          token: editSession.targetToken,
          body: {
            translation:      currentAnnotation.translation,
            rotation:         currentAnnotation.rotation,
            size:             currentAnnotation.size,
            visibility_token: currentAnnotation.visibility_token,
            attribute_tokens: currentAnnotation.attributes.map((a) => a.token),
            version:          currentAnnotation.edit_version ?? null,
          },
        })
      } else {
        const isNewInstance =
          !currentAnnotation.instance_token || currentAnnotation.instance_token === '__new__'
        await createAnnotation.mutateAsync({
          sample_token:     currentAnnotation.sample_token,
          instance_token:   isNewInstance ? null : currentAnnotation.instance_token,
          new_instance:     isNewInstance
            ? { category_token: currentAnnotation.category_token }
            : null,
          translation:      currentAnnotation.translation,
          rotation:         currentAnnotation.rotation,
          size:             currentAnnotation.size,
          prev:             addModePrev ?? null,
          next:             addModeNext ?? null,
          visibility_token: currentAnnotation.visibility_token,
          attribute_tokens: currentAnnotation.attributes.map((a) => a.token),
        })
      }
      endSession()
    } catch (e) {
      if (e instanceof ApiError) {
        if      (e.status === 409) alert('Conflict: another edit was applied. Please cancel and retry.')
        else if (e.status === 404) alert('Annotation not found. It may have been deleted.')
        else if (e.status === 400) alert(`Invalid request: ${e.message}`)
        else                       alert(`Save failed: ${e.message}`)
      } else {
        alert(`Unexpected error: ${(e as Error).message}`)
      }
    }
  }

  return (
    <div style={{
      overflowY:  'auto',
      height:     '100%',
      padding:    '8px',
      fontSize:   '12px',
      color:      '#D1D5DB',
      boxSizing:  'border-box',
    }}>

      {/* ── BBox Ctrl ─────────────────────────────────────────────────── */}
      <div style={{
        border:        '1px solid #374151',
        borderRadius:  '4px',
        padding:       '8px',
        marginBottom:  '10px',
        background:    '#111827',
      }}>
        <div style={{ textAlign: 'center', fontSize: '11px', color: '#9CA3AF', marginBottom: '6px' }}>
          Bounding box ctrl
        </div>
        {/* 1行目: ↺ ▲ ↻ */}
        <BBoxButtonRow>
          <CtrlButton label="↺" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ rotation: rotateAnnotation(currentAnnotation, false).rotation }) }}
            onRelease={commitChange} />
          <CtrlButton label="▲" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation || !egoPose) return; updateSessionLive({ translation: translateAnnotation(currentAnnotation, 'y+', egoPose).translation }) }}
            onRelease={commitChange} />
          <CtrlButton label="↻" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ rotation: rotateAnnotation(currentAnnotation, true).rotation }) }}
            onRelease={commitChange} />
        </BBoxButtonRow>
        {/* 2行目: ◄ ▼ ► */}
        <BBoxButtonRow>
          <CtrlButton label="◄" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation || !egoPose) return; updateSessionLive({ translation: translateAnnotation(currentAnnotation, 'x-', egoPose).translation }) }}
            onRelease={commitChange} />
          <CtrlButton label="▼" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation || !egoPose) return; updateSessionLive({ translation: translateAnnotation(currentAnnotation, 'y-', egoPose).translation }) }}
            onRelease={commitChange} />
          <CtrlButton label="►" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation || !egoPose) return; updateSessionLive({ translation: translateAnnotation(currentAnnotation, 'x+', egoPose).translation }) }}
            onRelease={commitChange} />
        </BBoxButtonRow>
        {/* 3行目: +W +L +H */}
        <BBoxButtonRow>
          <CtrlButton label="+W" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ size: resizeAnnotation(currentAnnotation, 0, +1).size }) }}
            onRelease={commitChange} />
          <CtrlButton label="+L" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ size: resizeAnnotation(currentAnnotation, 1, +1).size }) }}
            onRelease={commitChange} />
          <CtrlButton label="+H" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; const r = resizeAnnotation(currentAnnotation, 2, +1); updateSessionLive({ size: r.size, translation: r.translation }) }}
            onRelease={commitChange} />
        </BBoxButtonRow>
        {/* 4行目: −W −L −H */}
        <BBoxButtonRow last>
          <CtrlButton label="−W" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ size: resizeAnnotation(currentAnnotation, 0, -1).size }) }}
            onRelease={commitChange} />
          <CtrlButton label="−L" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; updateSessionLive({ size: resizeAnnotation(currentAnnotation, 1, -1).size }) }}
            onRelease={commitChange} />
          <CtrlButton label="−H" enabled={ctrlButtonsEnabled}
            onTick={() => { if (!currentAnnotation) return; const r = resizeAnnotation(currentAnnotation, 2, -1); updateSessionLive({ size: r.size, translation: r.translation }) }}
            onRelease={commitChange} />
        </BBoxButtonRow>
      </div>

      {/* ── translation / size / rotation ─────────────────────────────── */}
      <EditableTripleRow
        label="translation"
        values={[displayAnnotation?.translation[0], displayAnnotation?.translation[1], displayAnnotation?.translation[2]]}
        placeholders={['x', 'y', 'z']}
        enabled={inputsEnabled}
        onCommit={(index, parsed) => {
          if (!currentAnnotation) return
          const t = [...currentAnnotation.translation] as [number, number, number]
          t[index] = parsed
          updateSessionLive({ translation: t })
          commitChange()
        }}
      />
      <EditableTripleRow
        label="size"
        values={[displayAnnotation?.size[0], displayAnnotation?.size[1], displayAnnotation?.size[2]]}
        placeholders={['W', 'L', 'H']}
        enabled={inputsEnabled}
        onCommit={(index, parsed) => {
          if (!currentAnnotation) return
          const s = [...currentAnnotation.size] as [number, number, number]
          s[index] = Math.max(SIZE_MIN, parsed)
          updateSessionLive({ size: s })
          commitChange()
        }}
      />
      <EditableTripleRow
        label="rotation"
        values={[euler?.yaw, euler?.pitch, euler?.roll]}
        placeholders={['yaw', 'pitch', 'roll']}
        enabled={inputsEnabled}
        onCommit={(index, parsed) => {
          if (!currentAnnotation) return
          const cur = euler ?? { yaw: 0, pitch: 0, roll: 0 }
          const e = { ...cur }
          if (index === 0) e.yaw   = parsed
          if (index === 1) e.pitch = parsed
          if (index === 2) e.roll  = parsed
          updateSessionLive({ rotation: eulerDegToQuaternion(e.yaw, e.pitch, e.roll) })
          commitChange()
        }}
      />

      {/* ── visibility ────────────────────────────────────────────────── */}
      <div style={ROW}>
        <span style={LABEL}>visibility</span>
        <select
          disabled={!isEditing}
          value={displayAnnotation?.visibility_token ?? ''}
          style={selectFor(isEditing)}
          onChange={(e) => {
            if (!currentAnnotation) return
            const visibility = visibilities.find((v) => v.token === e.target.value) ?? null
            updateSessionLive({ visibility_token: visibility?.token ?? null, visibility })
            commitChange()
          }}
        >
          <option value="" disabled={!visibilityClearable}>—</option>
          {visibilities.map((v) => (
            <option key={v.token} value={v.token}>{v.level}</option>
          ))}
        </select>
      </div>

      {/* ── attributes ────────────────────────────────────────────────── */}
      <div style={ROW}>
        <span style={LABEL}>attributes</span>
        <div style={{
          flex:          1,
          border:        '1px solid #374151',
          borderRadius:  '3px',
          padding:       '4px',
          maxHeight:     '90px',
          overflowY:     'auto',
          background:    '#1F2937',
        }}>
          {attributes.length === 0 && (
            <span style={{ fontSize: '11px', color: '#6B7280' }}>—</span>
          )}
          {attributes.map((a) => (
            <label key={a.token} style={{
              display:    'flex',
              alignItems: 'center',
              gap:        '4px',
              cursor:     isEditing ? 'pointer' : 'not-allowed',
              padding:    '1px 0',
            }}>
              <input
                type="checkbox"
                disabled={!isEditing}
                checked={checkedAttrTokens.has(a.token)}
                onChange={(e) => {
                  if (!currentAnnotation) return
                  const others = currentAnnotation.attributes.filter((x) => x.token !== a.token)
                  updateSessionLive({ attributes: e.target.checked ? [...others, a] : others })
                  commitChange()
                }}
                style={{ accentColor: '#4A90D9', cursor: isEditing ? 'pointer' : 'not-allowed' }}
              />
              <span style={{ fontSize: '11px', color: '#9CA3AF' }}>{a.name}</span>
            </label>
          ))}
        </div>
      </div>

      {/* ── sample ────────────────────────────────────────────────────── */}
      <div style={ROW}>
        <span style={LABEL}>sample</span>
        <select
          disabled
          value={sampleSelectValue}
          style={SELECT}
          onChange={() => {}}
        >
          <option value="">—</option>
          {samples.map((s) => (
            <option key={s.token} value={s.token}>{sampleLabel(s.token)}</option>
          ))}
        </select>
      </div>

      {/* ── instance ──────────────────────────────────────────────────── */}
      <div style={ROW}>
        <span style={LABEL}>instance</span>
        <select
          disabled={!instanceEnabled}
          value={instanceSelectValue}
          style={selectFor(instanceEnabled)}
          onChange={(e) => {
            if (!currentAnnotation) return
            const val = e.target.value
            const newToken = (val === '__new__' || val === '') ? '' : val
            const changes: Partial<Annotation> = { instance_token: newToken }
            let newCategory = currentAnnotation.category_token
            if (newToken !== '') {
              const inst = instances.find((i) => i.token === newToken)
              if (inst) {
                newCategory = inst.category_token
                const defaultSize = resolveDefaultSize(inst.category_name)
                if (defaultSize) changes.size = defaultSize
              }
            }
            changes.category_token = newCategory
            updateSessionLive(changes)
            commitChange()
          }}
        >
          <option value="">—</option>
          <option value="__new__">new instance</option>
          {instanceOptions.map((inst) => (
            <option key={inst.token} value={inst.token}>
              {inst.category_name} ({inst.token.substring(0, 8)})
            </option>
          ))}
        </select>
      </div>

      {/* ── category ──────────────────────────────────────────────────── */}
      <div style={ROW}>
        <span style={LABEL}>category</span>
        <select
          disabled={!categoryEnabled}
          value={categorySelectValue}
          style={selectFor(categoryEnabled)}
          onChange={(e) => {
            if (!currentAnnotation) return
            const newToken = e.target.value
            const changes: Partial<Annotation> = { category_token: newToken }
            if (editSession?.mode === 'add') {
              const cat = categories.find((c) => c.token === newToken)
              if (cat) {
                const defaultSize = resolveDefaultSize(cat.name)
                if (defaultSize) changes.size = defaultSize
              }
            }
            updateSessionLive(changes)
            commitChange()
          }}
        >
          <option value="">—</option>
          {sortedCategories.map((c) => (
            <option key={c.token} value={c.token}>{c.name}</option>
          ))}
        </select>
      </div>

      {/* ── 読み取り専用フィールド ─────────────────────────────────────── */}
      <div style={{ borderTop: '1px solid #374151', marginTop: '6px', paddingTop: '6px' }}>
        <ReadOnlyRow label="token"      value={displayAnnotation?.token} />
        <ReadOnlyRow label="prev"       value={displayAnnotation?.prev} />
        <ReadOnlyRow label="next"       value={displayAnnotation?.next} />
        <ReadOnlyRow label="lidar_pts"  value={displayAnnotation?.num_lidar_pts?.toString()} />
        <ReadOnlyRow label="radar_pts"  value={displayAnnotation?.num_radar_pts?.toString()} />
      </div>

      {/* ── Save BBox ボタン ──────────────────────────────────────────── */}
      <button
        disabled={!isDirty || isSaving}
        style={{
          width:        '100%',
          padding:      '8px',
          marginTop:    '10px',
          background:   (isDirty && !isSaving) ? '#4A90D9' : '#374151',
          color:        (isDirty && !isSaving) ? '#FFFFFF' : '#6B7280',
          border:       'none',
          borderRadius: '4px',
          cursor:       (isDirty && !isSaving) ? 'pointer' : 'not-allowed',
          fontSize:     '13px',
          fontWeight:   'bold',
        }}
        onClick={handleSaveBBox}
      >
        {isSaving ? 'Saving...' : 'Save BBox'}
      </button>

      {/* ── Cancel Edit ボタン ─────────────────────────────────────────── */}
      {(() => {
        const active = isEditing
        return (
          <button
            disabled={!active}
            onClick={active ? endSession : undefined}
            style={{
              width:         '100%',
              padding:       '8px',
              marginTop:     '6px',
              background:    active ? '#DC2626' : '#374151',
              color:         active ? '#FFFFFF'  : '#6B7280',
              border:        'none',
              borderRadius:  '4px',
              cursor:        active ? 'pointer' : 'not-allowed',
              fontSize:      '13px',
              fontWeight:    'bold',
            }}
          >
            Cancel Edit
          </button>
        )
      })()}
    </div>
  )
}
