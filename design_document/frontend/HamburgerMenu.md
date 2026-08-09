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

Change Datasetボタン
