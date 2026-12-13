# AutoAnnotation

アノテーション自動化機能のUIについて記述。基本的には「Annnotation」画面内に実装される

- 「Annnotation」画面「Automatic Annotation」ボタンを押すと自動アノテーションモードに入り、Instanceフィルタは解除され、Sampleスライダー選択モードに自動遷移。Sceneフィルタは現在のものに固定される
- LiDAR点群は、デフォルトのキーフレーム1sweepだけを表示するのではなく、前のキーフレーム以降の非キーフレームも含めてEgo-poseで補正して結合して表示する（デフォルトのnuScenesデータセットの場合10sweep分が結合される）
    - バックエンド側の`/api/v1/datasets/{dataset_id}/sensor-data/{token}/pointcloud`エンドポイントを拡張し、複数sweepのLiDAR点群をまとめてego-poseでキーフレームのLIDAR_TOP座標系に補正して返せるようにする（sweep数はクエリパラメータ`num_sweeps`で渡す。`num_sweeps=1`なら既存エンドポイントと同じ挙動）
    - クラウドS3側でのParrarel GET等の設計も考慮する必要がありそう
- 以下の4種類のパイプラインから選択可（パイプライン2はなくてもいいかも。とりあえず1,3,4を作る）
    1. 3D Det / Tracking
    2. Instance Seg / Tracking / Depth & Box Fit
    3. 2D Det / Instance-Tracking / Depth＆Box Fit
    4. Open-vocab Instance-Tracking / Depth＆Box Fit
- いずれのモードでも、各段階ごとに右ペインにタブを作る。
- `sample_annotations`および`annotation_edits`テーブルに元から含まれるアノテーションが、自動アノテーションで重複追加されないような工夫を加える（詳細はパイプラインごとの項目に記載）
- 右ペインの「Cancel」ボタンを押すと”Abort the auto annotation without saving?”と警告を表示して「Confirm Abort」と「Return to Auto Annotation」をダイアログ表示し、「Confirm Abort」をクリックすると結果を保存せずに自動アノテーションモードを抜ける

## パイプライン1：3D Det / Tracking

2つのタブからなり、それぞれ以下の処理を実施する

- 3D Det：3D object detectionで、カテゴリ判定付きの3Dバウンディングボックスを全キーフレーム（サンプル）に対して検出する
- Tracking：Trackingモデルを用いて、3D Detで検出した3Dバウンディングボックス同士を紐付ける

### 3D Detタブ

3D object detection（CenterPoint等）モデルを用いて、以下のようにカテゴリ判定付きの3Dバウンディングボックスを検出する

- 「推論前モード」と「推論後モード」の2種類のモードを持つ。推論前モードで「Inference」ボタンを押すと推論後モードに遷移する。また3D Detタブ遷移時に`autoann_3d_detections`に当該シーンの下書きが保存されていれば推論後モードに自動遷移する
- 推論はjidohubの[OBJECT_DETECTION_3D]()タスク向けエージェントで実施され、入力は[Sample]()型、出力は[Detection3DOutput]()型となる。フロントエンドから呼び出してバックエンドでこの推論を実施して結果を返すための適切なエンドポイントを実装する
- 推論は、以下の単位で実施される。推論回数は`num_frames`となる
    - frame：全てのキーフレーム（サンプル）で推論を実施する
    - category：全カテゴリを一括推論する（パイプライン3のようにカテゴリグループには分けない）
    - sensor：全センサ（LiDAR、または全カメラ、またはその両方）に対して推論を一括実施する
- 推論で検出されたバウンディングボックスのうち、以下の条件を満たすものは除外される（推論を再実行せずに閾値を変更した「Redo Inference」を実現するため、バックエンド側ではより低い閾値でのフィルタリングを実施し、除外処理の多くはフロントエンドで完結させる。フロント側で完結させるには処理が重すぎる場合、バックエンド側でキャッシュを持つ設計も検討）
    - スコアが`score_threshold`（カテゴリごとに別個に指定）を下回ったものは除外される
    - `sample_annotations`および`annotation_edits`テーブルの既存3Dバウンディングボックス（以後「3D GTバウンディングボックス」と表記）とカテゴリが一致し、かつIoUが`gt_match_dist`（カテゴリごとに別個に指定）を上回ったものは、既存アノテーションとみなして結果から除外される。
    - カテゴリグループが同じで中心間距離が`nms_dist`（カテゴリグループごとに別個に指定）以下のバウンディングボックスのうち、スコアが小さい方を結果から除外（circle NMS）
- 過去の3D Detの結果は専用テーブル（`autoann_3d_detections`）を作ってデータベースに保持しておく。このテーブルには正式保存だけでなく下書きとして保存することも可能

#### パラメータ

|パラメータ名|概要|右ペインでの表示有無|デフォルト値|
|---|---|---|---|
|agent|3D object detectionに使用するエージェント名|あり|jidohubからダウンロードし、「AI Model」画面で設定|
|score_threshold|推論結果から除外されるスコアの閾値（カテゴリごとに設定）|あり（ここで指定できるのは全カテゴリ共通の倍率`score_threshold_ratio`のみ。カテゴリごとのデフォルト値は「AI Model」画面で設定）|1.0|
|re-classification|カテゴリ再判定に使用するエージェント名|あり|jidohubからダウンロードし、「AI Model」画面で設定|
|gt_match_dist|3D GTバウンディングボックス（後述）との距離閾値。中心間距離がこの閾値以下なら既存アノテーションとみなして推論結果から除外される（カテゴリごとに設定）|あり（ここで指定できるのは全カテゴリ共通の倍率`gt_match_dist_ratio`のみ。カテゴリごとのデフォルト値は「AI Model」画面で設定）|1.0|
|nms_dist|Circle NMS処理において同一カテゴリグループのBBoxを重複除外する距離閾値（カテゴリグループごとに設定。ここでいうカテゴリグループは[公式実装のtasks](https://github.com/tianweiy/CenterPoint/blob/master/configs/nusc/voxelnet/nusc_centerpoint_voxelnet_0075voxel_dcn_flip.py?utm_source=chatgpt.com)に相当）|あり|「AI Model」画面で設定。カテゴリとカテゴリグループのマッピングも「AI Model」画面で実施|

#### 推論前モードのUI

- `autoann_3d_detections`テーブルに正式保存された当該シーンの過去の3D Detの結果が存在すれば、中央ペインのカメラ画像・LIDAR_TOP・3D VIEWに緑色のバウンディングボックスで表示し、上にカテゴリ名をテキスト表示する。同様の3D Detの結果を左ペインにリスト表示する（カテゴリ名とスコアを表示）
- `sample_annotations`および`annotation_edits`テーブルの既存3Dバウンディングボックス（「3D GTバウンディングボックス」）を、確定済みの自動アノテーション不可オブジェクトとみなして青色で表示
- 左ペインのSensorフィルタ、Sampleスライダを変更すると、変更したセンサ・サンプルに紐づくバウンディングボックス（緑色の過去3D Det＋青色の3D GT）が表示される
- 中央ペインのバウンディングボックスまたは左ペインのリストをクリックすると、選択されたバウンディングボックスが黄色でハイライトされ（相互ハイライト）、選択されたのが緑色バウンディングボックス（`autoann_3d_detections`テーブルのレコード、すなわちGTではない）の場合のみ右ペインのSelected BBoxの「Edit BBox」ボタンと「Delete BBox」ボタンが有効化される
- 「Edit BBox」ボタンを押すと、LIDAR_TOP上でのみ当該バウンディングボックスのマウスでの並進移動、サイズ変更、回転を実施できる（通常アノテーションにおけるLIDAR_TOPでの編集UIと同じ）ようになり、またcategoryプルダウンによるカテゴリ名変更も有効化される。また「Edit BBox」ボタンと「DeleteBBox」ボタンが「Save」と「Cancel」ボタンに変わる。「Save」ボタンを押すとバウンディングボックスとカテゴリ名の編集結果が`autoann_3d_detections`テーブルに反映され、「Cancel」ボタンを押すとEdit BBoxボタンを押す前の状態に戻る
- 「Delete BBox」ボタンをクリックすると”Delete this bbox? This cannot be undone in this session”という警告を表示して「OK」と「Cancel」をダイアログ表示し、「OK」をクリックするとオレンジ色のバウンディングボックスを削除する
- 「Add BBox」ボタンを押すとオレンジ色バウンディングボックスが追加表示され、「Edit BBox」ボタン押下時と同様にLIDAR TOP上でのマウスでの並進移動、サイズ変更、回転、およびプルダウンによるカテゴリ名変更が有効化される。また「Add BBox」ボタンが「Save」と「Cancel」ボタンに変わる。「Save」ボタンを押すと”Add the bbox?”という警告を表示して「OK」と「Cancel」をダイアログ表示し、「OK」をクリックするとバウンディングボックスとカテゴリ名の編集結果が`autoann_3d_detections`テーブルに追加され、「Cancel」ボタンを押すとAdd BBoxボタンを押す前の状態に戻る
- 「Try in Frame」ボタンを押すと現在表示されているサンプルのみに対して推論を実施し、結果を中央ペインに表示する（この結果はあくまでお試し結果可視化用なので、保存されることは想定しておらず、Sampleフィルタを変更すると結果が破棄される。ただしSensorフィルタを変更した場合は結果が維持され、変更後のカメラ画像上に結果を表示する）
- 「Inference」ボタンを押すと全カメラ・全対象サンプル（sample_intervalごと）・全カテゴリグループに対して推論を実施し、進捗をプログレスバー表示する。完了したら推論後モードに遷移する
    - 推論で検出したバウンディングボックスのうち2D GTバウンディングボックスとのIoUが閾値を超えたものは推論結果から削除される

#### 推論後モードのUI

- 推論前モードから「Infer BBoxes」ボタンで遷移した場合は推論で検出されたバウンディングボックスが、3D Detタブ遷移直後に`autoann_3d_detections`に下書きが保存されていて遷移した場合は`autoann_3d_detections`テーブルの下書きバウンディンボックスがオレンジ色で表示される
- 3D GTバウンディングボックスは推論前モードと同様に青色で表示される
- Sensorフィルタ、Sampleスライダを変更すると、変更したセンサ・サンプルに紐づくバウンディングボックス（オレンジ色の今回推論結果＋青色の2D GT）が表示される
- オレンジ色のバウンディングボックスはLIDAR TOP上でのみマウスで並進移動、サイズ変更、回転を実施できる（推論前モードのEdit BBoxボタン押下時と同じUIだが移動が直ちに反映される）
- オレンジ色のバウンディングボックスをクリックすると黄色でハイライトされ、右ペインの「Category」プルダウン（変更可能、変更すると直ちに反映される）と「Delete BBox」ボタンが有効化される。「Delete BBox」ボタンをクリックすると”Delete this bbox? This cannot be undone in this session”という警告を表示して「Confirm Delete」と「Cancel」をダイアログ表示し、「Confirm Delete」をクリックするとオレンジ色のバウンディングボックスを削除する
- 「Add BBox」ボタンを押すとオレンジ色バウンディングボックスが追加され、LIDAR TOP上でのマウスでの並進移動、サイズ変更、回転、およびプルダウンによるカテゴリ名変更が有効化され、移動やカテゴリ変更が直ちに反映される
- 「Save As Draft」ボタンを押すと、現在の全てのオレンジ色バウンディングボックスを`autoann_3d_detections`テーブルに下書きフラグをつけて保存。基本的にはドラフトは1バージョンのみ保持（複数バージョン保持は行わない）
- 「Discard Draft」ボタンを押すと”Delete the previous Draft? This cannot be undone”と警告を表示して「Confirm Delete」と「Cancel」をダイアログ表示し、「Confirm Delete」をクリックすると`autoann_3d_detections`テーブルの当該シーンの下書きフラグ付きレコードを削除する
- 「Redo Inference」ボタンを押すと推論をやり直し、新たな推論結果がオレンジ色のバウンディングボックスとして表示される。`autoann_3d_detections`テーブルの当該シーンの下書きフラグ付きレコードは維持される
- 「Finalize BBoxes」ボタンを押すと現状のオレンジ色バウンディングボックスの内容が`autoann_3d_detections`テーブルに下書きフラグなしで正式保存され、`autoann_3d_detections`テーブルの当該シーンの下書きフラグ付きレコードは削除される。そしてTrackingタブに遷移する。当該シーンの過去の正式保存レコードを削除するかは応相談。

### Trackingタブ

## パイプライン2：Instance Seg / Tracking / Depth & Box Fit

- Instacne Seg：2D Instance Semgentationで、カテゴリ判定付きのインスタンスマスクとバウンディングボックスを全キーフレーム全カメラに対して検出する
- Tracking：Tracking手法を用いて、Instacne Segで検出したバウンディングボックスにtracking_idを付与する
- Depth & Box Fit：Depth推定モデルで深度推定を行なったのち、Instance Segmentationで検出された各キーフレームの各インスタンスマスク範囲内のDepth推定点群またはLiDAR点群（あるいはその両方）から、3Dバウンディングボックス位置を推定する

## パイプライン3：2D Det / Instance-Tracking / Depth & Box Fit

3つのタブからなり、それぞれ以下の処理を実施する

- 2D Det：2D object detectionで、カテゴリ判定付きのバウンディングボックスを一定キーフレーム（サンプル）間隔で全カメラに対して検出する
- Instance-Tracking：2D Detで検出したバウンディングボックスをプロンプト入力したトラッキング機能付きInstance Segmentation（SAM2等）で、tracking_id付きのインスタンスマスクを取得する
- Depth & Box Fit：Depth推定モデルで深度推定を行なったのち、Instance-Trackingで検出された各キーフレームの各インスタンスマスク範囲内のDepth推定点群またはLiDAR点群（あるいはその両方）から、3Dバウンディングボックス位置を推定する

### 動作条件

- 「AI Model」画面で、パイプライン3の設定が適切に完了している
- GPU環境が使用でき、VRAM要件を満たしている

### 2D Detタブ

2D object detection（基本的にはGrounding DINO等のOpen vocabulary 2D object detectionを想定）モデルを用いて、以下のようにカテゴリ判定付きのバウンディングボックスを検出する。

- 「推論前モード」と「推論後モード」の2種類のモードを持つ。推論前モードで「Inference」ボタンを押すと推論後モードに遷移する。また2D Detタブ遷移時に`autoann_2d_detections`に当該シーンの下書きが保存されていれば推論後モードに自動遷移する
- 推論は以下の`OBJECT_DETECTION_2D`タスク（2D物体検出）を行なったのち、バウンディングボックスで切り出した全画像を`IMAGE_CLASSIFICATION_2D`タスク（画像分類）で再分類してカテゴリを付け直す。フロントエンドから呼び出してバックエンドでこの推論を実施して結果を返すための適切なエンドポイントを実装する
    - `OBJECT_DETECTION_2D`タスクはjidohubの[OBJECT_DETECTION_2D]()タスク向けエージェントで実施され、入力は[ImageSample]()型、出力は[Detection2DOutput]()型となる
    - `IMAGE_CLASSIFICATION_2D`タスクはjidohubの[IMAGE_CLASSIFICATION_2D]()タスク向けエージェントで実施され、入力は[ImageSample]()型、出力は[Classification2DOutput]()型となる
- 推論は、以下の単位で実施される。推論回数は`((num_frames-2) // frame_interval + 2) * num_category_group * num_cameras`となる
    - frame：全てのキーフレーム（サンプル）で推論を実施するわけではなく、`frame_interval`パラメータで指定したキーフレーム間隔ごとに推論を実施する。最後のキーフレームは必ず推論される。
    - category group：全カテゴリを一括推論するわけでなく、似たカテゴリ同士を集めたカテゴリグループ（例：`bicycle`と`motorcycle`カテゴリは`two_wheeler`というグループにまとめる）ごとに推論を実施する。各カテゴリとカテゴリグループのマッピングは「AI Models」画面で事前に指定しておく
    - camera：全カメラに対して推論を個別に実施する
- 推論で検出されたバウンディングボックスのうち、以下の条件を満たすものは除外される（推論を再実行せずに閾値を変更した「Redo Inference」を実現するため、バックエンド側ではより低い閾値でのフィルタリングを実施し、除外処理の多くはフロントエンドで完結させる。フロント側で完結させるには処理が重すぎる場合、バックエンド側でキャッシュを持つ設計も検討）
    - 推論で検出したされたバウンディングボックスのうち、スコアが`score_threshold`（カテゴリグループごとに別個に指定）を下回ったものは除外される
    - 推論で検出されたバウンディングボックスのうち、`sample_annotations`および`annotation_edits`テーブルの既存3Dバウンディングボックスを2D変換したもの（以後「2D GTバウンディングボックス」と表記）とカテゴリが一致し、かつIoUが`gt_match_iou`を上回ったものは、既存アノテーションとみなして結果から除外される。2D GTバウンディングボックスの計算タイミングは応相談
    - カテゴリが同じでIoUが`nms_same_class_iou`（カテゴリごとに別個に指定）以上のバウンディングボックスのうち、スコアが小さい方を結果から除外（same class NMS）
    - カテゴリが異なっていてIoUが`nms_cross_class_iou`以上のバウンディングボックスのうち、スコアが小さい方を結果から除外（cross class NMS）
- 過去の2D Detの結果は専用テーブル（`autoann_2d_detections`）を作ってデータベースに保持しておく。このテーブルには正式保存だけでなく下書きとして保存することも可能

#### パラメータ

|パラメータ名|概要|右ペインでの表示有無|デフォルト値|
|---|---|---|---|
|agent|2D object detectionに使用するエージェント名|あり|jidohubからダウンロードし、「AI Model」画面で設定|
|sample_interval|推論を実施するキーフレームの間隔|あり|4（「AI Model」画面でも設定可能）|
|score_threshold|推論結果から除外されるスコアの閾値（カテゴリグループごとに設定）|あり|「AI Model」画面で設定|
|re_classification_agent|再分類に使用するエージェント名（SigLIP2等）|あり|jidohubからダウンロードし、「AI Model」画面で設定|
|gt_match_iou|2D GTバウンディングボックス（後述）とのIoU閾値。この閾値を超えると既存アノテーションとみなして推論結果から除外される|あり|0.8（「AI Model」画面でも設定可能）|
|nms_same_class_iou|NMS処理において同一カテゴリのBBoxを重複除外する閾値（カテゴリごとに設定）|あり（ここで指定できるのは全カテゴリ共通の倍率`nms_same_class_iou_ratio`のみ。カテゴリごとのデフォルト値は「AI Model」画面で設定）|1.0|
|nms_cross_class_iou|NMS処理において別カテゴリのBBoxを重複除外する閾値|あり|0.85（「AI Model」画面でも設定可能）|

#### 推論前モードのUI

- `autoann_2d_detections`テーブルに正式保存された過去の2D Detの結果が存在すれば、中央ペインのカメラ画像に緑色のバウンディングボックスで表示し、上にカテゴリ名をテキスト表示する。同様の2D Detの結果を左ペインにリスト表示する（カテゴリ名とスコアを表示）
- `sample_annotations`および`annotation_edits`テーブルの既存3Dバウンディングボックスを2D変換したもの（以後「2D GTバウンディングボックス」と表記）を、確定済みの自動アノテーション不可オブジェクトとみなして青色で表示
- 左ペインのSensorフィルタ、Sampleスライダを変更すると、変更したセンサ・サンプルに紐づくバウンディングボックス（緑色の過去2D Det＋青色の2D GT）が表示される
- 中央ペインのバウンディングボックスまたは左ペインのリストをクリックすると、選択されたバウンディングボックスが黄色でハイライトされ（相互ハイライト）、選択されたのが緑色バウンディングボックス（`autoann_2d_detections`テーブルのレコード、すなわちGTではない）の場合のみ右ペインのSelected BBoxの「Edit BBox」ボタンと「Delete BBox」ボタンが有効化される
- 「Edit BBox」ボタンを押すと、当該バウンディングボックスのマウスでの並進移動とサイズ変更を実施できる（通常アノテーションにおけるLIDAR_TOPでの編集UIから回転と方向矢印を抜いたイメージ）ようになり、またcategoryプルダウンによるカテゴリ名変更も有効化される。また「Edit BBox」ボタンと「DeleteBBox」ボタンが「Save」と「Cancel」ボタンに変わる。「Save」ボタンを押すとバウンディングボックスとカテゴリ名の編集結果が`autoann_2d_detections`テーブルに反映され、「Cancel」ボタンを押すとEdit BBoxボタンを押す前の状態に戻る
- 「Delete BBox」ボタンをクリックすると”Delete this bbox? This cannot be undone in this session”という警告を表示して「OK」と「Cancel」をダイアログ表示し、「OK」をクリックするとオレンジ色のバウンディングボックスを削除する
- 「Add BBox」ボタンを押すとオレンジ色バウンディングボックスが追加表示され、「Edit BBox」ボタン押下時と同様にマウスでの並進移動とサイズ変更、プルダウンによるカテゴリ名変更が有効化される。また「Add BBox」ボタンが「Save」と「Cancel」ボタンに変わる。「Save」ボタンを押すと”Add the bbox?”という警告を表示して「OK」と「Cancel」をダイアログ表示し、「OK」をクリックするとバウンディングボックスとカテゴリ名の編集結果が`autoann_2d_detections`テーブルに追加され、「Cancel」ボタンを押すとAdd BBoxボタンを押す前の状態に戻る
- 「Try in Frame」ボタンを押すと現在表示されているサンプルの全カメラ画像に対して推論を実施し、結果を中央ペインに表示する（この結果はあくまでお試し結果可視化用なので、保存されることは想定しておらず、Sampleフィルタを変更すると結果が破棄される。ただしSensorフィルタを変更した場合は結果が維持され、変更後のカメラ画像上に結果を表示する）
- 「Inference」ボタンを押すと全カメラ・全対象サンプル（sample_intervalごと）・全カテゴリグループに対して推論を実施し、進捗をプログレスバー表示する。完了したら推論後モードに遷移する
    - 推論で検出したバウンディングボックスのうち2D GTバウンディングボックスとのIoUが閾値を超えたものは推論結果から削除される

#### 推論後モードのUI

- 推論前モードから「Inference」ボタンで遷移した場合は推論で検出されたバウンディングボックスが、2D Detタブ遷移直後に`autoann_2d_detections`テーブルに下書きが保存されていて遷移した場合は`autoann_2d_detections`テーブルの下書きバウンディンボックスがオレンジ色で表示される
- 2D GTバウンディングボックスは推論前モードと同様に青色で表示される
- 左ペインのSampleスライダは推論をしたサンプルのみ選択できるようにする（sample_interval間隔で選択できる）。Sensorフィルタ、Sampleスライダを変更すると、変更したセンサ・サンプルに紐づくバウンディングボックス（オレンジ色の今回推論結果＋青色の2D GT）が表示される
- オレンジ色のバウンディングボックスはマウスで並進移動とサイズ変更を実施できる（推論前モードのEdit BBoxボタン押下時と同じUIだが移動が直ちに反映される）
- オレンジ色のバウンディングボックスをクリックすると黄色でハイライトされ、右ペインの「Category」プルダウン（変更可能、変更すると直ちに反映される）と「Delete BBox」ボタンが有効化される。「Delete BBox」ボタンをクリックすると”Delete this bbox? This cannot be undone in this session”という警告を表示して「Confirm Delete」と「Cancel」をダイアログ表示し、「Confirm Delete」をクリックするとオレンジ色のバウンディングボックスを削除する
- 「Add BBox」ボタンを押すとオレンジ色バウンディングボックスが追加され、マウスでの並進移動とサイズ変更、プルダウンによるカテゴリ名変更が有効化され、移動やカテゴリ変更が直ちに反映される
- 「Save As Draft」ボタンを押すと、現在の全てのオレンジ色バウンディングボックスを`autoann_2d_detections`テーブルに下書きフラグをつけて保存。基本的にはドラフトは1バージョンのみ保持（複数バージョン保持は行わない）
- 「Discard Draft」ボタンを押すと”Delete the previous Draft? This cannot be undone”と警告を表示して「Confirm Delete」と「Cancel」をダイアログ表示し、「Confirm Delete」をクリックすると`autoann_2d_detections`テーブルの当該シーンの下書きフラグ付きレコードを削除する
- 「Redo Inference」ボタンを押すと推論をやり直し、新たな推論結果がオレンジ色のバウンディングボックスとして表示される。`autoann_2d_detections`テーブルの当該シーンの下書きフラグ付きレコードは維持される
- 「Finalize BBoxes」ボタンを押すと現状のオレンジ色バウンディングボックスの内容が`autoann_2d_detections`テーブルに下書きフラグなしで正式保存され、`autoann_2d_detections`テーブルの当該シーンの下書きフラグ付きレコードは削除される。そしてInstance-Trackingタブに遷移する。当該シーンの過去の正式保存レコードを削除するかは応相談。

### Instance-Trackingタブ

- Tracking機能付きのInstance segmentation（SAM2等）で、2D Detのバウンディングボックスをプロンプト入力して推論し、マスクとトラッキング結果を得る。基本的には全てのサンプルのバウンディングボックスを起点として推論実施（重複が発生するので後で削除）
- open_vocab_2d_detectionsテーブルのバウンディングボックスを、薄いオレンジで表示する
- 過去のInstance-Trackingの結果は専用テーブル（open_vocab_2d_detections）を作ってデータベースに保持しておく

#### 推論前モードのUI

- Pointプロンプト追加・削除後、当該フレームのみでの推論プレビューを直ちに表示

#### 推論後モードのUI

- Pointプロンプト追加・削除後の再推論は、変化があったtrackletのみ実施

#### パラメータ

### Depth＆Box Fitタブ

- 「LiDAR Combined」と「CAMERA Only」の2種類のモードを持つ。
- LiDAR Combinedモードでは

## パイプライン4：Open-vocab Instance-Tracking / Depth＆Box Fit

3つのタブからなり、それぞれ以下の処理を実施する

- 2D Det：2D object detectionで、カテゴリ判定付きのバウンディングボックスを一定キーフレーム（サンプル）間隔で全カメラに対して検出する
- Instance-Tracking：2D Detで検出したバウンディングボックスをプロンプト入力したトラッキング機能付きInstance Segmentation（SAM2等）で、tracking_id付きのインスタンスマスクを取得する
- Depth & Box Fit：Depth推定モデルで深度推定を行なったのち、Instance-Trackingで検出された各キーフレームの各インスタンスマスク範囲内のDepth推定点群またはLiDAR点群（あるいはその両方）から、3Dバウンディングボックス位置を推定する

### 動作条件

- 「AI Model」画面で、パイプライン3の設定が適切に完了している
- GPU環境が使用でき、VRAM要件を満たしている

### 2D Detタブ




- 元からAnnotationsテーブルに入っていたバウンディングボックスとの重複を以下のように防ぐ
    - モード1：Annotationテーブルの3Dバウンディングボックス（「青色バウンディングボックス」と表記）を青色で表示し、
    - モード2〜3：Annotationテーブルの3Dバウンディングボックスを2D変換したもの（「2D青色バウンディングボックス」と表記）を青色で表示し、Open-vocab 2D Detで検出したバウンディングボックスのうち2D青色バウンディングボックスとのIoUが閾値を超えたものを削除（2D変換した青色バウンディングボックスは以降の処理でも使用するため、データベースに保持しておく。どのテーブルに保持するか（Open-vocab 2D Detと同じテーブルで良いかも）や、どのタイミングで2D変換を実施するかが要検討）
    - モード4：2D青色バウンディングボックスを青色で表示する。後ほどTrackingで2D青色バウンディングボックスとAI検出バウンディングボックスを紐付けるが、バウンディングボックスの削除は実施しない。
- モード3では、Open-vocab 2D Detで検出したバウンディングボックス同士がInstance-Trackingで重複しうるので、重複を防ぐ仕組みが必要。マスク外接矩形のIoUで重複判定して、重複時は最も大きく写っているバウンディングボックスのみを残し、残りはOpen-vocab 2D Detの結果から削除する（この判定には青色バウンディングボックスは使用しない）
- Trackingした結果、Detectionで検出されたバウンディングボックスがAnnotationテーブルに元から入っていたアノテーション（青色バウンディングボックス）と同じインスタンスとみなされることがありうるので、この場合は以下のように青色バウンディンボックスのインスタンスを優先して使用
    - モード1ではTracking対象のバウンディングボックスは3D Detの結果＋青色バウンディングボックスとする。推論の結果いずれかのフレームで青色バウンディングボックスが含まれるインスタンスは、青色バウンディングボックスの元々のインスタンス（instance_token）を使用する
    - モード2ではTracking対象のバウンディングボックスはOpen-vocab 2D Detの結果＋2D青色バウンディングボックスとする。推論の結果いずれかのフレームで青色バウンディングボックスとのIoUが閾値以上となったインスタンスは、青色バウンディングボックスの元々のインスタンス（instance_token）を使用する
    - モード3ではInstance-Tracking対象のバウンディングボックスはOpen-vocab 2D Detの結果（前述の重複削除処理後）のみとする。いずれかのフレームで2D青色バウンディングボックスと外接矩形のIoUが閾値以上となったインスタンスは、青色バウンディングボックスの元々のインスタンス（instance_token）を使用する
    - モード4では、Open-vocab Instance-Trackingで検出したインスタンスのうち、いずれかのフレームで2D青色バウンディングボックスと外接矩形のIoUが閾値以上となった場合、青色バウンディングボックスの元々のインスタンス（instance_token）を使用する
- モード2、3でTrackingの結果途中のフレームでBounding Boxが抜けている場合、この途中フレームに対して切り出し画像でOpen-vocab 2D Detを再実施し、予測位置にバウンディングボックスが見つかった場合はこのバウンディングボックスもOpen-vocab 2D Detの検出結果に加える
- Depthは以下のように分岐処理
