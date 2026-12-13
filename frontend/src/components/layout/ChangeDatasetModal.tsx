import { useMemo, useState } from 'react'

import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Skeleton } from '@/components/ui/skeleton'
import { useDatasets, useDatasetStats } from '@/api/datasets'
import { useSwitchDataset } from '@/hooks/useSwitchDataset'
import { filterDatasets } from '@/lib/datasetFilter'
import { useEditStore } from '@/store/editStore'
import { useViewerStore } from '@/store/viewerStore'
import type { Dataset, DatasetStats } from '@/types/dataset'

interface ChangeDatasetModalProps {
  open:         boolean
  onOpenChange: (open: boolean) => void
}

const num = (n: number) => n.toLocaleString()

/** Locations のように長くなりうるリストは先頭 2 件＋件数で畳む */
function summarizeList(values: string[], head = 2): string {
  if (values.length === 0) return '—'
  if (values.length <= head) return values.join(', ')
  return `${values.slice(0, head).join(', ')}… (${values.length})`
}

export default function ChangeDatasetModal({ open, onOpenChange }: ChangeDatasetModalProps) {
  const { data, isLoading }  = useDatasets()
  const currentDatasetId     = useViewerStore((s) => s.currentDatasetId)
  const switchDataset        = useSwitchDataset()
  // 編集中の破棄警告は navigationStore（画面遷移フィルタ）ではなく editStore で判定する
  const isDirty              = useEditStore((s) => s.isDirty())

  const [query, setQuery]           = useState('')
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [confirming, setConfirming] = useState(false)

  const datasets = useMemo(() => data?.items ?? [], [data])
  const filtered = useMemo(() => filterDatasets(datasets, query), [datasets, query])

  // 開くたびに現在のデータセットを選択した状態に戻す（派生 state）
  const openKey = open ? `open:${currentDatasetId ?? ''}` : 'closed'
  const [prevOpenKey, setPrevOpenKey] = useState('closed')
  if (prevOpenKey !== openKey) {
    setPrevOpenKey(openKey)
    if (open) {
      setQuery('')
      setSelectedId(currentDatasetId)
      setConfirming(false)
    }
  } else if (filtered.length > 0 && !filtered.some((d) => d.id === selectedId)) {
    // 検索で選択中の行が消えたら先頭に寄せる（詳細ペインが空にならないように）。
    // else にしているのは、上で戻した選択を同じレンダー内の古い selectedId で上書きしないため
    setSelectedId(filtered[0].id)
  }

  const selected  = datasets.find((d) => d.id === selectedId) ?? null
  const isCurrent = selected !== null && selected.id === currentDatasetId
  const stats     = useDatasetStats(open ? selectedId : null)

  const handleSwitch = () => {
    if (!selected) return
    if (isDirty && !confirming) {
      setConfirming(true)
      return
    }
    switchDataset(selected.id)
    onOpenChange(false)
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent className="max-w-4xl p-0 gap-0 overflow-hidden">
        <DialogHeader className="px-5 py-3 border-b border-gray-200">
          <DialogTitle className="text-base">Change Dataset</DialogTitle>
          <DialogDescription className="text-xs">
            Please select the dataset to use. Switching datasets will discard your current selections and edits.
          </DialogDescription>
        </DialogHeader>

        <div className="flex h-[440px]">
          {/* 左ペイン: 検索 + 一覧 */}
          <div className="w-[260px] flex-shrink-0 flex flex-col border-r border-gray-200">
            <div className="p-3">
              <Input
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search"
                aria-label="Search datasets"
              />
            </div>

            <ul className="flex-1 overflow-y-auto px-2 pb-2">
              {isLoading && (
                <li className="px-2 py-3 text-xs text-gray-400">Loading…</li>
              )}
              {!isLoading && datasets.length === 0 && (
                <li className="px-2 py-3 text-xs text-gray-400">
                  データセットがありません。scripts/import_nuscenes.py で投入してください
                </li>
              )}
              {!isLoading && datasets.length > 0 && filtered.length === 0 && (
                <li className="px-2 py-3 text-xs text-gray-400">
                  「{query}」に一致するデータセットがありません
                </li>
              )}

              {filtered.map((ds) => (
                <li key={ds.id}>
                  <button
                    type="button"
                    onClick={() => { setSelectedId(ds.id); setConfirming(false) }}
                    aria-current={ds.id === selectedId}
                    className={`w-full text-left rounded px-2 py-2 transition-colors ${
                      ds.id === selectedId ? 'bg-blue-50' : 'hover:bg-gray-50'
                    }`}
                  >
                    <div className="flex items-center gap-1.5">
                      <span className="text-sm text-gray-900 truncate">{ds.name}</span>
                      {ds.id === currentDatasetId && <Badge variant="current">Current</Badge>}
                    </div>
                    <div className="flex items-center gap-1.5 mt-0.5">
                      <span className="text-xs text-gray-500 truncate">
                        {ds.dataset_type}
                        {ds.version ? ` · ${ds.version}` : ''}
                      </span>
                      {ds.map_set_id === null && (
                        <Badge variant="warning">⚠ No map set</Badge>
                      )}
                    </div>
                  </button>
                </li>
              ))}
            </ul>
          </div>

          {/* 右ペイン: 統計情報 */}
          <div className="flex-1 flex flex-col overflow-y-auto p-5">
            {selected === null ? (
              <p className="text-sm text-gray-400">データセットを選択してください</p>
            ) : (
              <>
                <h3 className="text-base font-semibold text-gray-900 mb-3">{selected.name}</h3>

                <div className="rounded border border-gray-200 divide-y divide-gray-100">
                  {stats.isPending && <StatsSkeleton />}
                  {stats.isError && (
                    <p className="px-3 py-3 text-xs text-red-600">
                      統計情報を取得できませんでした
                    </p>
                  )}
                  {stats.data && <StatsTable dataset={selected} stats={stats.data} />}
                </div>

                {selected.description && (
                  <div className="mt-4">
                    <p className="text-xs font-medium text-gray-500">Description</p>
                    <p className="text-sm text-gray-800 mt-1 whitespace-pre-wrap">
                      {selected.description}
                    </p>
                  </div>
                )}

                <div className="mt-auto pt-5">
                  {confirming && (
                    <div className="mb-3 rounded border border-amber-300 bg-amber-50 px-3 py-2">
                      <p className="text-xs text-amber-800">
                        保存していない編集内容があります。切り替えると破棄されます。
                      </p>
                    </div>
                  )}

                  <div className="flex justify-end gap-2">
                    {isCurrent ? (
                      <Button variant="outline" className="text-xs" disabled>
                        Currently selected
                      </Button>
                    ) : confirming ? (
                      <>
                        <Button
                          variant="outline"
                          className="text-xs"
                          onClick={() => setConfirming(false)}
                        >
                          Cancel
                        </Button>
                        <Button
                          className="text-white text-xs"
                          style={{ backgroundColor: '#4A90D9' }}
                          onClick={handleSwitch}
                        >
                          Discard and switch
                        </Button>
                      </>
                    ) : (
                      <Button
                        className="text-white text-xs"
                        style={{ backgroundColor: '#4A90D9' }}
                        onClick={handleSwitch}
                      >
                        Switch to this dataset
                      </Button>
                    )}
                  </div>
                </div>
              </>
            )}
          </div>
        </div>
      </DialogContent>
    </Dialog>
  )
}

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex px-3 py-1.5">
      <span className="w-28 flex-shrink-0 text-xs text-gray-500">{label}</span>
      <span className="text-xs text-gray-900 break-words">{value}</span>
    </div>
  )
}

function StatsTable({ dataset, stats }: { dataset: Dataset; stats: DatasetStats }) {
  return (
    <>
      <Row
        label="Type"
        value={`${dataset.dataset_type}${dataset.version ? ` ${dataset.version}` : ''}`}
      />
      <Row label="Map Set"     value={stats.map_set_name ?? '— (No map set)'} />
      <Row label="Locations"   value={summarizeList(stats.locations)} />
      <Row label="Sensors"     value={summarizeList(stats.sensor_channels)} />
      <Row label="Logs"        value={num(stats.log_count)} />
      <Row label="Scenes"      value={num(stats.scene_count)} />
      <Row label="Samples"     value={num(stats.sample_count)} />
      <Row label="Instances"   value={num(stats.instance_count)} />
      <Row label="Annotations" value={num(stats.annotation_count)} />
      <Row label="Imported"    value={new Date(dataset.created_at).toLocaleDateString()} />
    </>
  )
}

function StatsSkeleton() {
  return (
    <>
      {Array.from({ length: 10 }).map((_, i) => (
        <div key={i} className="flex px-3 py-1.5 gap-3">
          <Skeleton className="h-3 w-24" />
          <Skeleton className="h-3 w-32" />
        </div>
      ))}
    </>
  )
}
