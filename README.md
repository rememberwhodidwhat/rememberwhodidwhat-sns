# rememberwhodidwhat-sns

[RememberWhoDidWhat](https://rememberwhodidwhat.github.io) の「今日は何の日？」を毎日 Bluesky・Mastodon・Twitter に自動投稿する。

## 仕組み

- `events.json` — 公開対象の事件から `date` / `slug` / `title` / `people` / `organizations` のみを抽出したデータ。
  `people` / `organizations` はサイトにページがある人物・団体名で、投稿末尾にハッシュタグとして付ける
  （括弧書き・空白は除き、文字数の上限を超える分は省略する）。
  `date` は判明している精度のまま `YYYY-MM-DD` / `YYYY-MM` / `YYYY` で記録する。
  RememberWhoDidWhat リポジトリ（private）で `uv run build/rememberwhodidwhat-sns.py <このリポジトリのディレクトリ>` を実行して
  このリポジトリの `events.json` に直接書き出し、手動で commit・push する。
- `.github/workflows/post_today_bluesky.yml` / `post_today_mastodon.yml` / `post_today_twitter.yml` — 毎日 12:00 JST に
  `post_bluesky.py today` / `post_mastodon.py today` / `post_twitter.py today` を実行する GitHub Actions ワークフロー。
  GitHub Actions の `schedule` は実行時刻が大きく遅れたり実行されなかったりするため、トリガーは `workflow_dispatch` のみとし、
  [cron-job.org](https://cron-job.org) から GitHub API を叩いて起動する（下記「セットアップ」参照）。Actions タブからの手動実行も可能。
- `.github/workflows/post_new_bluesky.yml` / `post_new_mastodon.yml` / `post_new_twitter.yml` — `main` への push で `events.json` が変更されたときに、
  push 前のコミットを比較元として `post_bluesky.py new` / `post_mastodon.py new` / `post_twitter.py new` を実行する。
- SNS ごとにワークフローを分けているので、どれかの投稿が失敗しても他には影響しない。
- `post_bluesky.py` / `post_mastodon.py` / `post_twitter.py` — それぞれ Bluesky / Mastodon / Twitter に投稿するスクリプト。いずれも次の2モードを持つ。
  - `today` — `events.json` から今日（JST）の月日に一致する事件を投稿する。
    日が不明な事件（`YYYY-MM`）はその月の1日、月日が不明な事件（`YYYY`）は1月1日に投稿する。
  - `new <比較元のコミット>` — 比較元の `events.json` と比べ、新規追加された slug の事件を投稿する。
- `post_bluesky.py` — [atproto](https://pypi.org/project/atproto/) 経由で Bluesky に1件ずつ個別投稿する
  （複数該当時はスレッドにせず順次投稿）。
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

  Buffer の Free プランの上限は 24時間あたり 100 リクエスト、15分あたり 100 リクエスト。
- `common.py` — 日付の解析・整形、ハッシュタグの整形、事件の抽出、見出し文の生成など、各スクリプトの共通処理。

## セットアップ

1. Bluesky で投稿用アカウントの [App Password](https://bsky.app/settings/app-passwords) を発行する（本パスワードは使わない）。
2. mstdn.jp の 設定 → 開発 → 新規アプリ で、スコープを `write:statuses` のみにしたアプリを作成し、アクセストークンを控える。
3. Buffer に投稿先の Twitter アカウントをチャンネルとして接続し、API キーを発行して、そのチャンネルの ID を控える。
4. このリポジトリの Settings → Secrets and variables → Actions に以下を登録する。
   - `BLUESKY_HANDLE`（例: `example.bsky.social`）
   - `BLUESKY_APP_PASSWORD`
   - `MASTODON_ACCESS_TOKEN` — mstdn.jp のアクセストークン（インスタンスの URL はワークフローの `MASTODON_BASE_URL` に記載）
   - `BUFFER_API_KEY` — Buffer の API キー
   - `BUFFER_CHANNEL_ID` — 投稿先の Twitter チャンネルの ID
5. 毎日の投稿を起動するため、cron-job.org を設定する。
   1. GitHub で [fine-grained personal access token](https://github.com/settings/personal-access-tokens/new) を発行する。
      - Resource owner: `rememberwhodidwhat`
      - Repository access: Only select repositories → `rememberwhodidwhat-sns`
      - Permissions: Repository permissions → **Actions: Read and write**（他は不要）
      - 有効期限を設定した場合は、期限切れ前に再発行して cron-job.org 側も更新する。
   2. cron-job.org で SNS ごとに1つずつ、計3つのジョブを作成する（ワークフローを分けているのと同じく、失敗が他に波及しない）。

      | 項目 | 値 |
      | --- | --- |
      | URL | `https://api.github.com/repos/rememberwhodidwhat/rememberwhodidwhat-sns/actions/workflows/post_today_bluesky.yml/dispatches`（`mastodon` / `twitter` も同様） |
      | Schedule | Custom: 毎日 12:00、タイムゾーン `Asia/Tokyo` |
      | Request method（Advanced） | `POST` |
      | Headers（Advanced） | `Authorization: Bearer <PAT>`<br>`Accept: application/vnd.github+json`<br>`X-GitHub-Api-Version: 2022-11-28`<br>`Content-Type: application/json` |
      | Request body（Advanced） | `{"ref":"main"}` |

      成功時の応答は `204 No Content`。「Test run」は実際に投稿してしまうので、認証の確認だけなら body を
      `{"ref":"no-such-branch"}` にして Test run し、`422`（ref が見つからない）が返れば PAT と URL は正しい
      （`401` / `403` / `404` なら PAT の権限か URL が誤り）。確認後は body を `{"ref":"main"}` に戻す。
      失敗通知（Notifications → execution fails）を有効にしておくと、PAT の期限切れなどに気付ける。
6. `events.json` を最新化する場合は RememberWhoDidWhat 側で以下を実行し、このリポジトリで commit・push する。

   ```sh
   uv run build/rememberwhodidwhat-sns.py ~/Git/rememberwhodidwhat-sns
   ```

## 手動実行

Actions タブから `Post today's events to Bluesky` / `Post today's events to Mastodon` / `Post today's events to Twitter` ワークフローを
`workflow_dispatch` で実行する。特定の SNS だけ動作確認したい場合はそのワークフローだけを実行すればよい。
