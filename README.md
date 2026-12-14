# rememberwhodidwhat-sns

[RememberWhoDidWhat](https://rememberwhodidwhat.github.io) の「今日は何の日？」を毎日 Bluesky・Mastodon・Twitter に自動投稿する。

## 仕組み

- `events.json` — 公開対象の事件から `date` / `slug` / `title` / `people` / `organizations` のみを抽出したデータ。
  `people` / `organizations` はサイトにページがある人物・団体名で、投稿末尾にハッシュタグとして付ける
  （括弧書き・空白は除き、文字数の上限を超える分は省略する）。
  `date` は判明している精度のまま `YYYY-MM-DD` / `YYYY-MM` / `YYYY` で記録する。
- `.github/workflows/post_today_bluesky.yml` / `post_today_mastodon.yml` / `post_today_twitter.yml` — 毎日 12:00 JST に
  `post_bluesky.py today` / `post_mastodon.py today` / `post_twitter.py today` を実行する GitHub Actions ワークフロー。
  トリガーは `workflow_dispatch` のみで、外部のスケジューラから起動する。
- `.github/workflows/post_new_bluesky.yml` / `post_new_mastodon.yml` / `post_new_twitter.yml` — `main` への push で `events.json` が変更されたときに、
  push 前のコミットを比較元として `post_bluesky.py new` / `post_mastodon.py new` / `post_twitter.py new` を実行する。
- SNS ごとにワークフローを分けているので、どれかの投稿が失敗しても他には影響しない。
- `post_bluesky.py` / `post_mastodon.py` / `post_twitter.py` — それぞれ Bluesky / Mastodon / Twitter に投稿するスクリプト。いずれも次の2モードを持つ。
  - `today` — `events.json` から今日（JST）の月日に一致する事件を投稿する。
    日が不明な事件（`YYYY-MM`）はその月の1日、月日が不明な事件（`YYYY`）は1月1日に投稿する。
  - `new <比較元のコミット>` — 比較元の `events.json` と比べ、新規追加された slug の事件を投稿する。
- `post_bluesky.py` — [atproto](https://pypi.org/project/atproto/) 経由で Bluesky に1件ずつ個別投稿する
  （複数該当時はスレッドにせず順次投稿）。
  Bluesky は投稿内の URL から自動でリンクカードを作らないため、事件ページの OGP（`og:title` / `og:description` / `og:image`）を
  取得し、画像を blob としてアップロードしてリンクカード（`app.bsky.embed.external`）を添付する。
  ページが取得できない場合（デプロイ前など）はタイトルに事件タイトルを、サムネイルにサイト共通の `og-image.png` を使う。
  画像も取得できない場合はサムネイルなしで投稿する。
- `post_mastodon.py` — Mastodon の REST API（`POST /api/v1/statuses`）経由で
  [@rememberwhodidwhat@mstdn.jp](https://mstdn.jp/@rememberwhodidwhat) に Bluesky と同じ形式で1件ずつ公開投稿する。標準ライブラリのみで動く。
  上限は 500 文字（URL は一律 23 文字）で、超える分のハッシュタグは省略する。
  再実行時の重複投稿を防ぐため、モード・日付（または比較元）・slug から作った `Idempotency-Key` を付ける。
- `post_twitter.py` — [Buffer](https://buffer.com) の GraphQL API 経由で Twitter に投稿する
  （Twitter API は従量課金のため使わない）。標準ライブラリのみで動く。

  投稿文の上限は twitter-text v3 の重み付き文字数で 280（日本語は1文字 2、URL は一律 23）。
  - **`today`**: 件数によらず、Bluesky と同じ形式（本文＋事件ページの URL＋ハッシュタグ）で1件ずつ投稿する。
  - **`new`**: 対象の件数によって投稿のしかたを変える（しきい値は `post_twitter.py` の `SUMMARY_THRESHOLD`）。
    - **10件以下**: `today` と同じく1件ずつ投稿する。
    - **11件以上**: 見出し（「【新規追加】46件」）、入るだけのタイトルの箇条書き（日付順）、
      「ほか M件」、サイトの URL からなるまとめ投稿を1件だけ投稿する。

  1件ずつ投稿する場合、上限を超える分はハッシュタグを末尾から省き、それでも超える場合はタイトルを「…」で切り詰める。
  連続投稿がスパムと判定されにくいよう、投稿の間に 60 秒ずつ待つ（`POST_INTERVAL_SECONDS`）。
- `common.py` — 日付の解析・整形、ハッシュタグの整形、事件の抽出、見出し文の生成など、各スクリプトの共通処理。

## 必要な Secrets

ワークフローは以下の Actions Secrets を使う。

- `BLUESKY_HANDLE` / `BLUESKY_APP_PASSWORD` — Bluesky のハンドルと App Password
- `MASTODON_ACCESS_TOKEN` — mstdn.jp のアクセストークン（スコープは `write:statuses`）
- `BUFFER_API_KEY` / `BUFFER_CHANNEL_ID` — Buffer の API キーと投稿先 Twitter チャンネルの ID
