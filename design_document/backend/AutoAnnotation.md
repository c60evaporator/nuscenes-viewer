# 3D物体検出の自動アノテーション

教師なしで3D bounding boxとクラスラベルを高精度で推定するパイプラインを構築する

## 処理フロー

以下3種類のタスクを解く基盤モデルベースのパイプラインを用いる

||タスク名|概要|
|---|---|---|
|A|Zero-shot 2D instance segmentation|カメラ画像から物体候補のマスクを得る|
|B|Zero-shot classification|物体候補周辺の切り出し画像からクラスラベルを当てる|
|C|3D bounding box generation|物体候補のマスクに3D bounding boxを割り当てる|

フローを図示すると、マルチカメラ画像（＋LiDARがあればLiDAR点群も）を入力として、以下のようにバウンディングボックスとクラスラベルのセットを得る

```mermaid
flowchart TD
    input_image((Surround<br>camera images))
    %% Zero-shot 2D instance segmentation
    instance_seg[A. Zero-shot 2D instance segmentation]
    instance_mask((Instance<br>mask))
    zeroshot_cls[B. Zero-shot classification]
    class_label((Class<br>label))
    lidar((Lidar pointcloud<br>（あれば）))
    3d_bbox_gen[C. 3D bounding box generation]
    3d_bbox_prop((3D bounding<br>box proposal))
    input_image --> instance_seg
    instance_seg --> instance_mask
    instance_mask --> zeroshot_cls
    input_image --> zeroshot_cls
    zeroshot_cls --> class_label
    instance_mask --> 3d_bbox_gen
    lidar --> 3d_bbox_gen
    input_image --> 3d_bbox_gen
    3d_bbox_gen --> 3d_bbox_prop

    classDef Model fill:#efe,color:#111,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class instance_seg,zeroshot_cls,3d_bbox_gen Model;
    class input_image,instance_mask,cropped_image,class_label,lidar,3d_bbox_prop Data;
```

入力データとしては以下の2パターンを想定

- 単一フレームのセンサデータ
- 複数フレームのセンサデータ（時系列を考慮）

### 単一フレームのセンサデータを入力するパターン

```mermaid
flowchart TD
    input_images((Surround<br>camera images))
    SelectCam[/"Select camera<br/>（人が選択）"\]
    input_image((Selected<br>camera image))
    lidar((Lidar pointcloud<br>（あれば）))
    input_images --> SelectCam
    SelectCam --> input_image
    %% Zero-shot 2D instance segmentation
    subgraph instance_seg["A. Zero-shot 2D instance segmentation"]
        ZeroShotDet2d[Zero-shot 2d object detection<br/>（Grounding DINO等）]
        SelectBbox[/"Select bbox<br/>（人がクリック）"\]
        BboxToMask[Bbox to instance mask<br/>（SAM2等）]
        MaskMerge[Mask instance merge<br/>（別カメラ同一インスタンス結合）]
        instance_mask((Instance<br>mask))
        ImageCrop[Image crop]
        cropped_image((Cropped<br>image))
        ZeroShotDet2d --> SelectBbox
        SelectBbox --> BboxToMask
        BboxToMask --> MaskMerge
        MaskMerge --> instance_mask
        instance_mask --> ImageCrop
        ImageCrop --> cropped_image
    end
    input_image --> ZeroShotDet2d
    input_image --> BboxToMask
    input_image --> ImageCrop
    style instance_seg fill:#efe

    subgraph zeroshot_cls["B. Zero-shot classification"]
        ZeroShotCls[Zero-shot classification<br/>（SigLIP2等）]
        class_label((Class<br>label))
        cropped_image --> ZeroShotCls
        ZeroShotCls --> class_label
    end
    style zeroshot_cls fill:#efe

    subgraph 3d_bbox_gen["C. 3D bounding box generation"]
        LidarToMask[Project LiDAR to mask<br/>（点群をマスクに投影）]
        GroundRemoval["Ground removal"]
        NumPoints{Num points<br>> threshold}
        PointClustering["Point clustering"]
        OrientedBoxFitting["Oriented box fitting"]
        3d_bbox_prop((3D bounding<br>box proposal))
        LidarToMask --> GroundRemoval
        GroundRemoval --> NumPoints
        NumPoints -->|yes| PointClustering
        PointClustering --> OrientedBoxFitting
        OrientedBoxFitting --> 3d_bbox_prop

        DepthEst["Metric depth estimation<br>（Depth Anything 3等）"]
        PseudoLidar["Pseudo LiDAR"]
        BoxFitting["Box fitting"]
        NumPoints -->|no| DepthEst
        DepthEst --> PseudoLidar
        PseudoLidar --> BoxFitting
        BoxFitting --> 3d_bbox_prop
    end
    instance_mask --> LidarToMask
    lidar --> LidarToMask
    cropped_image --> DepthEst
    style 3d_bbox_gen fill:#efe

    classDef Model fill:#ff4500,color:#fff,stroke:#333;
    classDef Hardcode fill:#6495ed,color:#fff,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class ZeroShotDet2d,BboxToMask,ZeroShotCls,DepthEst Model;
    class MaskMerge,ImageCrop,LidarToMask,GroundRemoval,PointClustering,OrientedBoxFitting,PseudoLidar,BoxFitting Hardcode;
    class input_images,input_image,lidar,instance_mask,cropped_image,class_label,3d_bbox_prop Data;
```

### 複数フレームのセンサデータを入力するパターン

単一フレームのパイプラインをベースとした軽量アーキテクチャ（Per instance mode）と、SAM3/VGGT/VLMを活用した重量高性能アーキテクチャ（All instance mode）の2種類を準備

#### 軽量アーキテクチャ（Per instance mode）

```mermaid
flowchart TD
    input_images((Multi frame<br>surround camera images))
    SelectCam[/"Select camera<br/>（人が選択）"\]
    input_image((Multi frame<br>selected camera images))
    lidar((Lidar pointcloud<br>（あれば）))
    input_images --> SelectCam
    SelectCam --> input_image
    %% Zero-shot 2D instance segmentation
    subgraph instance_seg["A. Zero-shot 2D instance segmentation"]
        ZeroShotDet2d[Zero-shot 2d object detection<br/>（Grounding DINO等）]
        SelectBbox[/"Select bbox<br/>（人がクリック）"\]
        BboxToMask[Bbox to instance mask tracking<br/>（SAM2 tracking等）]
        MaskMerge[Mask instance merge<br/>（別カメラ同一インスタンス結合）]
        instance_mask((Multi frame<br>instance masks))
        ImageCrop[Image crop]
        cropped_image((Multi frame<br>cropped images))
        ZeroShotDet2d --> SelectBbox
        SelectBbox --> BboxToMask
        BboxToMask --> MaskMerge
        MaskMerge --> instance_mask
        instance_mask --> ImageCrop
        ImageCrop --> cropped_image
    end
    input_image -->|同カメラ複数フレーム一括処理| ZeroShotDet2d
    input_image --> BboxToMask
    input_image --> ImageCrop
    style instance_seg fill:#efe

    subgraph zeroshot_cls["B. Zero-shot classification"]
        ZeroShotCls[Zero-shot classification<br/>（SigLIP2等）]
        class_label((Class<br>label))
        cropped_image --> ZeroShotCls
        ZeroShotCls --> class_label
    end
    style zeroshot_cls fill:#efe

    subgraph 3d_bbox_gen["C. 3D bounding box generation"]
        LidarToMask[Project LiDAR to mask<br/>（点群をマスクに投影）]
        GroundRemoval["Ground removal"]
        NumPoints{Num points<br>> threshold}
        PointClustering["Point clustering"]
        OrientedBoxFitting["Oriented box fitting"]
        3d_bbox_prop((3D bounding<br>box proposal))
        LidarToMask --> GroundRemoval
        GroundRemoval --> NumPoints
        NumPoints -->|yes| PointClustering
        PointClustering --> OrientedBoxFitting
        OrientedBoxFitting --> 3d_bbox_prop

        DepthEst["Video depth estimation<br>（Video Depth Anything等）"]
        PseudoLidar["Pseudo LiDAR"]
        BoxFitting["Box fitting"]
        NumPoints -->|no| DepthEst
        DepthEst --> PseudoLidar
        PseudoLidar --> BoxFitting
        BoxFitting --> 3d_bbox_prop
    end
    instance_mask --> LidarToMask
    lidar --> LidarToMask
    cropped_image --> DepthEst
    style 3d_bbox_gen fill:#efe

    classDef Model fill:#ff4500,color:#fff,stroke:#333;
    classDef Hardcode fill:#6495ed,color:#fff,stroke:#333;
    classDef Data fill:#292,color:#fff,stroke:#333;

    class ZeroShotDet2d,BboxToMask,ZeroShotCls,DepthEst Model;
    class MaskMerge,ImageCrop,LidarToMask,GroundRemoval,PointClustering,OrientedBoxFitting,PseudoLidar,BoxFitting Hardcode;
    class input_images,input_image,lidar,instance_mask,cropped_image,class_label,3d_bbox_prop Data;
```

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

