# frontend
nuscenes-viewerのフロントエンド

## UI Overview
- 画面左上の`Dataset`プルダウンでデータセットを、隣の`Location`プルダウンでロケーションを選び、
  その中のリソース（Scene, Sample, Instance, Annotation, Map）を表示するWebアプリ
- Location の選択肢は logs 由来でマップの有無と独立。マップ未紐付けデータセットでは
  Map / Sample&Map タブのみ disabled になる
- 表示するリソースの種類を画面上側のタブで切り替え、それぞれ別画面で表示する
- リソース表示用画面はScene, Sample, Instance, Annotation, Map, Sample&Mapの6種類（各画面の詳細は後ほど記載）
- Map上に表示されたポリゴン、ライン、ポイント、およびカメラやLiDAR画面上に表示されたアノテーション（バウンディングボックス）はクリックで選択できるようにする

## Tech Stack
- 描画:      Deck.gl 9.x
- UI:        React 19 + TypeScript 5.x + Vite 6.x
- スタイル:  Tailwind CSS 3.x + shadcn/ui
- 状態管理:  Zustand 5.x
- API通信:   TanStack Query（@tanstack/react-query）5.x
- フォーム:  React Hook Form 7.x + Zod 3.x（アノテーション編集部分）
- テスト:    Vitest 4.x

## API
- baseURL: /api/v1
- クライアント: src/api/client.ts の apiFetch を必ず経由する
- コンポーネントから直接fetchを呼ばない
- `/datasets` `/map-sets` 以外は **URL に `/datasets/{id}` が必要**。
  差し込みは apiFetch / apiUrl が行うので、呼び出し側は `/scenes?limit=50` の
  ようなリソース相対パスだけを渡す
- 全 queryKey の第2要素に datasetId を入れる（`['scenes', datasetId, ...]`）。
  `staleTime: Infinity` のものは特に注意。invalidateQueries のキーも同じ並びにする

## レイアウト共通仕様
- 全体: 3ペイン構成（左280px固定 / 中央flex / 右280px固定）
- ヘッダー: 上部固定バー（黒背景）
  - 左端: Location プルダウン（データセット名はヘッダーに出さない。
    現在のデータセットは ☰ 内の `Current set:` で確認する）
  - 中央: Scene/Sample/Instance/Annotation/Map/Sample&Map タブ
  - アクティブタブは青文字
  - 右端: ハンバーガーボタン（`components/layout/HamburgerMenu.tsx`）。クリックで
    Change Dataset / Settings / Account / Help / Log out のメニューを開く。
    仕様は`design_document/frontend/HamburgerMenu.md`。
    **Change Dataset 以外の処理は未実装**（押すと閉じるだけ）
- **データセットの切り替えは ☰ → Change Dataset のモーダルからのみ行う**
  （`components/layout/ChangeDatasetModal.tsx`）。ヘッダーにプルダウンは置かない
- 切り替えの副作用は `hooks/useSwitchDataset.ts` に集約する
  （viewerStore のリセット / navigationStore の unlock / editStore の endSession /
  queryClient.removeQueries）。直接 `setDataset` を呼ばないこと
- 左ペイン: 上部フィルタ群（濃いグレー背景） + リスト（白背景・枠線あり）
- 右ペイン: テキスト情報エリア + 下部にアクションボタン（青）
- ボタン色: #4A90D9（青）
- フィルタUI背景色: #606060（濃いグレー）

### 中央ペイン（メインエリア）分割パターン
- パターンA（全面）: Scene, Sample, Map
- パターンB（上2/3 + 下1/3）: Instance, Sample&Map
- パターンC（左列60% + 右列40%、各列を上下2分割）: Annotation

## 各画面の仕様
画面デザイン案は`design_document/frontend/design_mockups`も参照

### 1. Scene
- `Location`プルダウンメニューで選択したロケーションに紐づくScene情報を表示する
- 左側のペインにSceneの一覧をリスト表示（ソートは名前順）。クリックで特定のSceneを選択できるようにする
- 左側のペイン上側にプルダウンメニューのLogフィルタを設置し、リスト表示のSceneを絞れるようにする（フィルタなしをデフォルトの選択肢にする）
- 中央のメイン画面に、左側のペインでクリック選択したSceneの全てのSampleのEgo poseの点を、地図の画像（`{map_set.dataroot}/maps`直下の対応するpng（`GET /maps/{location}/basemap` が配信））上に点の集合として表示（最初と最後の点だけ色を変えて"Start", "End"と表記）
- 右側のペインに、左側のペインで選択したSceneの情報を表示（token, description等のAPIのフィールド情報）
- 右側のペイン下部に`Samples`と`Instances`と`Sample&Map`ボタンを設置し、それぞれを押すとSceneでフィルタをかけた「Sample」画面、「Instance」画面、「Sample&Map」画面に遷移するようにする

### 2. Sample
- `Location`プルダウンメニューで選択したロケーションに紐づくSample情報を表示する
- 左側のペインにSampleの一覧をリスト表示（ソートはtimestamp昇順）。クリックで特定のSampleを選択できるようにする
- 左側のペイン上側にプルダウンメニューのSceneフィルタを設置し、リスト表示対象のSampleを絞れるようにする。デフォルト値は最初のScene。Scene画面から`Samples`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- 中央のメイン画面に、左側のペインでクリック選択したSampleのアノテーションを表示
- 中央のメイン画面に表示するのはEGO_POSE, LIDAR_TOP, FUSED_RADER, CAM_FRONT_LEFT, CAM_FRONT, CAM_FRONT_RIGHT, CAM_BACK_LEFT, CAM_BACK, CAM_BACK_RIGHT。全部で9種類の情報があるので、3x3の9分割で表示する
- EGO_POSEは上段左に表示、Scene画面の地図上に表示したEgo poseの集合と基本的には同様の表示で、そのサンプルに該当する点を大きくして色も変えて強調する
- LIDAR_TOPは上段中に表示。上から見たLiDAR点群上にアノテーションのバウンディングボックスを重ねて表示（nuscenes-devkitの`render_sample_data(sample['data']['LIDAR_TOP'], nsweeps=変数, underlay_map=True)`メソッドと同様の表示）。nsweepsに相当する変数は設定として外出ししておく
- FUSED_RADERは上段中に表示。上から見たLiDAR点群上にアノテーションのバウンディングボックスを重ねて表示（nuscenes-devkitの`render_sample_data(sample['data']['FUSED_RADER'], nsweeps=変数, underlay_map=True)`メソッドと同様の表示）。nsweepsに相当する変数は設定として外出ししておく
- CAM_FRONT_LEFTは中段左に表示。カメラ画像上にアノテーションのバウンディングボックスを表示（nuscenes-devkitの`render_sample_data(sample['data']['CAM_FRONT_LEFT'])`メソッドと同様の表示）。
- 同様にCAM_FRONTを中段中、CAM_FRONT_RIGHTを中段右、CAM_BACK_LEFTを下段左、CAM_BACKを下段中、CAM_BACK_RIGHTを下段右に表示
- バウンディングボックスはクリックできるようにする。クリックするとインスタンス情報を表示
- 将来的にLiDARやRADERなし、あるいはカメラ台数が変わった場合も想定した実装にしておく
- 右側のペインに、左側のペインで選択したSampleの情報を表示（token, timestamp等のAPIのフィールド情報、およびSampleに含まれるInstanceのリスト）。
- Instanceのリストは選択できるようにし、ダブルクリックすることで選択したInstanceのCategoryでフィルタを掛けた「Instance」画面に遷移するようにする
- 右側のペイン下部に`Annotations`ボタンを設置し、押すとSceneとSampleでフィルタをかけた「Annotations」画面に別ウィンドウで遷移するようにする

#### Sample画面 右ペイン
- 上部: サンプル情報（flex: 1）
- 中部: instance list（flex: 1、スクロール可。ダブルクリックでInstance画面に遷移）
- 下部: Annotations ボタン

### 3. Instance
- `Location`プルダウンメニューで選択したロケーションに紐づくInstance情報を表示する
- 左側のペインにInstanceの一覧をリスト表示（ソートは`frontend/config/settings.yml`の`annotation.category_order`の順番）。クリックで特定のInstanceを選択できるようにする
- 左側のペイン上側にプルダウンメニューのSceneフィルタを設置し、リスト表示対象のInstanceを絞れるようにする。デフォルト値は最初のScene。Scene画面から`Instances`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- Sceneフィルタの下にCategoryフィルタを設置（フィルタなしをデフォルトの選択肢にする）
- 左側のペイン下部には、選択インスタンスを含むサンプルを選択するためのSliderを設置（サンプルは時間順で並び替える）。このSliderで選択されたサンプルのアノテーションを、中央のメイン画面で表示する
- 中央のメイン画面は上3分の2と下3分の1で2分割する。上側には、左側のペインでクリック選択したインスタンスの、最初or真ん中or最後のサンプルのアノテーションを表示
- サンプルのアノテーション表示は左右均等2分割し、左側には最もよく写っているカメラ画像上に重ねて表示、右側にはLIDAR_TOP上に重ねて表示する（nuscenes-devkitの`nusc.render_instance()`メソッドと同様の表示）。
- 中央のメイン画面下側は左右2分割し、左側半分（EGO POSE (instance)）には、選択インスタンスを含む全サンプルのEgo poseの点を、地図の画像（`{map_set.dataroot}/maps`直下の対応するpng（`GET /maps/{location}/basemap` が配信））上に点の集合として、点が存在する範囲のみを切り出して表示。上側でアノテーションを表示しているサンプルのEgo poseは強調表示する
- メイン画面下側の右側半分（EGO POSE (scene)）には、地図の画像（`{map_set.dataroot}/maps`直下の対応するpng（`GET /maps/{location}/basemap` が配信））全体上に、Sample画面のEGO_POSEと同様にSceneのEgo pose全点を表示した上で、上側でアノテーションを表示しているサンプルのEgo poseは強調表示する
- 右側のペインに、左側のペインで選択したSampleの情報を表示（category_token, nbr_annotations等のAPIのフィールド情報、およびカテゴリ名）
- 右側のペイン下部に`Annotations`ボタンを設置し、押すとSceneとInstanceでフィルタをかけた「Annotations」画面に別ウィンドウで遷移するようにする

### 4. Annotation
- `Location`プルダウンメニューで選択したロケーションに紐づくAnnotation情報を表示する
- 左側のペインにAnnotationの一覧をリスト表示。Instance画面から`Annotations`ボタンで遷移した場合はアノテーションのSample一覧を、それ以外の場合はアノテーションのInstance一覧をリスト表示する。クリックで特定のAnnotationを選択できるようにする
- 左側のペイン上側にプルダウンメニューのSceneフィルタを設置し、リスト表示対象のInstanceを絞れるようにする。デフォルト値は最初のScene。Sample画面またはInstance画面から`Annotations`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- Sceneフィルタの下にSampleフィルタを設置（`Annotations`ボタンで遷移していない場合、フィルタなしをデフォルトの選択肢にする）。Sample画面から`Annotations`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- Sampleフィルタの下にInstanceフィルタを設置（`Annotations`ボタンで遷移していない場合、フィルタなしをデフォルトの選択肢にする）。Instance画面から`Annotations`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- 中央のメイン画面はデフォルトで左列60%・右列40%に分け、各列を上下均等に2分割する（境界はドラッグで変更可能）
- 左列は、上側に左ペインのSensorフィルタで選んだカメラ画像（BBoxの選択・移動時は最もよく写るカメラに自動切替）、下側に3D VIEW（Three.js）。どちらにもアノテーションを重ねて表示する
- 右列は、上側にLIDAR_TOP（アノテーションを重ねて表示）、下側にEGO POSE。EGO POSEは地図の画像上にSceneのEgo pose全点を表示し、現在サンプルを強調する
- バウンディングボックスはこの画面で編集・追加・削除できる。仕様は`design_document/frontend/Annotation.md`
- 右側のペインに、左側のペインで選択したAnnotationの情報を表示（translation, rotation等のAPIのフィールド情報、およびカテゴリ名）

### 5. Map
- `Location`プルダウンメニューで選択したロケーションのアノテーション（Map expansion）を表示する
- ポリゴンで表示するアノテーションは、drivable_area,road_segment,road_block,lane,lane_connector,carpark_area,stop_line,ped_crossing,walkway
- ラインで表示するアノテーションは、road_divider,lane_divider
- ポイントで表示するアノテーションはtraffic_light
- これらのアノテーションのポリゴン、ライン、ポイントは、クリックできるようにする
- 左側のペイン上側に、Map情報（version, canvas_edge等）を表示
- 左側のペイン下側に、表示するアノテーションの種類のチェックボックスを配置。デフォルトではroad_segment,lane,road_divider,lane_divider,ped_crossingのみをチェックし、残りはチェックされていない状態にする
- 中央のメイン画面に、地図の画像（`{map_set.dataroot}/maps`直下の対応するpng（`GET /maps/{location}/basemap` が配信））上にアノテーションを重ねて表示し、マウスホイールで地図を拡大縮小できるようにする
- アノテーションの凡例はUIコンポーネントとして地図とは別に置く
- 右側のペインに、中央のメイン画面でクリックしたアノテーションの情報を表示（DBにおける各カラム情報＋ポリゴンなら面積。ラインなら長さ）

### 6. Sample&Map
- `Location`プルダウンメニューで選択したロケーションに紐づくSampleのセンサ画像（カメラまたはLiDARまたはRADER）上に、Mapのアノテーション（Map expansion）を重ねて表示する
- ポリゴン、ライン、ポイントで表示するアノテーションはMap画面と同じ
- これらのアノテーションのポリゴン、ライン、ポイントは、クリックできるようにする
- アノテーションの凡例はUIコンポーネントとして別に置く
- traffic_lightは、カメラ画像の地面上にPointを表示した上で、properties.itemsの中のRED、YELLOW、GREENのCIRCLEとGREENの矢印も表示する
- 左側のペインにSampleの一覧をリスト表示（ソートはtimestamp昇順）。クリックで特定のSampleを選択できるようにする
- 左側のペイン上側にプルダウンメニューのSceneフィルタを設置し、リスト表示対象のSampleを絞れるようにする。デフォルト値は最初のScene。Scene画面から`Sample&Map`ボタンで遷移した場合、このフィルタは変更できないようにする（操作するためには一度画面上側のタブで別画面に遷移する必要がある）
- Sampleリストの下にSensorフィルタを設置。ここで選択したセンサの画像を中央のメイン画面に表示（CAM_FRONTをデフォルトの選択肢にする）
- 左側のペイン下側に、表示するアノテーションの種類のチェックボックスを配置。デフォルトではroad_segment,lane,road_divider,lane_divider,ped_crossingのみをチェックし、残りはチェックされていない状態にする
- 中央のメイン画面は上3分の2と下3分の1で2分割する。上側にSensorフィルタで選択したセンサ画像上に、先ほどのチェックボックスで選択したアノテーションを重ねて表示する
- メイン画面下側は左右2分割し、左側半分には先ほどのチェックボックスで選択したアノテーションを表示し、その上に左側のペインでクリック選択したSceneの全てのSampleのEgo poseの点を重ねて表示する
- メイン画面下側の右側半分は、将来的なアノテーションツールのための予約スペース（現時点では何も表示なしでOK）
- 右側のペインに、中央のメイン画面上側でクリックしたアノテーションの情報を表示（DBにおける各カラム情報＋ポリゴンなら面積。ラインなら長さ）

## State Management（Zustand）
### navigationStore
画面遷移時のフィルタ引き継ぎを管理する。

```typescript
interface NavigationState {
  // 画面遷移元からの固定フィルタ
  lockedSceneToken:    string | null  // Scene→Sample/Instance/Sample&Map遷移時
  lockedSampleToken:   string | null  // Sample→Annotation遷移時
  lockedInstanceToken: string | null  // Instance→Annotation遷移時
  lockedCategoryName:  string | null  // Sample→Instance遷移時

  // ロック元画面（ロック解除の判定に使用）
  lockSource: 'scene' | 'sample' | 'instance' | null
}
```

### viewerStore
- currentMapLocation:     string | null
- currentSceneToken:      string | null
- currentSampleToken:     string | null
- currentInstanceToken:   string | null
- currentAnnotationToken: string | null

### mapLayerStore
Map画面・Sample&Map画面のチェックボックス状態を管理する。
- visibleLayers: Set\<string\> — デフォルトは `road_segment, lane, road_divider, lane_divider, ped_crossing`
- toggle(layer): void
- setVisible(layer, visible): void

### layerStore
Sample画面の点群・BBox等の可視性を管理する。
- layers: Record\<string, boolean\> — `pointcloud, bbox3d, ego_trajectory, drivable_area, lane` 等
- toggle(key): void

## 描画方針
### マップ画像上の点・線描画（Scene/Instance/Annotation画面）
- HTMLCanvas（2D Context）を使用する
- マップ画像をベースレイヤーとしてCanvasに描画し、その上にEgo poseの点を描画する
- ズーム・パン機能が必要な場合はtransformで対応する
- waypointの配色は`config/settings.yml`の`waypoints.colors`で調整する（コードに色を直書きしない）。
  役割（selected / unselected / current / start / end）ごとに色と不透明度を持ち、
  Canvas系の全画面とDeck.gl系（Map / Sample&Map）で共有する

### LiDAR点群 + BBox描画（Sample/Instance/Annotation画面）
- バックエンドの GET /api/v1/sensor-data/{token}/pointcloud で
  取得したJSON座標データをCanvasに描画する
- BBoxはEgo座標系に変換してCanvasに2D投影して描画する
- Three.jsやDeck.glは使用しない（Canvasで完結させる）。例外はAnnotation画面の3D VIEW（`AnnotationThreeView`）のみ

### カメラ画像 + BBox描画（Sample/Instance/Annotation/Sample&Map画面）
- <img>タグの上にCanvas（position:absolute）を重ねてBBoxを描画する
- カメラ内部パラメータ（camera_intrinsic）を使って3D→2D投影する
- 投影計算は src/lib/coordinateUtils.ts に集約する

### Map expansion描画（Map/Sample&Map画面）
- Deck.glのGeoJsonLayerを使用する
- センサー画像上へのMap expansionオーバーレイも
  Deck.glのBitmapLayer（ベース画像）+ GeoJsonLayerで実現する

## Directory Structure
src/
├── types/          # 型定義（バックエンドschemas/と対応）
│   ├── annotation.ts, common.ts, map.ts, navigation.ts, scene.ts, sensor.ts
├── api/            # TanStack Query hooks + apiFetch
│   ├── client.ts, annotations.ts, categories.ts, instances.ts, logs.ts
│   ├── maps.ts, samples.ts, scenes.ts, sensorData.ts, sensors.ts
├── store/          # Zustand stores
│   ├── viewerStore.ts       # 選択状態（currentMapLocation, currentSceneToken, currentSampleToken, currentInstanceToken, currentAnnotationToken）
│   ├── navigationStore.ts   # 画面遷移ロック（lockedSceneToken, lockedSampleToken 等）
│   ├── mapLayerStore.ts     # Map/Sample&Map画面のレイヤー表示チェックボックス状態
│   └── layerStore.ts        # Sample画面のレイヤー可視性（pointcloud, bbox3d, ego_trajectory 等）
├── layers/         # Deck.glレイヤー定義（Map/Sample&Map画面用）
│   └── MapAnnotationLayers.ts
├── lib/
│   ├── coordinateUtils.ts  # 3D→2D投影・座標変換
│   ├── canvasUtils.ts      # Canvas描画ユーティリティ
│   └── utils.ts            # shadcn/ui用cn関数
├── pages/          # 各タブに対応するページコンポーネント
│   ├── ScenePage.tsx, SamplePage.tsx, InstancePage.tsx
│   ├── AnnotationPage.tsx, MapPage.tsx, SampleMapPage.tsx
└── components/
    ├── ui/         # shadcn/uiコンポーネント（自動生成）
    ├── layout/     # Header, MainLayout, LeftPane, RightPane
    ├── common/     # MapCanvas, PointCloudCanvas, CameraImageCanvas 等の共通描画コンポーネント
    ├── scene/
    ├── sample/
    ├── instance/
    ├── annotation/
    ├── map/
    └── sample-map/

tests/
└── unit/
    ├── lib/        # coordinateUtils.test.ts, canvasUtils.test.ts
    └── store/      # navigationStore.test.ts

## 実装上の禁止事項
- コンポーネント内に描画ロジック（座標変換・投影計算）を直接書かない
  → coordinateUtils.ts / canvasUtils.ts に集約する
- コンポーネント内から直接fetchを呼ばない
  → api/ のTanStack Queryフックを経由する
- LiDAR/カメラ描画にThree.jsを使わない
  → Canvasで完結させる（Map/Sample&MapのみDeck.gl許可、
    Annotation画面の3D VIEWのみThree.js許可）
- フィルタのロック状態をコンポーネントのlocalStateで管理しない
  → navigationStoreで管理する

## 実装済み設計メモ（仕様との差異・判断記録）

### Annotations ボタンの遷移方式
仕様では「別ウィンドウで遷移」と記載されているが、SPA では URL ベースの状態共有が未実装のため、
**同一ウィンドウでタブ遷移**する実装とした（`onTabChange('annotation')` を呼び出す）。
将来マルチウィンドウ対応が必要になった場合はこの箇所を変更する。

### Annotation 画面のデータソース切り替え
Instance 画面から遷移した場合（`lockSource === 'instance'`）は `useSampleAnnotations` ではなく
`useInstanceAnnotations(lockedInstanceToken)` をデータソースとして使用する。
サンプルが選択されていない状態でも全インスタンスアノテーションを取得できるため。

### CameraImageCanvas の再描画パターン
画像ロード後に props（annotations, egoPose, highlightToken）が変化した場合に再描画が必要。
`drawBBoxesRef`（`useRef<(() => void) | null>`）に最新クロージャを保持し、
`useEffect` から `imgRef.current?.complete` を確認して呼び出す。
`useEffect` の依存配列に直接関数を含めると stale closure になるため、このパターンを採用。

### Annotation 画面の Sample スライダー
`components/sample/SampleSlider.tsx` を Sample 画面と共用する（両モードとも `Sample[]` を渡すため）。
**連動先も配置もモードで変わる**:

| | Sample フィルタ時（`lockSource !== 'instance'`） | Instance フィルタ時（`lockSource === 'instance'`） |
|---|---|---|
| 連動先 | Sample 選択そのもの（`selectedSampleToken`） | 中央の Sample リスト（`listSelectedSampleToken`） |
| 配置 | **フィルタ欄の末尾**（Sensor と Instance リストの間） | フッター（ボタン群の上） |
| 役割 | 絞り込み条件 | リストの走査 |

Sample フィルタ時は Sample 選択が Instance 選択より上位であることを位置で示すためフィルタ欄に置く。
フィルタ欄（`LeftPane` の `filter` = `p-3`）に入れると `SampleSlider` 側の `px-3 py-2` と
二重になるので、`className=""` を渡して親の余白に任せる（`className` は任意 prop・既定は従来値）。
フィルタ欄は編集中ガードに包まれているため、追加のガード無しで編集中は操作不可になる。

index は state に持たず token から毎回導出する（`SamplePage` は `useState` + 同期ブロックを
持つが、同期ずれの余地を作らないため踏襲しない）。

### Annotation 画面の Sample 選択（ドロップダウン廃止・既定で先頭サンプル）
Sample の選択手段は**スライダーだけ**にした（ドロップダウンと二重で冗長だったため）。
これに伴い `effectiveSampleToken` から `lockedSampleToken` 優先を外している:

```
lockSource === 'instance' ? null : selectedSampleToken
```

Sample 画面から遷移したときの引き継ぎは `selectedSampleToken` の初期値
（`lockedSampleToken ?? null`）が担うので成立し、以降はスライダーがそのまま効く。
**Scene のロックは維持される**（別シーンを見たいときはタブを押し直す＝遷移時に unlock される）。
`lockedSampleToken` を優先していた頃はスライダーを効かせるために `unlock()` していたが、
ドロップダウンが無くなると「Scene が突然選択可能になる」だけの見えない副作用になるため撤回した。

Sample フィルタ時は**既定で先頭サンプルを選ぶ**（中央ペインが空のまま始まらないように）。
Scene 切り替え時も同様（リセット → 新シーンの先頭）。`useSamples` は `placeholderData` を
持たず切り替え中は空配列になるので、旧シーンのサンプルを誤って選ぶことはない。

### Annotation 画面でサンプルを変えたときのインスタンス選択
選択中インスタンスが**新しいサンプルにも含まれるなら選択を維持**し、含まれなければ解除する。
判定は `useSampleInstances` の結果（`instanceSummaries`）に対して行うが、この hook は
`placeholderData` を持たずサンプル切り替え中は `undefined` になるため、
**一覧が届くまで判定しない**（届く前に判定すると Sample 画面から引き継いだ選択まで消える）。

該当アノテーションの選択は `selectedAnnotation` が `instance_token` から引き当てるので自動追従する。
add モードでは `listSelectedInstanceToken` は null で、インスタンス選択は
`editSession.draft.instance_token` 側に載っているため、この判定の影響を受けない。

### Annotation 画面の Instance ドロップダウンは主役のときだけ描画する
Instance フィルタは Instance 画面からの遷移でしか設定できず、それ以外では必ず
「変更不可の ALL」になり縦を 1 段無駄に占有していた。`AnnotationFilter` の
`instanceFilterMode` で出し分けている（外側が `space-y-2` の縦積みなので、
消せば Sensor が自動的に 1 段繰り上がる）。

### Instance ドロップダウンのロック表示
`instanceTokenLocked && selectedInstanceToken` かつ `instanceSummaries` が空の場合、
shadcn Select に値をセットできないため styled `<div>` でトークンを截断表示する。
（`useSampleInstances(null)` はサンプル未選択時に空配列を返すため）
