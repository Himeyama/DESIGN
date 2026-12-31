---
name: video-texture
description: 撮影した動画(大きい4K/8K可)から、3Dモデル用のテクスチャ素材と正面から見た合成画像を作る。haiku での索引作成、フレーム切り出し、射影補正と複数フレーム合成(ノイズ除去)、看板・ポスターの Canvas API でのトレースを含む。
---

# 動画からテクスチャ素材を作る

コマンドの `<skill>` は、このスキルのフォルダー(例: `.claude/skills/video-texture`)に読み替える。作業ファイルは `tmp/vt/` に置く。

必要なもの: ffmpeg、uv。トレースは Windows と、Noto Sans JP(`NotoSansJP-VF.ttf`)、Edge か Chrome が要る。

## 原則(トークンを節約する)
- 動画や原寸フレームを AI に直接読ませない。読むのは縮小した一覧画像・目盛り付き画像・比較画像だけ。
- 原寸の素材と合成画像は PNG(無劣化)で保存する。

## 1. 向きを確かめる
スマホの縦撮りは、回転情報が無いまま横倒し(例: 7680x4320)で記録されていることがある。
一覧の1枚目で地面がどちら側かを見る。地面が右なら `--rotate cw`、左なら `ccw`。以降の全工程で同じ向きを指定する。

## 2. 一覧画像を作る
```powershell
uv run --no-project <skill>/scripts/overview.py 動画.mp4 tmp/vt/overview --rotate cw
```
キーフレーム(約1秒おき)だけを復号するので、8K・10分でも数分。`--step`(秒)、`--start` `--end` で絞れる。
出力は `sheet_NN.jpg`(時刻つき、24コマ/枚)と `sheets.json`。

## 3. haiku で索引を作る
Agent を `model: "haiku"` で起動し、一覧画像を3〜4枚ずつ分担させる。指示に含めること:
- 読むのは指定した sheet だけ。
- JSON 配列を書き出す: `{"start","end","place","objects":[],"front":[{"t","object","note"}]}`。
- `front` はテクスチャにできる物が正面に近く、大きく、ぶれずに写るコマだけ。見えないものは書かない。

結果を `tmp/vt/index.json` に結合する。索引は目安で、時刻は次の手順で確かめる。

## 4. 原寸フレームを切り出す
```powershell
uv run --no-project <skill>/scripts/tex.py frames 動画.mp4 tmp/vt/sign --t 15.5 --span 1.4 --count 30 --rotate cw
```
「鮮明な順」が表示される。**先頭のコマを基準(`--ref`)にする**。中央のコマは手ぶれしていることがある。
対象が画面からはみ出していたら、`overview.py --start --end --step 0.9` で全体が入る時刻を探し直す。

## 5. 四隅を読む
```powershell
uv run --no-project <skill>/scripts/tex.py preview tmp/vt/sign/f002.png tmp/vt/p.jpg
uv run --no-project <skill>/scripts/tex.py preview tmp/vt/sign/f002.png tmp/vt/p.jpg --crop 1400 600 4100 3000 --quad x1 y1 x2 y2 x3 y3 x4 y4
```
目盛りは原寸の画素。全体→対象を `--crop` で拡大、の2段で読み、`--quad` で枠を重ねて確かめる。順は左上・右上・右下・左下。

**四隅は表示面の内側に置く。外枠・筐体・影は含めない。** 迷ったら数px内側にする。

## 6. 正面化と合成
```powershell
uv run --no-project <skill>/scripts/tex.py front tmp/vt/sign tmp/vt/out/sign.png --ref f002.png --quad 1655 936 3608 2212 3593 2981 1556 2026
```
処理: 面の中の SIFT 特徴点で射影変換(合わないコマは隣のコマ経由)→オプティカルフローで残りのずれを補正→原寸画素から1回だけ再標本化→ぼけたコマを除き、外れ値(通行人・反射)を捨てて平均。

出力: `sign.png`(合成)、`_single.png`(基準1枚)、`_check.jpg`(左1枚・右合成)、`_zoom.jpg`(等倍)、`.json`(使ったコマ数とノイズ指標)。
- 出来上がりで水平の線が傾いていたら、四隅を直して作り直す。
- 端の帯の警告が出たら、`_check.jpg` を見て、外枠や背景なら四隅を内側へ直す。
- 実物の寸法が分かれば `--aspect 幅/高さ` を指定する。指定しないときは焦点距離を固定(`--focal 0.7`)して推定する。1枚から焦点距離も推定する方法は、自販機で大きく外れた。
- 平面にしか使えない。奥行きのある物(自販機の取り出し口など)は、面ごとに分ける。

## 7. 看板・ポスターは Canvas API でトレースする
合成画像を下絵に `spec.json` を書き(例: `references/station-sign.json`)、次を実行する。
```powershell
uv run --no-project python -I <skill>/scripts/trace.py spec.json tmp/vt/out/sign.png tmp/vt/out/trace
```
画面なしの Edge で描き、写真との差が最小になるように位置・大きさ・太さ・色を自動で合わせる。
出力: `texture.png`(テクスチャ用)、`traced.png`(撮影時の色)、`compare.png`(写真・トレース・差分×4)、`overlay.png`(写真と重ねた図。上は半透明、下は赤=写真・青緑=トレースで、色の縁がずれ)、`result.json`(合わせた後の値と平均誤差)。
下絵の座標は `tex.py preview 合成.png 目盛り.jpg --size 1400` で読む。初期値は ±20px 程度でよい。

規則:
- **表示面に無いものは描かない**(外枠・吊り金具・影)。写真に写っていても、枠は3Dの形で作る。端の細い図形は `trace.py` が拒否する(面の模様なら `"edge": true`)。
- **単純な図形(`rect`(`radius` で角丸)、`poly`)と文字(`text`)だけで組む。**
- **フォントは Noto Sans JP**(`C:\Windows\Fonts\NotoSansJP-VF.ttf`)。無い文字(ハングル等)だけ `family` で別のフォントにする。
- 配置は、差分画像を見て限りなく差が無くなるまで直す。書体の違いによる字の縁のずれは許容する。字間の広い見出しは1文字ずつ置く。
- 最初の要素は地の色の矩形。少し外へはみ出させて `"fixed": true`。

| 項目 | 意味 |
|---|---|
| `box` / `points` | 原寸画素。`text` は墨の端がこの箱に合う |
| `fixed` | 位置を動かさない。小さくてぼけた部分は固定しないと崩れる |
| `weight`, `lockWeight` | 細い欧文は `500` で固定(自動だと太字になる) |
| `ink` | 同じ名前の要素は同じ色。小さい字の色が薄くなるのを防ぐ |
| `tex` | テクスチャにだけ使う色 |
| `white` (全体) | テクスチャの地の白。暗さと色かぶりを除く |
| `blur` (全体) | 写真のぼけ。省くと自動 |

**ロゴやラインの色は写真から採らず、ネットで調べて `tex` に入れる**(夜の写真は色が大きくずれる)。出典を報告し、公式値かどうかも書く。
今までに使った値(第三者サイトによる。公式指定値は未確認): 南武線 `#FFD400`、JR東日本の緑 `#378640`。

### 文字は必ずフォントで描く
**写真の輪郭をなぞって字の形を作らない**(利用者の指示)。書体が違って縁がずれても、フォントのままにする。
位置と大きさと太さは `trace.py` の自動調整に任せる。実物の書体は Noto Sans JP と払いの長さや冠の幅が違うので、大きな漢字には10px前後(看板の幅の0.5%)の縁ずれが残る。探索を細かく広くしても差は変わらなかった。字の外形を測って箱を決める方法は、かえって差が増えた。

## 8. 別のエージェントに判定させる
自分の目だけで合格にしない。写真・`texture.png`・`overlay.png` を幅1600pxに縮小して `tmp/vt/judge/` に置き、新しい Agent に判定させる(fork にしない)。
指示に含めること: 文字はフォントで描く決まりなので字形の違いは不合格の理由にしない、読むのはこの3枚だけ、ファイルは変えない、色の置き換えは不合格の理由にしない、合否と問題点を300字以内で返す。
不合格なら直して、もう一度判定させる。

## 9. 誤差を測る
```powershell
uv run --no-project <skill>/scripts/compare.py tmp/vt/out/sign.png tmp/vt/out/trace tmp/vt/out/compare_texture.png
```
元の画像・照明を直した元の画像・テクスチャ・差分(4倍)を縦に並べ、平均の差と「差が30を超える画素の割合」を出す。`compare_texture_matched.png` は、色を差し替える前のトレースと元の画像の差分。
- フォントのずれは許容する。形と配置は `shape_photo_color` の `without_text` で判断する(駅名標では平均4.4、30超は0.3%)。
- `texture` の差は、公式風の色に替えた分が大半。形の良し悪しには使わない。
- 地が白いはずの看板は、`white` を `[255, 255, 255]` にする。

## 10. ユーザーに見せる
`compare.py` が作る `compare_texture_four.png`(上から元の画像、色を合わせたトレース、テクスチャ、差分)をファイル欄で開いて見せる。**4枚は縦に並べる**(利用者が確認して決めた形)。
先に `overlay.png`・`texture.png` を自分で見て、文字の抜け・崩れ・傾きがないか確かめる。誤差の表(文字を除く・文字の周り・全体)も添える。
看板やロゴを公開物に使うときは、商標の扱いと、そのプロジェクトの決まりを確かめる。
