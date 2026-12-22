# UMA-FREEの機能とデータの流れ

この文書は2026-09-07時点のコードとGitHub Actionsを基に、利用者向けの画面と裏側の処理を結びつけた案内です。ファイル・ルート・全Workflowの索引は[自動生成一覧](automation-map.md)にあります。

## システム全体

```mermaid
flowchart TD
  Schedule[GitHub Actionsの定期・手動実行] --> Fetch[出馬表・過去成績・結果の収集]
  Fetch --> Calculate[統計スコア・対戦比較の計算]
  Calculate --> DB[(GCE PostgreSQL)]
  DB --> API[Cloud Run FastAPI]
  API --> Web[Cloud Run Next.js]
  Web --> CDN[Cloudflare]
  CDN --> Reader[閲覧者]
  DB --> Articles[記事企画・根拠データ]
  Research[Tavilyと公式情報] --> Articles
  Articles --> Review[Writer・Editor・品質ゲート]
  Review --> Markdown[GitHub上のMarkdown]
  Markdown --> Deploy[フロント配布Workflow]
  Deploy --> Web
  DB --> Social[X・Threads投稿と台帳]
  DB --> Video[完全性確認・FFmpeg描画]
  Video --> YouTube[YouTube投稿・状態同期]
  Video --> OtherSNS[媒体別モードで他SNS配信]
  Metrics[GA4・GSC・Clarity・Cloud Monitoring] --> Reports[監査と収益レポート]
  Metrics --> Capacity[公開容量・旧日付bot制御]
  Capacity --> DB
  Capacity --> CDN
```

DBは外部公開していません。Cloud Runからは内部VPC、GitHub Actionsと保守端末からはIAPを経由します。公開ページへアクセスするたびにスクレイピング・Gemini・動画処理が動く構成ではありません。

## 利用者から見える機能

| 機能 | 実装とデータ源 | 保存・表示の特徴 |
| --- | --- | --- |
| 日付・開催場・レース切替 | `app/races/`、予測API、`race_crud.py` | 保存済みの出走馬と予測を表示。現在付近のデータは短TTL |
| AI偏差値・印・序盤位置・対戦成績 | `scripts/predictor.py`、対戦計算、Prediction/Result | 欠損・対象外を明示。人気や実際の勝率そのものではない |
| 高配当実績 | `hits/top-payouts`（ホームの的中ランキング） | 確定結果に依存。新しい結果が未収集なら追いつかない。精度の画面（`/results/accuracy`）は2026-12に閉じ、APIの`stats/accuracy`だけ残る |
| 出走表の行を開く成績 | `RunnerDetailPanel.tsx`、`/api/data/races/{id}` | 最初に開いたときに1回だけ読む。レース前日までの成績 |
| 重賞一覧・解説記事・カテゴリ・関連導線 | Markdown、重賞レジストリ、記事リンクAPI | 年度と代表URLを維持。記事の公開とレースデータ更新は別処理 |
| 馬・騎手・調教師・コース統計 | `growth_crud.py`と`api/v1/data` | DBの過去成績を集計。検索掲載には別の品質・容量台帳を使う |
| 検索 | `/search`、Next.jsのAPI中継 | DB読取。検索の重いクエリは別途計測対象 |
| 閉じた画面 | `/compare`、`/my-data`、`/results/accuracy` | 2026-12に終了。`middleware.ts`が410を返す |
| PWA | `PwaRegistration.tsx`、`public/sw.js` | ブラウザ登録が失敗しても通常閲覧を継続 |
| 広告・楽天競馬PR・関連グッズ | 広告設定、AffiliateSlot、楽天API解決 | 商品リンク解決はバックエンド。広告の空振りでも必要な高さを保持 |
| 利用説明・免責・問い合わせ | about、about-ai、faq、privacy、terms、contact | 静的案内と構造化データ |

記事URLと公開画像のパスは検索導線に関わるため、整理時に改名しません。

## 数値計算と生成AIの分担

`run_pipeline.py`が収集を制御し、`scraper.py`がHTML取得、`parser.py`がデータ抽出、`database_loader.py`と`db_handler.py`がDB保存を担います。既存履歴や鮮度による取得スキップ、待機・ワーカー数の制限があります。

現在の`predictor.py`は過去の走破タイムと条件別の平均タイムとの差を使い、180日を半減期とする重み付き平均を計算します。出走馬内の平均・標準偏差から`50 + 10 × (スコア − 平均) / 標準偏差`で相対評価を作ります。標準偏差が0なら50です。序盤位置の指標は別に計算します。

新馬・障害等の明示的除外、比較可能な過去データ不足、計算エラーを区別します。Geminiの文章生成は数値計算とは別経路です。画面の「AI」という名称から、LLMが偏差値を直接決めていると解釈しないでください。

## 日常の自動処理

下表は予定時刻のJST表記です。最新のUTC cronは[一覧](automation-map.md)とYAMLを正とします。GitHubのscheduleは2〜6時間遅れるため、確定結果・当日/翌日の予測・X・Threadsの9本はCloudflare Worker（[infra/cloudflare-workflow-dispatcher](../../infra/cloudflare-workflow-dispatcher/README.md)）が予定の時刻に`workflow_dispatch`（`trigger=cloudflare`、表示名に「(定時」）で起動します。scheduleは予備として残し、各Workflowの最初の段（`workflow_dispatch_gate.py`）が同じ枠の二重実行を止めます。予備が動いたときは警告が出ます。記事などその他のWorkflowはscheduleのままで、遅延があります。

| 系統 | 予定と役割 |
| --- | --- |
| 確定結果 | 毎朝05:00、前日の結果を更新 |
| 当日の予測 | 毎朝06:30、10:00に取得・補完 |
| 翌日の予測 | 毎日13:30。定時の起動か定期実行の成功がYouTubeの連動元 |
| 週末の補完 | 金曜12:00・15:00。専用の日付解決を使う |
| 手動収集 | `Keiba Data Fetch (Morning)`。名称はMorningだが定期cronはない |
| 記事 | 毎日08:00・11:45・16:45。朝だけではない |
| X・Threads | 毎日07:00・12:00・20:00、土日14:00の直前投稿、土日19:00の的中速報 |
| YouTube | 定時起動・定期のAfternoon成功時と18:20の予備cron。台帳で重複を抑止 |
| データ品質 | 毎日07:45、回遊集計は水曜09:45 |
| 検索と公開枠 | 重賞検索監視09:15、データページ公開09:45 |
| 週次収益・検索 | 水曜09:15のGSC、09:30の収益サイクル |
| DB転送監視 | UTC毎時17分。実測と条件に応じ古いアーカイブへのbot流入を制御 |

当日・翌日の対象日は主要収集Workflowで本来のcron時刻から解決します。ただし旧手動収集の`today/tomorrow`、SNSの時刻判定など、相対日付の入口も残っています。過去データの復旧は対象日を明示して行います。

## 記事生成と検索監査

企画は重賞カレンダー、DB統計、恒常テーマ、確定済みGSCの補修候補からWriteOrderを作ります。2026-12-20からは`KEIBA_ARTICLE_SCOPE: "grade_race"`により、新しい記事は重賞だけです。`frontend/scripts/agents/test_pipeline.ts`がWriter・Editor・SEO/数値/Evidenceの検査を制御します。このファイルは運用コードです。

`data/reference/`の中央・地方の重賞一覧・コース一覧・ジョッキーリーディングTXTも、`news_topic_planner.py`と`editorial_evergreen_planner.py`がローカル補助入力として参照します。ルートから資料用フォルダへ移し、両プランナーの参照先も更新しました。GitHub側にはこれらがない場合の既存経路があり、`docs/content/reference_data_summary.md`等も使用します。

承認済みだけをPublisherがMarkdownへ保存しGitHubを更新し、条件が合えばフロント配布Workflowへ連携します。同じ年度・重賞は代表URLを更新し、根拠がない枠順・予測・結果を作りません。Gemini障害時は回路遮断と未処理注文の保持で反復呼び出し・注文消失を抑えています。

品質ゲートによる「承認0件」は公開を止める動作です。ただし9/5にもEditor承認後の最終flow拒否があり、Editor承認だけで公開成功とは判断できません。定期監査・限定改稿の詳細は[GSC運用](../content/gsc_weekly_seo_operations.md)を参照してください。

## SNSと動画

X・Threadsの通常投稿は`sns_poster.py`です。SNS投稿台帳、内容ハッシュ、リトライ、片方だけ成功した場合の扱いがあります。Workflow成功だけで両媒体の投稿成功を断定しません。

Threadsは`SNS_THREADS_IMAGE_MODE=public`（2026-09-25〜）で画像つきになり、画像つきの投稿にはリンクのカードが出ません。そこで、画像つきで公開できた投稿に、つかみの一言とそのレースのページへのリンクの返信を付け、返信の側にカード（題名にレース名）を出します（2026-09-26 利用者の選択と文の指定）。
- 重賞・メインレース：本文は`build_race_text`のまま。返信は「オールカマー（G2）の全頭の分析」＋レースのページ（`build_threads_race_reply`）。
- 的中・注目馬：Threadsだけ、改修前（〜9/24）の文をもとに絵文字をやめてトーンを抑えた文（`build_threads_hit_text`・`build_threads_pick_text`。最初のハッシュタグは #競馬。「！」は「高配当を的中しました！」の1か所だけ）。返信は「中山12R 3連単 716,000円の結果」（「AIの評価」は付けない）「高知9R 〇〇 AI偏差値75.1の分析」＋レースのページ。Xは今までどおりの文。
- レースのページの住所は、サイトと同じ`frontend/lib/venue-slugs.json`で作り、分からない場はその日のレース一覧へ戻す。
- 1日の投稿量を抑えるため、1回の実行で最初の`SNS_THREADS_LINK_REPLY_MAX_PER_RUN`本まで（既定1本、朝だけ的中と注目馬の2本。リポジトリの変数で変更・0で停止）。平日は多くて3本、土日は5本増える。文字だけの投稿（画像の準備に失敗した回・昼の投稿）には付けない。返信の失敗は元の投稿の失敗にせず、同じ実行では出し直さない。
- Threadsの本数（2026-10-02 利用者の選択）：当日の的中速報は、Xは上位3本のまま、Threadsは払戻のいちばん高い1本だけ（`SNS_THREADS_HIT_IMMEDIATE_MAX`、既定1。3で元の本数）。重賞の無い晩は、夜の回でThreadsだけに「明日のメインレース」を1本出す（`SNS_THREADS_EVENING_MAIN_RACE`、既定true。falseで停止）。Xには出さない。
  - メインレースは、場ごとに11R（無ければ最終レース）を候補にし、中央→11R→頭数の多い順で1つ選ぶ（`find_main_race`）。AI偏差値のある馬が3頭未満のレースは選ばない。
  - 重賞がある日（AI偏差値がまだそろっていない日も）と、夜のThreadsを動画に置き換えている日（`SOCIAL_VIDEO_THREADS_MODE=public`）は出さない。同じ晩の2本目は出さない（台帳の鍵は`evening_main:日付`）。
  - この2つの変数は、Workflowには渡していない（コードの既定で動く）。変えるときは、Workflowの`env`に行を足す。
- 夜の回と的中速報は、GitHubの実行がおくれて日本時間0〜5時台に始まっても、予定の日（前の日）の回として扱う（`evening_base_date`・`posting_now`。Instagramのカルーセルの「明日」も同じ）。的中速報のWorkflowの1段目（結果の取得、`--date today`）は、この扱いに入っていない。
- テストは`backend/tests/test_sns_threads_copy.py`・`test_sns_threads_link_reply.py`・`test_sns_threads_volume.py`。


YouTubeは対象レースをDB優先・API補助で読み、予測対象の一時欠損が残れば待機して再確認します。明示的な対象外だけなら続行できます。必要な横長・Shortの描画が揃い、素材権利・チャンネル・尺の検証を通ってからアップロードします。公開モードは予約・即時・レビュー用非公開の3種類です。

`video_publications`のstable ID・内容ハッシュ・remote IDで再実行を管理し、公開済み・予約済みの状態を保ちます。不完全な旧予約の差し替えは専用revisionを使い、履歴を消しません。

Threads・Instagram・Facebook・TikTok・Pinterest・Blueskyへの動画配信も実装されています。ただしWorkflow既定値は各媒体`validate`で、Repository Variablesと認証・素材許諾によって`disabled / validate / draft / public`を選びます。**実装があることと、現在外部投稿を有効にしていることは別です。**

今回確認した9/6のYouTube連動実行でも、6媒体すべて`validate`でした。YouTubeは9/7分の横長36レースとShort3レースの予約処理に成功しています。X・Threadsの通常画像投稿とは別の経路です。

## 収益と低コスト運用

AdSense、楽天競馬TrafficGate、楽天市場の商品リンク、Amazonリンクと、GA4・Clarityのイベント計測があります。固定運用の広告・PR設定はリリースゲートを通します。週次収益処理はGA4・GSC・Clarity・インフラ指標等を取得し、履歴とレポートを作ります。

費用を抑える既存の仕組みは、Cloud Runのゼロスケール、APIと収集バッチの分離、キャッシュ、単一レース取得、gzip、少数DB接続、段階的な検索公開、古いページへのbot制御、記事生成上限、素材保持期限です。今回、APIのビルド送信・配布ファイルも限定しました。

9/6の本番公開ジョブはyellow・公開3件でした。理由はCloudflare指標欠損に伴う制限で、公開停止ではありません。Cloud Runの月間外向き転送予測は約9.54 GiBで、これは請求実額ではありません。費用と残課題は[調査記録](repository-review-2026-09-07.md)を参照してください。

## 操作を間違えやすい境界

| 操作 | 起きること |
| --- | --- |
| `repository:check`、通常の回帰テスト | 構成・ロジック確認。本番投稿を行わない |
| `npm run build` | 配布用生成。API参照があるが記事生成や外部投稿は行わない |
| `article:pipeline`、`article:publish` | 課金API・記事更新・GitHub書き込みにつながる |
| `run_pipeline.py`、再計算・修復スクリプト | 収集やDB更新が発生し得る |
| SNS・YouTube Workflowの実行 | 設定次第で公開投稿と投稿台帳更新が発生 |
| cache purge・DB migration・deploy | 本番の状態を変更する |

障害時は対象日、取得数、予測対象外、承認数、公開数、投稿ID、失敗ステップを順に確認します。対応する[保守SOP](../../agent-sops/INDEX.md)を読み、成功済み投稿の台帳や現行データを削除せずに復旧します。
