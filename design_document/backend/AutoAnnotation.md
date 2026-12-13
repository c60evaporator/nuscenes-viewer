# 3D物体検出の自動アノテーション

教師なしで3D bounding boxとクラスラベルを高精度で推定するパイプラインを構築する

## パイプライン一覧

以下の3種類のパイプラインから選択する

|パイプライン|メリット|デメリット|
|---|---|---|
|3D Det / Tracking|パイプラインがダイレクトでシンプル|3D Detectionモデルの学習が必要|
|2D Det / Instance-Tracking / Depth＆Box Fit|学習不要<br>人力修正がしやすい|パイプラインが複雑で個々のモジュールのミスが積算される|
|Instance-Tracking / Depth＆Box Fit|学習不要<br>パイプラインも比較的シンプル|人力修正が困難<br>テキストプロンプトへの依存性が高い|

## 処理フロー概要

### パイプライン1. 3D Det / Tracking

```mermaid
flowchart TD
    input_images((Multi frame<br>Surround camera images))
    lidars((Multi frame<br>Lidar pointcloud))
    %% 3d object detection
    subgraph 3d_det_sub["3D Object Detectionタブ"]
        loop_frames@{ shape: notch-pent, label: "for each frame" }
        sample((Sample))
        3d_det[3D Object Detection<br>（OBJECT_DETECTION_3D<br>エージェント）]
        3d_det_output((Detection3DOutput))
        loop_frames_end[end for]
        manual_3dbox_fix@{ shape: trap-t, label: "Manual 3d bbox fix" }
        loop_frames --> sample
        sample --> 3d_det
        3d_det --> 3d_det_output
        3d_det_output --> loop_frames_end
        loop_frames_end --> manual_3dbox_fix
    end
    style 3d_det_sub fill:#efe
    input_images --> loop_frames
    lidars --> loop_frames

    %% 3d tracking
    subgraph 3d_tracking_sub["Trackingタブ"]
        3d_tracking_input((Tracking3DInput))
        3d_tracking[3D Tracking<br>OBJECT_TRACKING_3D<br>エージェント）]
        3d_tracking_output((Detection3DSequence))
        manual_3dbox_fix --> 3d_tracking_input
        3d_tracking_input --> 3d_tracking
        3d_tracking --> 3d_tracking_output
    end
    style 3d_tracking_sub fill:#efe

    final_3d_bboxes((Final 3D Bboxes))
    3d_tracking_output --> final_3d_bboxes

    classDef Agent fill:#f36c21,color:#fff,stroke:#333;
    classDef Process fill:#6495ed,color:#fff,stroke:#333;
    classDef Manual fill:#b33,color:#fff,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class 3d_det,3d_tracking Agent;
    class input_images,lidars,sample,3d_det_output,3d_tracking_input,3d_tracking_output,final_3d_bboxes Data;
    class manual_3dbox_fix Manual
```

### パイプライン2. 2D Det / Instance-Tracking / Depth＆Box Fit

```mermaid
flowchart TD
    input_images((Multi frame<br>Surround camera images))
    lidars((Multi frame<br>Lidar pointcloud))
    %% 2d object detection
    subgraph 2d_det_sub["Detection2Dタブ"]
        loop_frames@{ shape: notch-pent, label: "for every N frames" }
        images((Surround<br>camera images))
        loop_cameras@{ shape: notch-pent, label: "for each camera" }
        image_sample((ImageSample))
        2d_det[2D Object Detection<br>（OBJECT_DETECTION_2D<br>エージェント）]
        2d_det_output((Detection2DOutput))
        loop_boxes@{ shape: notch-pent, label: "for each bbox" }
        cropped_image_sample((cropped ImageSample))
        classification[Image Classification<br>（IMAGE_CLASSIFICATION_2D<br>エージェント）]
        loop_boxes_end[end for]
        ios_box_merge[IoS box merge<br>（IoSによる内包に近いボックス同士の結合）]
        no_box_in_cam{No box in cam？}
        whole_image_cls[Whole-Image classification<br>（画像全体でのSigLIP2判定）]
        loop_cameras_end[end for]
        loop_frames_end[end for]
        manual_box_fix@{ shape: trap-t, label: "Manual box fix" }
        2d_det_result((list of<br>Detection2DOutput))
        loop_frames --> images
        images --> loop_cameras
        loop_cameras --> image_sample
        image_sample --> 2d_det
        2d_det --> 2d_det_output
        2d_det_output --> loop_boxes
        loop_boxes --> cropped_image_sample
        cropped_image_sample --> classification
        classification --> loop_boxes_end
        loop_boxes_end --> ios_box_merge
        ios_box_merge --> no_box_in_cam
        no_box_in_cam --> |yes| whole_image_cls
        whole_image_cls --> loop_cameras_end
        no_box_in_cam --> |no| loop_cameras_end
        loop_cameras_end --> loop_frames_end
        loop_frames_end --> manual_box_fix
        manual_box_fix --> 2d_det_result
    end
    style 2d_det_sub fill:#efe
    input_images --> loop_frames

    %% instance-tracking
    subgraph instance_tracking_sub["Instance Trackingタブ"]
        loop_cameras2@{ shape: notch-pent, label: "for each camera" }
        loop_frames2@{ shape: notch-pent, label: "for every N frames" }
        instance_tracking_input((list of ImageSample))
        instance_tracking_forward[Forward Instance Seg Tracking<br>INSTANCE_SEGMENTATION_TRACKING_2D<br>エージェント）]
        instance_tracking_backward[Backward Instance Seg Tracking<br>INSTANCE_SEGMENTATION_TRACKING_2D<br>エージェント）]
        instance_tracking_output((list of<br>InstanceSegmentation2DSequence))
        tracklet_matching[Tracklet Matching<br/>（時空間IoUマッチングによるtrack_id引き継ぎ）]
        loop_frames_end2[end for]
        miss_detection_merge[Miss Detection Track Merge<br/>（Mask IoUマッチングによるtrack_id引き継ぎ）]
        loop_cameras_end2[end for]
        manual_point_prompts@{ shape: trap-t, label: "Manual point prompts" }
        multi_frame_instance_masks((Multi frame<br>instance masks))
        loop_cameras2 --> loop_frames2
        loop_frames2 --> instance_tracking_input
        instance_tracking_input --> instance_tracking_forward
        instance_tracking_input --> instance_tracking_backward
        2d_det_result -->|prompt| instance_tracking_forward
        2d_det_result -->|prompt| instance_tracking_backward
        instance_tracking_forward --> instance_tracking_output
        instance_tracking_backward --> instance_tracking_output
        instance_tracking_output --> tracklet_matching
        tracklet_matching --> loop_frames_end2
        loop_frames_end2 --> miss_detection_merge
        miss_detection_merge --> loop_cameras_end2
        loop_cameras_end2 --> manual_point_prompts
        manual_point_prompts --> multi_frame_instance_masks
    end
    style instance_tracking_sub fill:#efe
    input_images --> loop_cameras2

    %% Depth & Box Fit
    subgraph depth_box_fit_sub["Depth Boxfittingタブ"]
        loop_cameras3@{ shape: notch-pent, label: "for each camera" }
        use_pose_conditioned{Use<br>Pose Cond.？}
        loop_frames3@{ shape: notch-pent, label: "for each frame window" }
        depth_est_pose_cond["Depth Estimation<br>（Pose Conditioned）"]
        loop_frames_end3[end for]
        loop_frames4@{ shape: notch-pent, label: "for each frame" }
        depth_est["Depth Estimation<br>（単眼）"]
        loop_frames_end4[end for]
        loop_cameras_end3[end for]
        multi_depth_images((Multi frame<br>depth images))
        loop_frames5@{ shape: notch-pent, label: "for each frame" }
        pseudo_lidar["Pseudo LiDAR"]
        sky_removal["Sky removal"]
        depth_pointcloud((depth pointcloud))
        loop_cameras3 --> use_pose_conditioned
        use_pose_conditioned --> |yes| loop_frames3
        use_pose_conditioned --> |no| loop_frames4
        loop_frames3 --> depth_est_pose_cond
        depth_est_pose_cond --> loop_frames_end3
        loop_frames4 --> depth_est
        depth_est --> loop_frames_end4
        loop_frames_end4 --> loop_cameras_end3
        loop_frames_end3 --> loop_cameras_end3
        loop_cameras_end3 --> multi_depth_images
        multi_depth_images --> loop_frames5
        loop_frames5 --> pseudo_lidar
        pseudo_lidar --> sky_removal
        sky_removal --> depth_pointcloud
        depth_pointcloud --> loop_mask

        loop_frames6@{ shape: notch-pent, label: "for each frame" }
        ground_removal["Ground removal"]
        merge_sweeps["Merge sweeps"]
        close_removal["Remove close points"]
        lidar_pointcloud((LiDAR pointcloud))
        loop_frames6 --> ground_removal
        ground_removal --> merge_sweeps
        merge_sweeps --> close_removal
        close_removal --> lidar_pointcloud
        lidar_pointcloud --> loop_mask

        loop_frames7@{ shape: notch-pent, label: "for each frame" }
        mask_morphology["Mask morphology"]
        instance_masks((Instance masks))
        loop_mask@{ shape: notch-pent, label: "for each mask" }
        loop_frames7 --> mask_morphology
        mask_morphology --> instance_masks
        instance_masks --> loop_mask

        depth_to_mask[Project depth pointcloud to mask<br/>（Depth点群をマスク投影）]
        depth_outlier_removal[Depth pointcloud outlier remove<br/>（ROR外れ値除去）]
        depth_dbscan[Depth DBSCAN（最大クラスタ抽出）]
        depth_lshape_filter[Depth L-shape Filter（L字平面自車側外れ値除去）]
        depth_distance_filter[Depth Distance Filter（ラベル規定サイズ外外れ値除去）]
        inst_depth_pointcloud((Instance<br>depth pointcloud))
        loop_mask --> depth_to_mask
        depth_to_mask --> depth_outlier_removal
        depth_outlier_removal --> depth_dbscan
        depth_dbscan --> depth_lshape_filter
        depth_lshape_filter --> depth_distance_filter
        depth_distance_filter --> inst_depth_pointcloud

        lidar_to_mask[Project depth pointcloud to mask<br/>（LiDAR点群をマスク投影）]
        lidar_outlier_removal[LiDAR outlier remove<br/>（ROR外れ値除去）]
        lidar_dbscan[LiDAR DBSCAN（最大クラスタ抽出）]
        lidar_lshape_filter[LiDAR L-shape Filter（L字平面自車側外れ値除去）]
        lidar_distance_filter[LiDAR Distance Filter（ラベル規定サイズ外外れ値除去）]
        inst_lidar_pointcloud((Instance<br>LiDAR pointcloud))
        loop_mask --> lidar_to_mask
        lidar_to_mask --> lidar_outlier_removal
        lidar_outlier_removal --> lidar_dbscan
        lidar_dbscan --> lidar_lshape_filter
        lidar_lshape_filter --> lidar_distance_filter
        lidar_distance_filter --> inst_lidar_pointcloud

        num_lidar_lower_threshold{Num LiDAR points<br>>= lower threshold}
        num_lidar_higher_threshold{Num LiDAR points<br>> higher threshold}
        use_lider_only["Use LiDAR<br>pointcloud only"]
        correct_depth_by_lidar["Correct depth pointcloud by LiDAR"]
        lidar_depth_merge["Merge LiDAR and depth pointcloud"]
        use_depth_only["Use depth<br>pointcloud only"]
        loop_frames_end5[end for]
        inst_pointcloud((Pointcloud per mask<br>（track_id）))
        hull_inter_cam_inst_merge[Hull Based Inter-cam Instance Merge<br/>（凸包重なり率で別カメラ同一インスタンス結合）]
        hull_merged_pointcloud((Merged Instance pointcloud<br>（hull_merged_track_id）))
        inst_lidar_pointcloud --> num_lidar_lower_threshold
        num_lidar_lower_threshold -->|yes| num_lidar_higher_threshold
        num_lidar_higher_threshold --> |no| correct_depth_by_lidar
        num_lidar_higher_threshold --> |yes| use_lider_only
        inst_depth_pointcloud --> correct_depth_by_lidar
        correct_depth_by_lidar --> lidar_depth_merge
        num_lidar_lower_threshold -->|no| use_depth_only
        inst_depth_pointcloud --> use_depth_only
        use_lider_only --> loop_frames_end5
        lidar_depth_merge --> loop_frames_end5
        use_depth_only --> loop_frames_end5
        loop_frames_end5 --> inst_pointcloud
        inst_pointcloud --> hull_inter_cam_inst_merge
        hull_inter_cam_inst_merge --> hull_merged_pointcloud

        loop_hull_merged_track@{ shape: notch-pent, label: "for each hull_merged_track" }
        num_points_boxfit_threshold{Num hull_merged_track points<br>>= Min Points to fit Box}
        box_fitting[Box fitting<br/>（convex_hull_moaで点群に3Dバウンディングボックスをフィッティング）]
        bottom_est[Bottom Estimation<br/>（ボックス底面推定）]
        top_est[Top Estimation<br/>（分位点からボックス高さ推定）]
        orientation_estimation[Orientation Estimation<br/>（物体方向推定）]
        loop_hull_merged_track_end[end for]
        loop_frames_end6[end for]
        local_corrected_boxes((Local Corrected Boxes<br>（hull_merged_track_id）))
        hull_merged_pointcloud --> loop_hull_merged_track
        loop_hull_merged_track --> num_points_boxfit_threshold
        num_points_boxfit_threshold -->|yes| box_fitting
        box_fitting --> orientation_estimation
        orientation_estimation --> bottom_est
        bottom_est --> top_est
        top_est --> loop_hull_merged_track_end
        num_points_boxfit_threshold -->|no| not_fit_box
        not_fit_box --> loop_hull_merged_track_end
        loop_hull_merged_track_end --> loop_frames_end6
        loop_frames_end6 --> local_corrected_boxes

        loop_hull_merged_track2@{ shape: notch-pent, label: "for each hull_merged_track" }
        orientation_correction[Orientation Correction<br/>（トラックの全フレーム考慮方向補正）]
        loop_hull_merged_track_end2[end for]
        box_based_intercam_merge[Box Based Inter-cam Merge<br/>（ボックス規定長と方向で別カメラ同一インスタンス結合）]
        box_merged_boxes((Box Merged Boxes<br>（box_merged_track_id）))
        local_corrected_boxes --> loop_hull_merged_track2
        loop_hull_merged_track2 --> orientation_correction
        orientation_correction --> loop_hull_merged_track_end2
        loop_hull_merged_track_end2 --> box_based_intercam_merge
        box_based_intercam_merge --> box_merged_boxes

        loop_box_merged_track@{ shape: notch-pent, label: "for each hull_merged_track" }
        height_estimation[Height Estimation<br/>（トラックの全フレーム考慮ボックス高さ補正）]
        width_estimation[Width Estimation<br/>（トラックの全フレーム考慮ボックス幅補正）]
        length_estimation[Length Estimation<br/>（トラックの全フレーム考慮ボックス長さ補正）]
        loop_box_merged_track_end[end for]
        box_merged_boxes --> loop_box_merged_track
        loop_box_merged_track --> height_estimation
        height_estimation --> width_estimation
        width_estimation --> length_estimation
        length_estimation --> loop_box_merged_track_end

        track_smoother[Track Smoother<br/>（インスタンスの動作予測に基づくボックス中心位置の補正）]
        global_boxes((Global Boxes<br>（global_track_id）))
        loop_global_track@{ shape: notch-pent, label: "for each global_track" }
        global_height_estimation[Global Height Estimation<br/>（トラックの全フレーム考慮ボックス高さ補正）]
        global_width_estimation[Global Width Estimation<br/>（トラックの全フレーム考慮ボックス幅補正）]
        global_length_estimation[Global Length Estimation<br/>（トラックの全フレーム考慮ボックス長さ補正）]
        loop_global_track_end[end for]
        loop_box_merged_track_end --> track_smoother
        track_smoother --> global_boxes
        global_boxes --> loop_global_track
        loop_global_track --> global_height_estimation
        global_height_estimation --> global_width_estimation
        global_width_estimation --> global_length_estimation
        global_length_estimation --> loop_global_track_end

        3d_bbox_prop((3D bounding<br>box proposal))
        manual_3dbox_fix@{ shape: trap-t, label: "Manual 3d bbox fix" }
        loop_global_track_end --> 3d_bbox_prop
        3d_bbox_prop --> manual_3dbox_fix
    end
    input_images --> loop_cameras3
    lidars --> loop_frames6
    multi_frame_instance_masks --> loop_frames7

    final_3d_bboxes((Final 3D Bboxes))
    manual_3dbox_fix --> final_3d_bboxes

    style depth_box_fit_sub fill:#efe

    classDef Agent fill:#f58220,color:#fff,stroke:#333;
    classDef Process fill:#6495ed,color:#fff,stroke:#333;
    classDef Manual fill:#b33,color:#fff,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class 2d_det,classification,whole_image_cls,instance_tracking_forward,instance_tracking_backward,depth_est_pose_cond,depth_est,orientation_estimation Agent;
    class input_images,lidars,images,image_sample,2d_det_output,cropped_image_sample,2d_det_result,instance_tracking_input,instance_tracking_output,multi_frame_instance_masks,instance_masks,multi_depth_images,depth_pointcloud,lidar_pointcloud,inst_depth_pointcloud,inst_lidar_pointcloud,inst_pointcloud,hull_merged_pointcloud,local_corrected_boxes,box_merged_boxes,global_boxes,3d_bbox_prop,final_3d_bboxes Data;
    class ios_box_merge,tracklet_matching,miss_detection_merge,mask_cam_merge,mask_morphology,pseudo_lidar,sky_removal,depth_to_mask,ground_removal,merge_sweeps,close_removal,lidar_to_mask,depth_outlier_removal,depth_dbscan,depth_lshape_filter,depth_distance_filter,lidar_outlier_removal,lidar_dbscan,lidar_lshape_filter,lidar_distance_filter,correct_depth_by_lidar,use_lider_only,lidar_depth_merge,use_depth_only,hull_inter_cam_inst_merge,box_fitting,bottom_est,top_est,orientation_correction,box_based_intercam_merge,height_estimation,width_estimation,length_estimation,global_height_estimation,track_smoother,global_width_estimation,global_length_estimation Process
    class manual_box_fix,manual_point_prompts,manual_3dbox_fix Manual
```

## 入力データの形式前提

### 各パイプラインのエージェントごとの入出力dataclass

各パイプラインの全てのAIモデルはjidohubのエージェントを使用する。jidohubのエージェントでは入出力のデータ形式がdataclassで固定されているため、そのデータ形式や座標系をここに記載する

#### パイプライン1. 3D Det / Tracking

|エージェントのTask名|概要|入力dataclass|出力dataclass|
|---|---|---|---|
|`OBJECT_DETECTION_3D`|3D物体検出|`jidohub.core.schemas.Sample`|`jidohub.core.schemas.Detection3DOutput`|
|`OBJECT_TRACKING_3D`|3Dトラッキング|`jidohub.core.schemas.Tracking3DInput`|`jidohub.core.schemas.Detection3DSequence`|

#### パイプライン2. 2D Det / Instance-Tracking / Depth＆Box Fit

|エージェントのTask名|概要|入力dataclass|出力dataclass|
|---|---|---|---|
|`OBJECT_DETECTION_2D`|2D物体検出|`jidohub.core.schemas.ImageSample`|`jidohub.core.schemas.Detection2DOutput`|
|`IMAGE_CLASSIFICATION_2D`|画像分類|`jidohub.core.schemas.ImageSample`|`jidohub.core.schemas.Classification2DOutput`|
|`INSTANCE_SEGMENTATION_TRACKING_2D`|トラッキング機能付きインスタンスセグメンテーション|`jidohub.core.schemas.ImageSample`|`jidohub.core.schemas.InstanceSegmentation2DSequence`|
|`DEPTH_ESTIMATION`|単眼深度推定|`jidohub.core.schemas.ImageSample`|`jidohub.core.schemas.DepthOutput`|
|`MULTI_VIEW_RECONSTRUCTION`|複数視点画像 → 3D 再構成|`jidohub.core.schemas.ImageSample`|`jidohub.core.schemas.ReconstructionOutput`|

### 各dataclassの詳細

#### `jidohub.core.schemas.Sample`

スキーマ定義

```python
@dataclass
class Sample:
    """センサ入力の標準コンテナ。データセット非依存。

    すべての Agent の入力型。1 タイムスタンプ分のセンサ観測と自車状態を保持する。
    時系列を必要とするモデルのために、過去フレームを ``history`` に持てる。

    Attributes:
        timestamp: 取得時刻。**UNIX epoch のマイクロ秒 ``int``**（nuScenes 準拠）。
            秒や float にしないこと。
        ego_to_global: shape ``(4, 4)``、``np.float64``。
            ego 座標系 → global（マップ）座標系の同次変換。逆向きではない。
        cameras: チャンネル名 → :class:`CameraFrame`。キーは ``CameraFrame.channel`` と一致させる。
        lidar: 主 LiDAR のスイープ。存在しない構成では ``None``。
        radars: チャンネル名 → :class:`RadarSweep`。
        ego_state: 自車の運動状態。取得できない場合は ``None``。
        command: 高レベル走行指令。プランナ系モデルが要求する。
        history: 過去フレームのリスト。**時刻の昇順**（末尾が直近の過去）で並べる。
            ``history`` の各要素はさらに ``history`` を持たない（1 段のみ）。
        sample_id: データセット内での一意識別子（nuScenes の sample_token 等）。
        scene_id: 所属シーンの識別子。
        metadata: データセット固有の付加情報。**標準スキーマで表現できるものを
            ここに入れない**（メタデータへの逃避は互換性を壊す）。
    """

    timestamp: int
    ego_to_global: np.ndarray
    cameras: dict[str, CameraFrame] = field(default_factory=dict)
    lidar: LidarSweep | None = None
    radars: dict[str, RadarSweep] = field(default_factory=dict)
    ego_state: EgoState | None = None
    command: DrivingCommand | None = None
    history: list["Sample"] = field(default_factory=list)
    sample_id: str | None = None
    scene_id: str | None = None
    metadata: dict = field(default_factory=dict)
```

- `timestamp`、`ego_to_global`が必須フィールドのため、DBから適切に取得・計算して渡す必要がある
- パイプラインごとに、以下のデータを格納する必要がある
    - パイプライン1の`OBJECT_DETECTION_3D`：カメラのみのモデル（BEVFormer等）、LiDARのみのモデル（CenterPoint等）、両方利用するモデル（BEVFusion等）の3パターンがあるので、それぞれ以下のデータを格納して渡す
        - カメラのみのモデル：`cameras`フィールドに全カメラ画像をdict形式で格納
        - LiDARのみのモデル：`lidar`フィールドにLiDAR点群を格納（キーフレームのLIDAR_TOP座標系。後述のように非キーフレームも含めた複数sweepを結合して渡す）
        - 両方利用するモデル：`cameras`フィールドに全カメラ画像をdict形式で格納、`lidar`フィールドにLiDAR点群を複数sweep結合して格納

#### `jidohub.core.schemas.ImageSample`



### 座標系

#### LiDAR点群

- LiDAR点群はバックエンド側で`sample_data`テーブルの`filename`フィールドに記載されたパスに従い、`.pcd.bin`形式のファイルから読み込まれる
- アノテーションの基本単位はキーフレームとなるが、LiDAR点群はキーフレーム1sweepだけを利用するのではなく、前のキーフレーム以降の非キーフレームも含めてEgo-poseで補正して結合して利用する（デフォルトのnuScenesデータセットの場合10sweep分が結合される）
- LiDAR点群は、キーフレームのLIDAR_TOPの座標系でエージェントに渡される（jidohub-coreの`Sample`型の`lidar`フィールドがLiDAR自身の座標系で保持することを規約としているため。また現状の`/api/v1/datasets/{dataset_id}/sensor-data/{token}/pointcloud`エンドポイントもこの座標系で点群を返しており、座標系が統一されていて扱いやすい）



#### 重量高性能アーキテクチャ（All instance mode）

```mermaid
flowchart TD
    input_image((Surround<br>Camera Images))
    lidar((Lidar pointcloud<br>（あれば）))
    %% Zero-shot 2D instance segmentation
    subgraph instance_seg["A. Zero-shot 2D instance segmentation"]
        ZeroShotInst[Zero-shot 2D instance segmentation tracking<br/>（SAM3 tracking等）]
        MaskMerge[Mask instance merge<br/>（別カメラ同一マスク結合）]
        instance_mask((Multi frame<br>instance masks))
        ImageCrop[Image crop]
        cropped_image((Multi frame<br>cropped image))
        ZeroShotInst --> MaskMerge
        MaskMerge --> instance_mask
        instance_mask --> ImageCrop
        ImageCrop --> cropped_image
    end
    input_image -->|全画像複数フレーム一括処理| ZeroShotInst
    input_image --> ImageCrop
    style instance_seg fill:#efe

    subgraph zeroshot_cls["B. Zero-shot classification"]
        ZeroShotTopK[Zero-shot classification top-K<br/>（SigLIP2等）]
        ClsConfidence{High confidence?}
        Rerank[Video VLM Re-ranking<br/>（Qwen-VL等）]
        class_label((Class<br>Label))
        cropped_image --> ZeroShotTopK
        ZeroShotTopK --> ClsConfidence
        ClsConfidence -->|yes| class_label
        ClsConfidence -->|no| Rerank
        Rerank --> class_label
    end
    style zeroshot_cls fill:#efe

    subgraph 3d_bbox_gen["C. 3D bounding box generation"]
        LidarToMask[Project LiDAR to mask<br/>（点群をマスクに投影）]
        GroundRemoval["Ground Removal"]
        NumPoints{Num points<br>> threshold}
        PointClustering["Point Clustering"]
        OrientedBoxFitting["Oriented Box Fitting"]
        3d_bbox_prop((3D bounding<br>box proposal))
        LidarToMask --> GroundRemoval
        GroundRemoval --> NumPoints
        NumPoints -->|yes| PointClustering
        PointClustering --> OrientedBoxFitting
        OrientedBoxFitting --> 3d_bbox_prop

        MVS["Multi-view stereo<br/>（VGGT等）"]
        PointMap["PointMap transform"]
        PointTrack["PointTrack matching"]
        NumPoints -->|no| MVS
        MVS --> PointMap
        PointMap --> PointTrack
        PointTrack --> OrientedBoxFitting
    end
    instance_mask --> LidarToMask
    lidar --> LidarToMask
    input_image --> PointcloudEst
    style 3d_bbox_gen fill:#efe

    classDef Model fill:#ff4500,color:#fff,stroke:#333;
    classDef Hardcode fill:#6495ed,color:#fff,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class ZeroShotInst,ZeroShotTopK,Rerank,MVS Model;
    class MaskMerge,ImageCrop,LidarToMask,GroundRemoval,PointClustering,OrientedBoxFitting,PseudoLidar,PointMap,PointTrack Hardcode;
    class input_image,lidar,instance_mask,cropped_image,class_label,3d_bbox_prop Data;
```
