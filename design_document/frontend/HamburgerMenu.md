# ハンバーガーメニュー

画面右上端にハンバーガーボタンを設置し、クリックすると以下のようなレイアウトのハンバーガーメニューが開くようにする

![](design_mockups/hamburger_menu.png)

## ハンバーガーボタン

`frontend/src/assets/icons/hamburger.svg`をアイコンとして使用する。クリックするとハンバーガーメニューが開く

## ハンバーガーメニュー

上から順番に以下のボタンと仕切りからなる。ボタン上の左側にアイコンを表示し、右側にボタン名を表示する

- Change Dataset（アイコン`frontend/src/assets/icons/dataset.svg`）
    - Change Datasetの下に現在のデータセット名を`Current set: <現在のデータセット名>`のように表示する。データセット名の文字サイズはChange Datasetボタンの文字サイズより小さくする
    - Change Datasetボタンの下に仕切りを入れる
- Settings（アイコン`frontend/src/assets/icons/gear.svg`）
- Account（アイコン`frontend/src/assets/icons/account.svg`）
    - Accountボタンの下に仕切りを入れる
- Help（アイコン`frontend/src/assets/icons/help.svg`）
    - Helpボタンの下に仕切りを入れる
- Log out（アイコン`frontend/src/assets/icons/logout.svg`）

各ボタンを押した際の処理は後述

### Change Datasetボタンを押した際の処理

Change Datasetボタンを押すと、データセット選択用のモーダルを表示。

モーダル内は以下の左右ペイン表示

- 左側ペインに選択可能なデータセット一覧をリスト表示。検索機能も実装
- 右ペインに選択したデータセットの統計情報を表示。左ペインで選択したデータセットが、現在アプリで使用中（現在のdataset_id）のデータセットであれば「Currently selected」と下部に表示し、それ以外のデータセットであれば「Switch to this dataset」ボタンを表示。このボタンを押すと、アプリで使用するデータセット（dataset_id）が選択中のデータセットに切り替わる

```
┌─────────────────────────────────────────────────────────────┐
│  Change Dataset                                        [×]  │
├──────────────────────┬──────────────────────────────────────┤
│ [🔍 Search        ]  │  nuscenes-trainval                   │
│                      │  ┌────────────────────────────────┐  │
│ ● nuscenes-trainval  │  │ Type      nuScenes v1.0-trainval│ │
│   nuScenes · 850     │  │ Map Set   nuscenes-map-v1.3     │ │
│                      │  │ Locations boston-seaport,       │ │
│ ○ nuscenes-mini      │  │           singapore-onenorth… (4)│ │
│   nuScenes · 10      │  │ Scenes    850                   │ │
│                      │  │ Samples   34,149                │ │
│ ○ my-carla-town01    │  │ Instances 64,386                │ │
│   CARLA · 12  ⚠ No map│ │ Annotations 1,166,187           │ │
│                      │  │ Imported  2026-04-19            │ │
│                      │  └────────────────────────────────┘  │
│                      │  Description                         │
│                      │  nuScenes 公式 trainval 全850シーン  │
│                      │                                      │
│                      │        [ Currently selected ]        │
│                      │     または [ Switch to this dataset ]│
└──────────────────────┴──────────────────────────────────────┘
```

#### 使用スタック

モーダル表示には以下のスタックを使用

| 用途 | 選定 | 理由 |
|---|---|---|
| モーダル | **shadcn/ui `Dialog`** | 既に導入済み。フォーカストラップ・ESC・オーバーレイが標準で入る |
| サイズ | `max-w-4xl` 程度の中〜大モーダル | 全画面だと「戻る」が不明瞭。専用ルートにする必要もない |
| リスト | `ScrollArea` + 自前 `<ul>` | 既存の左ペインリストと同じ見た目に揃う |
| 検索 | `Input` + クライアント側 `filter` | 件数が少ないうちはサーバー検索不要 |
| バッジ | `Badge` | 「Current」「No map set」の表示 |
| ローディング | `Skeleton` | 詳細ペインの遅延取得中 |
| 警告 | `Alert` | 未保存の編集がある場合 |

Dialog を採用する最大の理由は、React Router を導入していない現構成で「専用画面」をルートとして作ると、タブ状態の保持やブラウザバックの扱いが一気に複雑になるため。

#### バックエンド処理

右ペインに表示する統計情報を取得するため、以下のような統計用エンドポイントを1本追加する

```
GET /datasets/{id}/stats
→ {
    "scene_count": 850,
    "sample_count": 34149,
    "instance_count": 64386,
    "annotation_count": 1166187,
    "log_count": 68,
    "locations": ["boston-seaport", "singapore-onenorth", ...],
    "map_set_name": "nuscenes-map-v1.3",
    "sensor_channels": ["CAM_FRONT", "LIDAR_TOP", ...]
  }
```

バックエンド側での集計処理は以下に注意する

- annotation_countの集計は速度に注意。基本的には「`annotation`テーブルの`dataset_id`が一致するレコード数 + `annotation_edits`テーブ 
  ルの`dataset_id`が一致かつ`edit_type=add`のレコード数 - `annotation_edits`テーブルの`dataset_id`が一致かつ`edit_type=deleteのレコード数」で計算できるが、時間がかかる部分があればDBにインデックスを追加する等で対処する

#### 押さえておきたい振る舞い

**① 初回起動時は自動で開く** — **見送り（未実装）**

`currentDatasetId` が `null` のとき、`apiUrl()` は `ApiError` を throw します。この状態でアプリを操作させないため、**データセット未選択なら閉じられないモーダルとして自動表示**するのが自然です（`onOpenChange` を無効化）。現在の「先頭を自動選択」より意図が明確になります。

ただし今回は見送り、`Header.tsx` の「初期データセットを自動選択」を残しました。これを入れると `currentDatasetId === null` の時間が「ユーザーが選ぶまで」に延びるため、全ページの API フックに `enabled` ガードが揃っているかの監査が必要になり、モーダル本体とは別のリスクを抱えるためです。実装する場合は次が必要になります。

- `Header.tsx` の自動選択 `useEffect` を削除
- 全 API フックの `enabled` ガード監査
- `ui/dialog.tsx` の × ボタンを隠す口（現状ハードコードされていて消せない）
- モーダルの open state を `HamburgerMenu` の外（ストア）へ持ち上げる

**② 未保存のアノテーション編集がある場合の警告**

Annotation 画面の編集モード中にデータセットを切り替えると編集が失われるため、切り替え前に確認を出します。

判定に使うのは **`editStore.isDirty()`**（`history[0]` と `draft` の深い比較）です。当初 `navigationStore` のロック状態と書いていましたが、これは誤りでした。`navigationStore` は Scene→Sample のような**画面遷移時の絞り込みフィルタ**を保持するもので、編集状態とは無関係です（`types/navigation.ts` 参照）。

**③ Header に現在のデータセット名を残すか** — **残さない**

デザインドキュメントではハンバーガーメニュー内に `Current set: xxx` を表示する設計です。ただし**メニューを開かないと現在のデータセットが分からない**のは、複数データセットを行き来する作業では不便かもしれません。

一度 Header に読み取り専用テキストとして置いてみましたが、常時表示するほどの価値がなくヘッダーの幅を圧迫するため削除しました。**モックアップどおり、現在のデータセットは ☰ 内の `Current set:` でのみ確認する**構成です。

**④ マップ未紐付けの表示**

リスト行に `⚠ No map set` のバッジを出しておくと、切り替えてから Map タブが使えないと気付く事態を防げます。
