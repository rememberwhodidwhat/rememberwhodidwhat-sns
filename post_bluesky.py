#!/usr/bin/env python3
# /// script
# requires-python = ">=3.11"
# dependencies = [
#   "atproto",
# ]
# ///
"""events.json の事件を Bluesky へ1件ずつ個別に投稿する。

使い方:
    uv run post_bluesky.py today                  今日（JST）の月日に一致する事件を投稿する
    uv run post_bluesky.py new <比較元のコミット>  比較元の events.json になかった slug の事件を投稿する

today モードでは、date が YYYY-MM（日が不明）の事件はその月の1日、YYYY（月日が不明）の事件は1月1日に投稿する。

events.json は RememberWhoDidWhat リポジトリの
`uv run build/rememberwhodidwhat-sns.py <このリポジトリのディレクトリ>` で直接書き出し、手動で commit・push する。

各投稿には事件ページのリンクカード（OGP のタイトル・説明・画像）を添付する。
Bluesky は投稿内の URL から自動でカードを作らないため、投稿側でページを取得して embed を組み立てる。
ページが取得できない場合は事件タイトルでカードを作り、画像が取得できない場合はサムネイルなしで投稿する。

環境変数:
    BLUESKY_HANDLE        投稿アカウントのハンドル（例: example.bsky.social）
    BLUESKY_APP_PASSWORD  Bluesky の App Password（本パスワードは使わない）
"""

import argparse
import os
import sys
import urllib.request
from datetime import datetime
from html.parser import HTMLParser
from urllib.parse import urljoin

from atproto import Client, client_utils, models

from common import (
    JST,
    SITE_URL,
    event_hashtags,
    event_url,
    fit_hashtags,
    load_new_events,
    load_todays_events,
    new_headline,
    today_headline,
)

# Bluesky の投稿文字数上限（grapheme 単位）。日本語・ASCII のみなら len() で近似できる
MAX_POST_LENGTH = 300

# リンクカードのサムネイル。事件ページの og:image が取れないとき（ページが未公開等）はサイト共通の画像を使う
DEFAULT_THUMB_URL = f"{SITE_URL}/og-image.png"
# Bluesky の blob 上限（サムネイルは 1MB まで）
MAX_THUMB_BYTES = 1_000_000
FETCH_TIMEOUT_SECONDS = 15
USER_AGENT = "rememberwhodidwhat-sns"


class OgpParser(HTMLParser):
    """<meta property="og:*"> / <meta name="description"> を集める。"""

    def __init__(self) -> None:
        super().__init__()
        self.meta: dict[str, str] = {}

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag != "meta":
            return
        a = dict(attrs)
        key = a.get("property") or a.get("name")
        if key and a.get("content") is not None:
            self.meta.setdefault(key, a["content"])


def fetch(url: str) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_SECONDS) as res:
        return res.read()


def fetch_ogp(url: str) -> dict[str, str]:
    """ページの OGP を返す。取得できなければ空の dict。"""
    try:
        parser = OgpParser()
        parser.feed(fetch(url).decode("utf-8", errors="replace"))
        return parser.meta
    except Exception as e:  # noqa: BLE001 — カードが作れなくても投稿自体は続ける
        print(f"OGP を取得できませんでした: {url}: {e}", file=sys.stderr)
        return {}


def upload_thumb(client: Client, urls: list[str]):
    """候補の画像 URL を順に試し、最初に取得できたものを blob としてアップロードする。"""
    for url in urls:
        try:
            data = fetch(url)
        except Exception as e:  # noqa: BLE001
            print(f"サムネイルを取得できませんでした: {url}: {e}", file=sys.stderr)
            continue
        if len(data) > MAX_THUMB_BYTES:
            print(f"サムネイルが大きすぎます（{len(data)} bytes）: {url}", file=sys.stderr)
            continue
        return client.upload_blob(data).blob
    return None


def build_link_card(client: Client, event: dict) -> models.AppBskyEmbedExternal.Main:
    """事件ページのリンクカード（タイトル・説明・サムネイル）を作る。"""
    url = event_url(event)
    ogp = fetch_ogp(url)
    thumb_urls = [urljoin(url, ogp["og:image"])] if ogp.get("og:image") else []
    if DEFAULT_THUMB_URL not in thumb_urls:
        thumb_urls.append(DEFAULT_THUMB_URL)
    return models.AppBskyEmbedExternal.Main(
        external=models.AppBskyEmbedExternal.External(
            uri=url,
            title=ogp.get("og:title") or event["title"],
            description=ogp.get("og:description") or ogp.get("description") or "",
            thumb=upload_thumb(client, thumb_urls),
        )
    )


def add_hashtags(tb: client_utils.TextBuilder, event: dict, length: int) -> None:
    """事件の人物・団体をハッシュタグとして末尾に追記する。投稿文字数上限を超えるものは省略する。"""
    for separator, tag in fit_hashtags(event_hashtags(event), length, MAX_POST_LENGTH):
        tb.text(separator)
        tb.tag(f"#{tag}", tag)


def build_post(event: dict, headline: str) -> client_utils.TextBuilder:
    """見出し文＋事件ページの URL＋ハッシュタグの投稿を組み立てる。"""
    url = event_url(event)
    tb = client_utils.TextBuilder()
    tb.text(f"{headline}\n")
    tb.link(url, url)
    add_hashtags(tb, event, len(tb.build_text()))
    return tb


def build_today_post(event: dict, today: datetime) -> client_utils.TextBuilder:
    return build_post(event, today_headline(event, today))


def build_new_post(event: dict) -> client_utils.TextBuilder:
    return build_post(event, new_headline(event))


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description="events.json の事件を Bluesky に投稿する")
    sub = parser.add_subparsers(dest="mode", required=True)
    sub.add_parser("today", help="今日（JST）の月日に一致する事件を投稿する")
    new = sub.add_parser("new", help="比較元になかった slug の事件を投稿する")
    new.add_argument("base_ref", help="比較元のコミット")
    return parser.parse_args()


def main() -> None:
    args = parse_args()

    handle = os.environ.get("BLUESKY_HANDLE")
    app_password = os.environ.get("BLUESKY_APP_PASSWORD")
    if not handle or not app_password:
        print("BLUESKY_HANDLE / BLUESKY_APP_PASSWORD が未設定です", file=sys.stderr)
        sys.exit(1)

    if args.mode == "today":
        today = datetime.now(JST)
        events = load_todays_events(today)
        if not events:
            print(f"{today.month}月{today.day}日に該当する事件はありません")
            return
        posts = [(e, build_today_post(e, today)) for e in events]
    else:
        events = load_new_events(args.base_ref)
        if not events:
            print("新規追加された事件はありません")
            return
        posts = [(e, build_new_post(e)) for e in events]

    client = Client()
    client.login(handle, app_password)

    for event, post in posts:
        client.send_post(post, embed=build_link_card(client, event))
        print(f"投稿しました: {event['slug']}")


if __name__ == "__main__":
    main()
