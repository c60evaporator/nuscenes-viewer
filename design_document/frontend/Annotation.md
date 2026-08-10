# アノテーション機能

アノテーション機能の仕様をこちらに記載。nuScenes本体（トラッキング用オブジェクト）とMap expansion（2D HDマップ）2種類のアノテーションが存在

1. Annotation画面：nuScenes本体のバウンディングボックスアノテーションの編集・追加
2. Sample&Map画面：Map expansionアノテーションの編集・追加（ポリゴン、ライン、信号機）

の2種類のアノテーションを編集・追加する画面

## 1. Annotation画面（nuScenes本体のアノテーション）

### Annotation画面のレイアウト

以下の3ペインで役割分担

- 左ペイン：表示・追加・編集対象のアノテーション（Scene, Sample, Instance）を選択
- 中央ペイン：GUIによるアノテーション表示と編集
- 右ペイン：アノテーションの情報表示およびボタン・テキストボックス・プルダウンによる編集

#### 左ペイン

- 上部にScene、Sample, Instance, Sensorフィルタを配置。以下のように動作
  - Sceneフィルタ
    - Sceneフィルタを変更すると、Scene選択が変更される
    - デフォルトでは名前順で最初のSceneが選択されている
  - Sampleフィルタ
    - Sampleフィルタを変更すると、Sample選択が変更される
    - Instance画面から「Annotations」ボタンで遷移した場合、このフィルタは常に無効化されている（"All"で固定）
    - Sample画面から「Annotations」ボタンで遷移した場合、このフィルタはSample画面で選択されていたSampleに固定される
    - デフォルトでは"All"が選択されている（何も選択されていないことに相当）
  - Instanceフィルタ
    - Instanceフィルタを変更すると、Instance選択が変更される（ただし、このフィルタは常に固定されているので手動で変更することはない）
    - Instance画面から「Annotations」ボタンで遷移した場合のみ、このフィルタは有効化される（それ以外の場合"All"で固定）
    - Instance画面から「Annotations」ボタンで遷移した場合、このフィルタはInstance画面で選択されていたInstanceに固定される
  - Sensorフィルタ
    - Sensorフィルタを変更すると、中央ペイン左上のカメラ画像が選択したセンサーのものに変更される
    - SensorフィルタはSampleが選択されている場合（Sampleフィルタ選択時、またはInstance固定モードでSampleリスト選択時）のみ有効化され、どちらも選択されていない場合は無効化
    - アノテーション選択が変更されたとき（中央ペインのバウンディングボックス、Sample固定モード時のInstanceリスト、Instance固定モード時のSampleリストいずれかをクリックしたときが該当）、自動で最も映りの良いカメラが選ばれ、Sensorフィルタの選択がこれに変更され、中央ペイン左上のカメラ画像もこれに従い変更される
    - アノテーションの編集・削除モード時にはSensorフィルタは手動操作不可となり、バウンディングボックスの位置に応じて最も映りの良いカメラにSensorフィルタおよび中央ペイン左上のカメラ画像が自動更新される
    - Sampleフィルタが選択されており、アノテーションが選択されていない場合、CAM_FRONTがデフォルト選択される
- 中央部にSampleまたはInstanceリストを配置。以下の情報が表示される
  - Instance画面から「Annotations」ボタンで遷移した場合、選択されているInstanceに含まれるアノテーションのSample一覧がリスト表示される
  - それ以外の場合、「Sample」フィルタで選択したSampleに含まれるアノテーションのInstance一覧がリスト表示される
  - リストを選択すると、当該アノテーションが選択される。選択に応じて右ペインのアノテーション情報や、左ペイン下部の「Edit BBox」ボタンの対象が更新される
- 下部にアノテーションの編集・追加・削除モードに遷移するボタンを配置。詳細は後述
  - デフォルト状態では「Edit BBox」「Delete BBox」「Add BBox」ボタンを配置。
  - Instance画面から「Annotations」ボタンで遷移した場合、「Add BBox」ボタンが「Add BBox to prev」「Add BBox to next」「Skip and Add BBox to prev」「Skip and Add BBox to next」ボタンに変わることもある。

#### 中央ペイン

- 4分割され、左上にカメラ画像、右上にLIDAR_TOP（BEV形式のLiDAR点群表示）、右下にEGO POSE、右下に3D VIEW（Three.jsによるLiDAR点群表示）
- EGO POSE以外のセンサデータは、上にアノテーション位置を表すバウンディングボックスを重ねて表示
- バウンディングボックスをクリックすると、当該アノテーションが選択される。選択に応じて右ペインのアノテーション情報や、左ペイン下部の「Edit BBox」ボタンの対象が更新される
- 左上のカメラ画像の表示対象カメラは左ペインのSensorフィルタの選択に応じて変わる
- 右下の3D VIEWには"Default"、"Front"、"Side"ボタンがあり、それぞれ以下のように視点が変更される
  - Defaultボタン：斜め上後方から見たデフォルト視点
  - Frontボタン：アノテーション編集・追加モード時のみ有効。対象バウンディングボックス前方から見た視点
  - Sideボタン：アノテーション編集・追加モード時のみ有効。対象バウンディングボックス左側面から見た視点

#### 左ペイン

- 上部にBounding box ctrl、中央にアノテーションのメタデータ表示、下部に編集結果反映ボタンを設置
- Bounding box ctrl：アノテーション編集・追加モード時のみ有効化。アノテーションの位置・方向・サイズを変更するボタン群
  - 回転ボタン：左回転と右回転ボタン（計2個）
  - 並進ボタン：上下左右それぞれのボタン（計4個）
  - サイズボタン：W,L,Hの拡大・縮小ボタン（計6個）
- アノテーションのメタデータ表示：アノテーションの各種情報を表示する
  - translation：アノテーションの位置（x,y,z）。アノテーション編集・追加モード時は数値を変更してEnterを押すと位置を変更できる
  - size：アノテーションのサイズ（W,L,H）。アノテーション編集・追加モード時は数値を変更してEnterを押すとサイズを変更できる
  - rotation：アノテーションの方向オイラー角（yaw,pitch,roll）。アノテーション編集・追加モード時は数値を変更してEnterを押すと方向を変更できる
  - sample：当該アノテーションのSample（タイムスタンプで表示）
  - instance：当該アノテーションのinstance。アノテーション追加モード時はプルダウンで変更できる（選択可能なinstacneは後述）
  - cateogory：当該アノテーションのcategory。アノテーション追加モード時はプルダウンで変更できる（categoryテーブルに登録されたカテゴリが選択可能）
  - token：当該アノテーションのtoken
  - prev：当該アノテーションのprev（同一インスタンスの前のアノテーションのtoken）
  - next：当該アノテーションのnext（同一インスタンスの後のアノテーションのtoken）
  - lidar_pts：当該アノテーションのバウンディングボックス内に含まれるLiDAR点群数（動的に計算される）
  - radar_pts：当該アノテーションのバウンディングボックス内に含まれるRADAR点群数（動的に計算される）
- 編集結果反映ボタン：アノテーション編集・追加モード時のみ有効化。Save BBoxボタンとCancel Editボタンからなる
  - Save BBox：アノテーション編集結果を確定してDBに保存する
  - Cancel Edit：アノテーション編集結果を破棄してキャンセルする

### アノテーション編集モード、追加モード
#### アノテーション編集モード、追加モードへの遷移ボタン
Annotation画面の左ペインの最下部に、編集モード、追加モードに遷移するための以下の2つのボタンを設置

- 「Edit BBox」：現在選択されているバウンディングボックスアノテーションの**編集モード**に入る
- 「Add BBox」：新規バウンディングボックスアノテーションの**追加モード**に入る

以下のルールで有効・無効を切り替え

- Instanceフィルタ、Sampleフィルタどちらも「すべて」の場合
  - 「Add BBox」「Edit BBox」どちらも無効
- Sampleフィルタ適用時（Instanceフィルタは「すべて」）
  - バウンディングボックスを選択していない場合：「Add BBox」ボタンのみ有効
  - バウンディングボックスを選択している場合：「Add BBox」「Edit BBox」両方有効
- Instanceフィルタ適用時（Sampleフィルタは「すべて」）
  - Sampleを選択していない場合：「Add BBox」「Edit BBox」どちらも無効
  - Sampleを選択している場合：「Edit BBox」ボタンは有効。「Add BBox」は以下の場合を除き無効化
    - Instance内の最初のSampleを選択しており、かつScene内にそれよりも前のSampleが存在する場合：「Add BBox」ボタンの表示名を「Add BBox to prev」に変えて有効化
    - Instance内の最後のSampleを選択しており、かつScene内にそれよりも後のSampleが存在する場合：「Add BBox」ボタンの表示名を「Add BBox to next」に変えて有効化

#### 編集モード、追加モードへの遷移ボタンを押したときの挙動

- 「Edit BBox」を押したとき
  - 選択しているBBoxの色をオレンジに変え、アノテーション編集モードに入る
- 「Add BBox」を押したとき
  - 新たなオレンジ色のBBoxをEgo-pose位置に出現させ（バックエンド側に追加はしない）、アノテーション追加モードに入る。バウンディングボックスを選択していた場合、その選択はキャンセルされる。
  - 「Add BBox to prev」の場合、選択Sampleの直前のSampleのEGO POSE、カメラ画像、LIDAR_TOPをバウンディングボックスと共に中央ペインに表示
  - 「Add BBox to next」の場合、選択Sampleの直後のSampleのEGO POSE、カメラ画像、LIDAR_TOPをバウンディングボックスと共に中央ペインに表示

編集モード・追加モードは以下の方法で抜けられる

- Save BBox：編集した情報をバックエンドに登録して編集・追加モードを抜ける
- Cancel Edit：編集した情報をバックエンドに登録せずに編集・追加モードを抜ける
- 画面上側のタブ切り替え：Cancel Editと同じ効果

編集・追加中は"Cancel Edit"ボタンと画面上側のタブ切り替え以外で操作がキャンセルされないよう、以下の処理を無効化する

- 左側ペインのScene、Sample, Instanceフィルタ、Instace、Sampleリストの選択
- 中央ペインのカメラ画像上バウンディングボックスのクリックによる選択（ただし、該当バウンディングボックスのみ後述のCVAT形式編集が可能）
- 中央ペインのLiDAR_TOP画像上バウンディングボックスのクリックによる選択

##### 欠番を飛び越えたアノテーションの追加機能

上記の仕組みだけだと、遮蔽等でインスタンスが欠番となったフレーム（Sample）を飛び越えてアノテーションを登録することができない。よって以下のような「Add BBox to prev」と「Add BBox to next」を起点として欠番を飛び越えたアノテーションを追加する機能を実装する。

- Instanceフィルタ時のみ有効（Sampleフィルタ時は欠番フレーム飛び越えアノテーションは不要）
- 「Add BBox to next」ボタンで編集中、Scene内の最後のSampleでなければ「Skip and Add BBox to next」ボタンを有効化し、これを押すと次のSampleに遷移し、そのSampleとInstanceを選択した状態でのBBox編集モードに移る
  - 「Skip and Add BBox to next」ボタンで編集中、Scene内の最後のSampleでなければ「Skip and Add BBox to next」ボタンを同様に有効化し、押したら次のSampleに遷移する
  - 「Skip and Add BBox to next」ボタンで編集中、Save BBoxを押したしたときにPOSTされるprevは最初に「Add BBox to next」ボタンを押したときのSampleのアノテーションとなるよう適切にtokenを保持しておく
  - POSTした際に、prevに相当するsample_annotationのレコードのnextが追加したレコードのtokenとなるようバックエンド側で適切に更新する
- 同様に「Add BBox to prev」ボタンで編集中、Scene内の最初のSampleでなければ「Skip and Add BBox to prev」ボタンを有効化し、これを押すと前のSampleに遷移し、そのSampleとInstanceを選択した状態でのBBox編集モードに移る
  - 「Skip and Add BBox to prev」ボタンで編集中、Scene内の最初のSampleでなければ「Skip and Add BBox to prev」ボタンを同様に有効化し、押したら前のSampleに遷移する
  - 「Skip and Add BBox to prev」ボタンで編集中、Save BBoxを押したしたときにPOSTされるnextは最初に「Add BBox to prev」ボタンを押したときのSampleのアノテーションとなるよう適切にtokenを保持しておく
  - POSTした際に、nextに相当するsample_annotationのレコードのprevが追加したレコードのtokenとなるようバックエンド側で適切に更新する

##### 追加モード時のバウンディングボックス位置・方向・サイズのデフォルト値

追加（Add BBox）モード時のバウンディングボックスのtranslation、size、rotation入力を効率化するため、以下のルールに従いtranslation、size、rotationのデフォルト値を決める。

- 同一Instanceのアノテーションがある場合（Instanceフィルタ適用時、またはSampleフィルタ適用時に右ペインInstanceドロップダウンで既存Insatance選択時）：今回アノテーションを追加するSampleのタイムスタンプを$t_0$とし、以下の優先度に従いtranslation、size、rotationのデフォルト値を決定
  - 優先度1（線形内挿補完）：選択中Sampleより前に1個以上、かつ後ろに1個以上のアノテーションがある場合：選択中Sampleよりも前の最も近いSampleにおけるtranslation,size,rotationをベクトルで表したものとタイムスタンプを$\boldsymbol{t}_1,\boldsymbol{s}_1,\boldsymbol{r}_1,T_1$、選択中Sampleよりも後ろの最も近いSampleにおけるベクトルとタイムスタンプを$\boldsymbol{t}_2,\boldsymbol{s}_2,\boldsymbol{r}_2,T_2$としたとき、translationのデフォルト値を$\boldsymbol{t}_1+(\boldsymbol{t}_2-\boldsymbol{t}_1)*\frac{T_0-T_1}{T_2-T_1}$とする。sizeとrotationのデフォルト値は$∣T_0−T_1​∣<∣T_0​−T_2​∣$なら$\boldsymbol{s}_1,\boldsymbol{r}_1$​、そうでなければ$\boldsymbol{s}_2,\boldsymbol{r}_2$とする（近い方を採用するという意図）
  - 優先度2（線形外挿補完）：選択中Sampleよりも前のSampleのアノテーションが2個以上ある場合：選択中Sampleよりも前の最も近いSampleにおけるtranslation,size,rotationをベクトルで表したものとタイムスタンプを$\boldsymbol{t}_1,\boldsymbol{s}_1,\boldsymbol{r}_1,T_1$、もう一つ前のsampleのベクトルとタイムスタンプを$\boldsymbol{t}_2,\boldsymbol{s}_2,\boldsymbol{r}_2,T_2$とし、優先度1と同じ計算式でtranslationのデフォルト値を求め、sizeとrotationのデフォルト値を$\boldsymbol{s}_1,\boldsymbol{r}_1$とする
    - 時間ギャップが大きい場合の暴走リスクを防ぐため、$|T_0-T_1|$が`frontend/config/setting.yml`の`annotation.translation_extrapolation_max`を上回ったら線形外挿補完はせずtranslationのデフォルト値を$\boldsymbol{t}_1$とする（優先度3のケースでも同様）
  - 優先度3（線形外挿補完）：選択中Sampleよりも後のSampleのアノテーションが2個以上ある場合：選択中Sampleよりも後の最も近いSampleにおけるtranslation,size,rotationをベクトルで表したものとタイムスタンプを$\boldsymbol{t}_1,\boldsymbol{s}_1,\boldsymbol{r}_1,T_1$、もう一つ後のtranslation,size,rotationのベクトルとタイムスタンプを$\boldsymbol{t}_2,\boldsymbol{s}_2,\boldsymbol{r}_2,T_2$とし、優先度2と同じ計算式でデフォルト値を求める
  - 優先度4：選択中Sampleよりも前のSampleのアノテーションが1個ある場合：前のSampleのアノテーションのtranslation,size,rotationをデフォルト値として使用する
  - 優先度5：選択中Sampleよりも後のSampleのアノテーションが1個ある場合：後のSampleのアノテーションのtranslation,size,rotationをデフォルト値として使用する
- 同一Instanceのアノテーションがない場合
  - size：選択categoryと`frontend/config/setting.yml`の`annotation.default_bbox_sizes`に応じて決める（現状と同じ）
  - rotation：以下の式に基づき、egoのyawのみを抽出してz軸回転のクォータニオンを構成する
  - translation：x,yはegoから直進方向に見て`frontend/config/setting.yml`の`annotation.default_forward_distance`メートル前に設定。zは以下の地面高さ検出アルゴリズムで`(x,y)`に上で定めたx,yを指定して求めた値を用い、sizeを考慮して地面の高さとバウンディングボックスの底面の高さが一致するようにする

```
yaw = atan2(2(wz + xy), 1 - 2(y^2+ z^2))   # ego quaternion から yaw 抽出
rotation = [cos(yaw/2), 0, 0, sin(yaw/2)]
```

##### 地面高さ検出アルゴリズム

LiDAR点群の集中した高さ領域をヒストグラムで求めることで、指定したグローバル座標`x,y`における地面高さを推定する。`frontend/config/setting.yml`の`annotation.ground_height_detection`内のパラメータ`lower_margin`,`upper_margin`,`search_radii`,`bin_size`,`refine_half_width`,`min_points`,`max_deviation`を使用。

※センサー座標系とグローバル座標系には傾き（LiDAR取り付け回転＋egoのピッチ/ロール）があるため、z方向の変換にスカラー加算（`ground_z + sensor_height + ego_z`）を使うと、傾きに比例した誤差がtargetのegoからの距離に応じて増大する。よってz変換には必ずego pose（LIDAR_TOPのego_pose）とcalibrated sensorによる厳密な剛体変換（`globalToSensor`/`sensorToGlobal`）を使う。

1. 地面高さを求めたいグローバル座標`(x, y, ego_z)`（egoと同じ高さの地面点）をセンサー座標系に厳密変換し、そのx,yを`target_xy`、zを`prior_z`とする（ego直下では`prior_z ≈ -LiDAR取り付け高さ`。傾き補正済みのpriorとなる）
2. LIDAR_TOPのpointcloudのうち、zが`[prior_z - lower_margin, prior_z + upper_margin]`の範囲内の点だけを対象にする
3. `search_radii`に記載した半径を小さい順に走査し、以下の処理を実行して`min_points`, `max_deviation`の条件を満たしたらその時点での`ground_z_global`を地面高さとして返す（最大の半径でも条件を満たさなければ`ego_z`を返す）
  - 対照点群のヒストグラムをビンサイズ`bin_size`で作成
  - 最も高さが高いビンを選択
  - ビン中心±`refine_half_width`の点の中央値の範囲に入る点群を抽出
  - 抽出した点群数が`min_points`よりも少なければ今の半径での処理を打ち切り、次の半径に移る
  - 抽出した点群の中央値をとる
  - この中央値と`prior_z`との差分が`max_deviation`よりも大きければ今の半径での処理を打ち切り、次の半径に移る
  - センサー座標系の点`(target_xy, 中央値)`を厳密な剛体変換でグローバル座標系に変換し、そのz値を`ground_z_global`とする

#### 編集モード、追加モード中の操作

以下3通りの方法で、バウンディングボックスの位置や大きさ等を調整

- 右ペイン：translation, size, rotationや各種属性を直接編集する
- LIDAR_TOP画像：CVAT形式ベースのUI（後述）
- Three.js：UnityベースのUI（後述）

カメラ画像は表示専用とする（カメラ画像上でマウスクリックを用いたバウンディングボックス編集は行わない）

##### 右ペインによる操作

右ペインに、以下のようなアノテーション情報表示・編集用のコンポーネントを表示

- Bonding box ctrl（div）
  - 回転ボタン（ボタン）
    - 右回転（Ego-pose座標ではなくグローバル座標のz軸で上から見た時計回り回転）
    - 左回転（Ego-pose座標ではなくグローバル座標のz軸で上から見た反時計回り回転）
  - 並進ボタン（ボタン）
    - 上移動（LIDAR_TOP画像での上方向=Ego-pose座標系y正方向）
    - 下移動（LIDAR_TOP画像での下方向=Ego-pose座標系y負方向）
    - 左移動（LIDAR_TOP画像での左方向=Ego-pose座標系x負方向）
    - 右移動（LIDAR_TOP画像での右方向=Ego-pose座標系x正方向）
  - 拡大・縮小ボタン（ボタン）
    - W方向拡大（Ego-pose座標系y方向サイズ）
    - W方向拡縮小（Ego-pose座標系y方向サイズ）
    - L方向拡大（Ego-pose座標系x方向サイズ）
    - L方向拡縮小（Ego-pose座標系x方向サイズ）
    - H方向拡大（Ego-pose座標系z方向サイズ）
    - H方向拡縮小（Ego-pose座標系z方向サイズ）
- translation（テキストボックス）：選択したバウンディングボックス（SampleAnnotationテーブル）のtranslation
  - x
  - y
  - z
- size（テキストボックス）：選択したバウンディングボックスのsize
  - W
  - L
  - H
- rotation（テキストボックス）：選択したバウンディングボックスのrotation。元データはクオータニオンだが、オイラー角に変換して表示
  - yaw
  - pitch
  - roll
- visibility（プルダウンメニュー）：Visibilityテーブルのlevelのリストをプルダウン表示。デフォルト値は選択したバウンディングボックスのvisibility_tokenに基づく
- attributes（multiselect）：Attributeテーブルのnameのリストをmultiselect形式で表示。デフォルト値は選択したバウンディングボックスのattribute_tokensに基づく
- sample（プルダウンメニュー）：Sceneに含まれるSampleのリストをプルダウン表示。デフォルト値は選択したバウンディングボックスのsample_tokenに基づく
- instance（プルダウンメニュー）：Sceneに含まれるInstanceのリストに「new instance」を追加したものをプルダウン表示。デフォルト値は選択したバウンディングボックスのinstance_tokenに基づく。
- category（プルダウンメニュー）：Categoryテーブルのnameのリストをプルダウン表示。デフォルト値は選択したバウンディングボックスのinstance_tokenと、紐づいたInstandeのcategory_tokenに基づく
- token（テキスト表示のみ）：選択したバウンディングボックスのtokenを表示
- prev（テキスト表示のみ）：選択したバウンディングボックスのprevを表示
- next（テキスト表示のみ）：選択したバウンディングボックスのnextを表示
- num_lidar_pts（テキスト表示のみ）：選択したバウンディングボックスのnum_lidar_ptsを表示
- num_radar_pts（テキスト表示のみ）：選択したバウンディングボックスのnum_radar_ptsを表示
- Save BBox（ボタン）：上記で指定した条件でバウンディングボックスを登録

各コンポーネントは、以下の条件で有効、無効を制御

- 編集・追加モードでないとき：全コンポーネントの入力を無効化。バウンディングボックス選択時に表示のみ実施
- 編集モードのとき：
  - Bounding box ctrl内の全ボタンの操作を有効化
  - translation、size、rotationのテキストボックス入力を有効化
  - visibilityのプルダウン選択を有効化
  - sampleのプルダウン選択は無効化し、現在選択されているSampleで固定する
  - instanceのプルダウン選択は無効化し、現在選択されているInstanceで固定する
  - categoryのプルダウン選択は無効化し、instanceプルダウンで指定しているInstanceが所属するcategoryの値で固定
  - attributesのmultiselectを有効化
- 追加モードのとき：
  - 各ボタンの操作を有効化
  - translation、size、rotationのテキストボックス入力を有効化
  - visibilityのプルダウン選択を有効化
  - sampleのプルダウン選択は無効化し、以下の値で固定する
    - 左ペインでSampleフィルタを適用しているとき：左ペインで選択しているSampleフィルタの値で固定
    - 左ペインでInstanceフィルタを適用し、「Add BBox to prev」または「Add BBox to next」ボタンで遷移してきたとき：prev,nextで指定したSample（LIDAR_TOPに表示されているSample）の値で固定
  - instanceのプルダウン選択は以下のように場合分けする
    - 左ペインでSampleフィルタを適用しているとき：そのSampleに含まれず、かつ前後いずれかのSampleに含まれるInstanceすべて＋「new instance」のみ選択できるようにする（Sample内でのInstanceの重複を防ぐため）
    - 左ペインでInstanceフィルタを適用し、「Add BBox to prev」または「Add BBox to next」ボタンで遷移してきたとき：instanceのプルダウン選択は無効化し、左ペインで選択しているInstanceフィルタの値で固定
  - categoryのプルダウン選択は、instanceプルダウンで「new instance」を選択している場合のみ有効化。それ以外の場合は無効化し、instanceプルダウンで指定しているInstanceが所属するcategoryの値で固定
  - attributesのmultiselectを有効化

##### LIDAR_TOP画面上でのBBOXの編集（編集モード・追加モード共通）

- マウスホイール動作：LIDAR画像全体のズーム
- マウスのパン：LIDAR画像全体のパン
- バウンディングボックスの内部をクリック
- バウンディングボックス左クリック時：以下の操作を有効にする
  - キーボードの「G」キー：マウスを動かすとバウンディングボックスをXY平面上で動かすモードに
    - キーボードの「X」キー：バウンディングボックスが動く方向をX軸に制限
    - キーボードの「Y」キー：バウンディングボックスが動く方向をY軸に制限
  - キーボードの「R」キー：マウスを動かすとバウンディングボックスが回転するモードに（Z軸周りのみ回転）
  - キーボードの「S」キー：マウスを動かすとバウンディングボックスの大きさを変えるモードに
    - キーボードの「X」キー：バウンディングボックスの大きさ変更をX軸方向に制限
    - キーボードの「Y」キー：バウンディングボックスの大きさ変更をY軸方向に制限
  - 左クリック：バウンディングボックスの位置、大きさ、回転を確定（カメラ画像、のバウンディングボックス位置を更新）
  - 右クリック or 「Esc」キー：キャンセル
  - キーボードの「R」キーを押しながらマウスホイール動作：バウンディングボックスの回転
  - キーボードの「S」キーを押しながらマウスホイール動作：バウンディングボックスのスケール微調整
  - キーボードの「A」キーを押しながらマウスホイール動作：バウンディングボックスのアスペクト比変更

左クリックでバウンディングボックスの位置を確定するまで、他のビュー（カメラ画像）

##### Three.jsでのBBOXの編集

- マウスホイール動作：LIDAR画像全体のズーム
- マウスのパン：LIDAR画像全体のパン
- バウンディングボックス左クリック：Three.js編集モードに入る（Three.js編集モード中は右ペインおよびLIDAR_TOPの操作を無効に）
- バウンディングボックス左クリック時：以下の操作を有効にする
  - キーボードの「G」キー：マウスを動かすとバウンディングボックスをXY平面上で動かすモードに
    - キーボードの「X」キー：バウンディングボックスが動く方向をX軸に制限
    - キーボードの「Y」キー：バウンディングボックスが動く方向をY軸に制限
  - キーボードの「R」キー：マウスを動かすとバウンディングボックスが回転するモードに（Z軸周りのみ回転）
  - キーボードの「S」キー：マウスを動かすとバウンディングボックスの大きさを変えるモードに
    - キーボードの「X」キー：バウンディングボックスの大きさ変更をX軸方向に制限
    - キーボードの「Y」キー：バウンディングボックスの大きさ変更をY軸方向に制限
  - 左クリック：操作を確定してThree.js編集モードを抜ける（バウンディングボックス位置を更新し、カメラ画像やLIDAR_TOP上のバウンディングボックス表示も更新。バックエンド側はまだ更新しない）
  - 右クリック or 「Esc」キー：操作をキャンセルしてThree.js編集モードを抜ける
  - キーボードの「R」キーを押しながらマウスホイール動作：バウンディングボックスの回転
  - キーボードの「S」キーを押しながらマウスホイール動作：バウンディングボックスのスケール微調整
  - キーボードの「A」キーを押しながらマウスホイール動作：バウンディングボックスのアスペクト比変更

左クリックでバウンディングボックスの位置を確定するまで、他のビュー（カメラ画像）

#### 登録時のバリデーション

- 登録を受け付けないケース
  - sample_tokenと一致するsampleが存在しない
  - instance_tokenと一致するinstanceが存在しない
  - prevと一致するsample_annotationが存在しない（空欄の場合を除く）
  - prevが空欄だが、自身よりも前のsampleに同じinstanceのsample_annotationが存在する
  - nextと一致するsample_annotationが存在しない（空欄の場合を除く）
  - nextが空欄だが、自身よりも後のsampleに同じinstanceのsample_annotationが存在する
  - 

- 警告を出すケース
  - 同じinstanceでsampleが不連続な（間のサンプルが抜けている）場合

### アノテーション削除ボタン

アノテーションの削除は、左ペインの「Delete BBox」ボタンで実行
prev-nextの整合を保つため、Instanceフィルタ適用時のInstance内の最初か最後のサンプルのみ「Delete BBox」ボタンを有効化し、それ以外の場合は無効にする

### 設定ファイル
`frontend/config/settings.yml`に`annotation`項目を作りアノテーションに関係した設定を記述

#### editing_original_opacity
BBOXで選択できるカテゴリ（ラベル）と`default_size`（選択時にBBOXを妥当なサイズで生成する役割）、`color`を、以下のようにリスト指定できるようにする

```yaml
annotation:
  categories:
    - name: vehicle.car
      default_size: [1.8, 4.6, 1.5]   # width, length, height
      color: "#FF6B6B"
    - name: vehicle.truck
      default_size: [2.5, 8.0, 3.2]
      color: "#4ECDC4"
    - name: human.pedestrian.adult
      default_size: [0.6, 0.6, 1.7]
      color: "#FFE66D"
    - name: vehicle.bicycle
      default_size: [0.6, 1.8, 1.4]
      color: "#95E1D3"
```

カテゴリ名は **元データの `category` テーブルに存在すること** をバックエンドで検証する。settings.ymlにあってDBにない場合はAPI側で 400 を返す。逆にDBにあってymlにないカテゴリは「使えるが新規作成では選択肢に出ない」という扱い。

### API

アノテーション編集には以下のエンドポイントを使用

| Method | Path | 用途 |
|--------|------|------|
| PATCH | `/api/v1/datasets/{dataset_id}/annotations/{token}` | 部分更新 (translation/size/rotationのみ等) |
| POST | `/api/v1/datasets/{dataset_id}/annotations` | 新規BBox作成 (sample_token必須) |
| GET | `/api/v1/datasets/{dataset_id}/annotations/{token}/history` | 編集履歴取得 |

### DB

#### アノテーション保存用テーブル

元の`sample_annotation`テーブルは変更せず、編集・追加したアノテーションは以下の新規テーブル`annotation_edits`に保存する

| カラム | 型 | 説明 |
|---|---|---|
| `token` | UUID PK | 編集レコード固有ID |
| `original_token` | str FK | 元のsample_annotation.token (新規作成時はNULL) |
| `sample_token` | str FK | 所属するsample (新規作成時に必要) |
| `instance_token` | str FK | インスタンス (新規作成時はNULL or 新規instance生成) |
| `category_token` | str FK | カテゴリ (settings.ymlのカテゴリ名 → DBで解決) |
| `translation` | float[3] | x, y, z |
| `size` | float[3] | width, length, height |
| `rotation` | float[4] | quaternion (w, x, y, z) |
| `edit_type` | enum | `'modified'` / `'created'` / `'deleted'` |
| `version` | int | 楽観的ロック用 |
| `created_at` | timestamp | |
| `updated_at` | timestamp | |

#### 読み取り時の合成ロジック

Annotation関係のエンドポイント（`/api/v1/datasets/{dataset_id}/annotations`等）では、以下のように**元データ + 編集差分 をマージ**して返す

```
元の SampleAnnotation 一覧を取得
  ↓
annotation_edits に対応するレコードがあれば差分で上書き
  ↓
edit_type='deleted' のものは除外
  ↓
edit_type='created' のものを追加
  ↓
APIレスポンスとして返却
```

これにより、フロントエンドは「編集後の状態」だけを意識すればよく、可視化ロジックを大きく変えずに済む

## 2. カテゴリのsettings.yml管理

### ファイル配置

```
frontend/
├── config/
│   └── settings.yml      ← カテゴリリスト等
└── src/
    └── config/
        └── settings.ts   ← Vite buildtime読み込み
```

### バックエンドとの整合性



## 3. Undo/Redo (クライアント側のみ)

### Zustandストア構造
う
```typescript
interface EditStore {
  // 現在の編集中BBox状態
  workingAnnotations: Map<string, BBox>;

  // Undo/Redo履歴
  history: BBoxSnapshot[];
  historyIndex: number;

  // アクション
  applyEdit: (token: string, changes: Partial<BBox>) => void;
  undo: () => void;
  redo: () => void;
  commit: () => Promise<void>;  // サーバへ送信
}
```

### 履歴の単位

「Transformコントロール操作1回 = 1スナップショット」とするのが直感的です。`TransformControls` の `onMouseUp` (ドラッグ終了) でスナップショット記録。

### 上限と破棄

- 上限 50ステップ程度 (FIFO)
- セッション切替 (別sampleへ移動) 時はクリア、または「未保存の変更があります」警告


## 5. 注意点・落とし穴

**(1) `instance_token` の扱い**
新規BBoxを作成した場合、nuScenesの `instance` テーブルにレコードを追加すべきか、編集差分テーブル内で完結させるか決める必要があります。後者の方が「元データ非破壊」原則に忠実なので、`annotation_edits` 内に `synthetic_instance_token` を持たせて自己完結させるのを推奨します。

**(2) 楽観的ロックの粒度**
複数人で同じBBoxを同時編集する想定なら `version` チェック必須ですが、個人利用なら省略してもOKです。要件次第。

**(3) TransformControlsとOrbitControlsの干渉**
`TransformControls` 操作中は `OrbitControls` を無効化する必要があります (drei の TransformControls には `dragging-changed` イベントがあるのでそれで制御)。これは地味にハマりポイントです。

**(4) 座標系の確認**
nuScenesのBBoxは **エゴ車両座標系 vs グローバル座標系** のどちらで保存されているか確認してください。`TransformControls` で操作する座標とDBの座標を一致させる必要があります。元データは `sample_annotation.translation` がグローバル座標 (map座標系) のはずなので、可視化時にエゴ座標に変換しているなら、保存時に逆変換が必要です。


