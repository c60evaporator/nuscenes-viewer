import { useCallback, useEffect, useRef, useState } from 'react'
import { useCurrentDataset } from '@/api/datasets'
import ChangeDatasetModal from './ChangeDatasetModal'

import HamburgerIcon from '@/assets/icons/hamburger.svg?react'
import DatasetIcon   from '@/assets/icons/dataset.svg?react'
import GearIcon      from '@/assets/icons/gear.svg?react'
import AccountIcon   from '@/assets/icons/account.svg?react'
import HelpIcon      from '@/assets/icons/help.svg?react'
import LogoutIcon    from '@/assets/icons/logout.svg?react'

export type MenuItemId = 'change-dataset' | 'settings' | 'account' | 'help' | 'logout'

interface MenuItem {
  id:            MenuItemId
  label:         string
  Icon:          React.FC<React.SVGProps<SVGSVGElement>>
  dividerAfter?: boolean   // design_document/frontend/HamburgerMenu.md の仕切り位置
}

const MENU_ITEMS: MenuItem[] = [
  { id: 'change-dataset', label: 'Change Dataset', Icon: DatasetIcon, dividerAfter: true },
  { id: 'settings',       label: 'Settings',       Icon: GearIcon },
  { id: 'account',        label: 'Account',        Icon: AccountIcon, dividerAfter: true },
  { id: 'help',           label: 'Help',           Icon: HelpIcon,    dividerAfter: true },
  { id: 'logout',         label: 'Log out',        Icon: LogoutIcon },
]

export default function HamburgerMenu() {
  const [open, setOpen] = useState(false)
  // Change Dataset モーダルはこのコンポーネントが所有する（Radix は body へ portal するので
  // ネスト位置は問題にならない）。「未選択なら自動で開く」を実装するときは、
  // Header より上の階層から開けるようこの state をストアへ持ち上げること。
  const [datasetModalOpen, setDatasetModalOpen] = useState(false)
  const containerRef    = useRef<HTMLDivElement>(null)
  const buttonRef       = useRef<HTMLButtonElement>(null)
  const currentDataset  = useCurrentDataset()

  const close = useCallback((returnFocus = false) => {
    setOpen(false)
    if (returnFocus) buttonRef.current?.focus()
  }, [])

  // 外側クリックで閉じる
  useEffect(() => {
    if (!open) return
    const onMouseDown = (e: MouseEvent) => {
      if (!containerRef.current?.contains(e.target as Node)) close()
    }
    document.addEventListener('mousedown', onMouseDown)
    return () => document.removeEventListener('mousedown', onMouseDown)
  }, [open, close])

  // Escape で閉じてボタンにフォーカスを戻す
  useEffect(() => {
    if (!open) return
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.key === 'Escape') close(true)
    }
    document.addEventListener('keydown', onKeyDown)
    return () => document.removeEventListener('keydown', onKeyDown)
  }, [open, close])

  const handleSelect = (id: MenuItemId) => {
    close()
    if (id === 'change-dataset') {
      setDatasetModalOpen(true)
      return
    }
    // TODO: Settings / Account / Help / Log out は未実装。
    // 仕様は design_document/frontend/HamburgerMenu.md に後述される予定
  }

  return (
    <div ref={containerRef} className="relative">
      <button
        ref={buttonRef}
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-label="Menu"
        aria-haspopup="menu"
        aria-expanded={open}
        className="flex items-center justify-center w-10 h-10 rounded text-white hover:bg-neutral-800 transition-colors"
      >
        <HamburgerIcon width={26} height={26} />
      </button>

      {open && (
        <div
          role="menu"
          aria-label="Menu"
          className="absolute right-0 top-full mt-1 w-64 z-50 rounded border border-neutral-700 bg-neutral-900 shadow-lg py-1"
        >
          {MENU_ITEMS.map(({ id, label, Icon, dividerAfter }) => (
            <div key={id}>
              <button
                type="button"
                role="menuitem"
                onClick={() => handleSelect(id)}
                className="w-full flex items-center gap-3 px-4 py-2 text-white hover:bg-neutral-800 transition-colors"
              >
                <Icon width={24} height={24} className="flex-shrink-0" />
                <span className="text-base">{label}</span>
              </button>

              {/* Change Dataset の下だけ現在のデータセット名を小さく表示する */}
              {id === 'change-dataset' && (
                <p className="px-4 pb-2 pl-[52px] text-xs text-gray-400 truncate">
                  Current set: {currentDataset?.name ?? '—'}
                </p>
              )}

              {dividerAfter && <div className="my-1 border-t border-neutral-700" />}
            </div>
          ))}
        </div>
      )}

      <ChangeDatasetModal open={datasetModalOpen} onOpenChange={setDatasetModalOpen} />
    </div>
  )
}
