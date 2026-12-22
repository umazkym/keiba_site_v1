"""
検索需要起点の記事WriteOrder生成スクリプト。

Tavilyで取得した候補は企画発見だけに使い、
UMA-FREEの自動記事生成パイプラインへ渡せるWriteOrderへ変換する。

設計意図:
  - LangGraph風に、状態(State)を複数ノードで順番に変換する
  - Writerへ渡す事実は公式発表とUMA-FREE保有データだけに限定する
  - 既存の Writer / Editor / Publisher に接続し、完全自動公開フローへ流す
"""

from __future__ import annotations

import glob
import hashlib
import json
import os
import re
import sys
import time
import unicodedata
from io import BytesIO
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Sequence, Set, Tuple
from urllib.parse import quote, urlparse

import requests
from bs4 import BeautifulSoup

AGENT_SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
if AGENT_SCRIPT_DIR not in sys.path:
    sys.path.insert(0, AGENT_SCRIPT_DIR)

from grade_race_identity import (
    GRADE_RACE_IDENTITY_VERSION,
    TRUSTED_GRADE_RACE_SCHEDULE_SOURCES,
    GradeRaceIdentityResolution,
    normalize_grade_race_identity_text,
    resolve_grade_race_identity,
)
from grade_race_publication_policy import (
    EARLY_INITIAL_ARTICLE_GRADES,
    LATE_INITIAL_ARTICLE_MAX_DAYS,
    grade_race_initial_article_due_days,
    grade_race_publish_lead_days,
)

try:
    from dotenv import load_dotenv

    load_dotenv()
except Exception:
    # GitHub Actionsでは環境変数から直接読むため、dotenvがなくても動作できるようにする。
    pass


PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
BACKEND_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
if BACKEND_ROOT not in sys.path:
    sys.path.insert(0, BACKEND_ROOT)

WRITE_ORDERS_DIR = os.path.join(PROJECT_ROOT, "data", "write_orders")
POSTED_HISTORY_PATH = os.path.join(PROJECT_ROOT, "data", "posted_history.json")
NEWS_HISTORY_PATH = os.path.join(PROJECT_ROOT, "data", "news_topic_history.json")
ARTICLES_DIR = os.path.join(PROJECT_ROOT, "frontend", "content", "articles")
GRADE_RACE_ENTITY_REGISTRY_PATH = os.path.join(
    PROJECT_ROOT,
    "frontend",
    "content",
    "reference",
    "grade-race-entities.json",
)
GRADE_RACE_SEARCH_DEMAND_PATH = os.path.join(
    PROJECT_ROOT,
    "frontend",
    "content",
    "reference",
    "grade-race-search-demand.json",
)
LOCAL_JRA_GRADE_SCHEDULE_PATH = os.path.join(PROJECT_ROOT, "data/reference/中央競馬重賞一覧.txt")
LOCAL_NAR_GRADE_SCHEDULE_PATH = os.path.join(PROJECT_ROOT, "data/reference/地方競馬重賞一覧.txt")
NAR_OFFICIAL_HEAVYPRIZE_URL = "https://www.keiba.go.jp/pdf/RaceScheduleList/heavyprize{year}{month:02d}.pdf"
NAR_OFFICIAL_PDF_MAX_BYTES = 2_000_000
NAR_OFFICIAL_PDF_MAX_MONTHS = 3
NAR_OFFICIAL_GRADE_PATTERN = re.compile(r"(?:Jpn(?:III|II|I)|重賞(?:III|II|I)|(?:SP|BG|[MHS])(?:III|II|I|3|2|1))$")

JST = timezone(timedelta(hours=9))
CENTRAL_DRAW_READY_HOUR = 11
CENTRAL_DRAW_READY_MINUTE = 45
CENTRAL_RESULT_READY_HOUR = 16
CENTRAL_RESULT_READY_MINUTE = 45
NAR_PREVIEW_READY_HOUR = 8
NAR_PREVIEW_READY_MINUTE = 0
INITIAL_STAGE_KEY = "initial"
FIELD_REFRESH_STAGE_KEY = "field_refresh_d14"
RACE_WEEK_STAGE_KEY = "race_week_d7"
DRAW_CONFIRMED_STAGE_KEY = "draw_confirmed"
FINAL_48H_STAGE_KEY = "final_48h"
RACE_MORNING_STAGE_KEY = "race_morning"
POST_RACE_STAGE_KEY = "post_race"
# 既存テスト・履歴との互換名。新規処理では実際のマイルストーンを使う。
PREVIEW_STAGE_KEY = INITIAL_STAGE_KEY
RESULT_REVIEW_STAGE_KEY = POST_RACE_STAGE_KEY

SessionLocal = None  # type: ignore[assignment]
models = None  # type: ignore[assignment]
text = None  # type: ignore[assignment]
DB_IMPORT_ERROR = ""
DB_IMPORT_ATTEMPTED = False

DEFAULT_INCLUDE_DOMAINS = [
    "jra.go.jp",
    "jra.jp",
    "keiba.go.jp",
    "news.netkeiba.com",
    "race.netkeiba.com",
    "keibalab.jp",
    "sponichi.co.jp",
    "nikkansports.com",
    "sanspo.com",
    "hochi.news",
    "tospo-keiba.jp",
]

OFFICIAL_DOMAIN_PATTERNS = (
    "jra.go.jp",
    "jra.jp",
    "keiba.go.jp",
)

TRUSTED_MEDIA_PATTERNS = (
    "news.netkeiba.com",
    "race.netkeiba.com",
    "keibalab.jp",
    "sponichi.co.jp",
    "nikkansports.com",
    "sanspo.com",
    "hochi.news",
    "tospo-keiba.jp",
)

QUERY_TEMPLATES = [
    "JRA 公式 重賞 開催日程 出走予定 コース {year}",
    "JRA 公式 重賞 登録馬 ローテーション 前走 {year}",
    "地方競馬 公式 重賞 開催日程 出走予定 交流競走 {year}",
    "競馬 重賞 結果 回顧 レース後 コメント {year}",
]

QUERY_TERMS_BY_INTENT = {
    "race_profile": "レース傾向 コース 距離 過去傾向",
    "field_analysis": "出走予定 登録馬 出走構成 距離適性",
    "past_trends": "過去結果 傾向 好走条件 コース",
    "previous_run": "前走 ローテーション 条件替わり",
    "stable_comment": "陣営コメント 厩舎コメント 状態",
    "track_condition": "馬場 天気 コース傾向",
    "jockey_change": "騎手 乗り替わり 鞍上",
    "local_matchup": "交流重賞 中央馬 地方馬 適性",
    "entries": "出走馬 出走予定 登録馬",
    "waku": "枠順 発表 出馬表",
    "training": "追い切り 調教 最終追い",
    "result_review": "結果 回顧 勝因 敗因 レース後",
}

NAR_VENUES = {
    "門別",
    "盛岡",
    "水沢",
    "浦和",
    "船橋",
    "大井",
    "川崎",
    "金沢",
    "笠松",
    "名古屋",
    "園田",
    "姫路",
    "高知",
    "佐賀",
    "帯広ば",
}

SOURCE_METRIC_REJECT_PATTERN = re.compile(
    r"勝率|複勝率|連対率|回収率|単勝回収|複勝回収|AI偏差値|指数|予想印|本命|穴馬|オッズ|買い目"
)

HIGH_VALUE_TOPIC_PATTERN = re.compile(
    r"G1|G2|G3|Ｇ１|Ｇ２|Ｇ３|JpnI|JpnII|JpnIII|Jpn1|Jpn2|Jpn3|重賞|交流重賞|地方重賞|南関|枠順|出走予定|出走馬|馬場|騎手変更|開催|"
    r"追い切り|調教|最終追い|前走|陣営|厩舎|コメント|話題馬|注目馬|SNS|騎手|乗り替わり|"
    r"ダービー|オークス|安田記念|宝塚記念|有馬記念|ジャパンカップ|天皇賞|皐月賞|菊花賞|桜花賞|"
    r"マイルCS|スプリンターズS|高松宮記念|フェブラリーS|チャンピオンズC|ホープフルS|"
    r"帝王賞|東京大賞典|JBC|かしわ記念|さきたま杯|関東オークス|全日本2歳優駿|ジャパンダートクラシック"
)

RACE_NAME_PATTERN = re.compile(
    r"([一-龥ァ-ヴーA-Za-z0-9・（）()]{2,24}(?:S|ステークス|カップ|記念|賞|杯|ダービー|オークス|マイル|スプリント|クラシック|レディスクラシック|グランプリ))"
)

GRADE_RACE_ENTITY_ALIASES = {
    "february-stakes": ["フェブラリーS", "フェブラリーステークス"],
    "takamatsunomiya-kinen": ["高松宮記念"],
    "osaka-hai": ["大阪杯"],
    "oka-sho": ["桜花賞"],
    "satsuki-sho": ["皐月賞"],
    "tenno-sho-spring": ["天皇賞春", "天皇賞(春)", "天皇賞（春）"],
    "nhk-mile-cup": ["NHKマイルC", "NHKマイルカップ"],
    "victoria-mile": ["ヴィクトリアマイル"],
    "oaks": ["オークス", "優駿牝馬"],
    "nihon-derby": ["日本ダービー", "東京優駿"],
    "yasuda-kinen": ["安田記念"],
    "takarazuka-kinen": ["宝塚記念"],
    "sprinters-stakes": ["スプリンターズS", "スプリンターズステークス"],
    "shuka-sho": ["秋華賞"],
    "kikuka-sho": ["菊花賞"],
    "tenno-sho-autumn": ["天皇賞秋", "天皇賞(秋)", "天皇賞（秋）"],
    "queen-elizabeth-cup": ["エリザベス女王杯"],
    "mile-championship": ["マイルCS", "マイルチャンピオンシップ"],
    "japan-cup": ["ジャパンカップ"],
    "champions-cup": ["チャンピオンズC", "チャンピオンズカップ"],
    "hanshin-juvenile-fillies": ["阪神JF", "阪神ジュベナイルF"],
    "asahi-hai-futurity-stakes": ["朝日杯FS", "朝日杯フューチュリティS"],
    "arima-kinen": ["有馬記念"],
    "hopeful-stakes": ["ホープフルS", "ホープフルステークス"],
    "teio-sho": ["帝王賞"],
    "tokyo-daishoten": ["東京大賞典"],
    "sakitama-hai": ["さきたま杯"],
    "jbc-classic": ["JBCクラシック"],
    "hakodate-kinen": ["函館記念"],
    "radio-nikkei-sho": ["ラジオNIKKEI賞"],
    "kitakyushu-kinen": ["北九州記念"],
}

GRADE_RACE_HUB_SLUGS = {
    "nihon-derby",
    "yasuda-kinen",
    "takarazuka-kinen",
    "sprinters-stakes",
    "tenno-sho-autumn",
    "japan-cup",
    "mile-championship",
    "arima-kinen",
}


def load_shared_grade_race_entity_rows() -> List[Dict[str, Any]]:
    """Python/TypeScript共通の重賞識別レジストリを読み込む。"""
    try:
        with open(GRADE_RACE_ENTITY_REGISTRY_PATH, "r", encoding="utf-8") as handle:
            rows = json.load(handle)
        return [dict(row) for row in rows if isinstance(row, dict)] if isinstance(rows, list) else []
    except (OSError, ValueError, TypeError) as error:
        print(f"[Planner] 重賞識別レジストリを読めません。内蔵定義へフォールバックします: {error}")
        return []


def load_shared_grade_race_entities(rows: Optional[Sequence[Dict[str, Any]]] = None) -> Dict[str, List[str]]:
    """Python/TypeScript共通の重賞識別レジストリを読み込む。"""
    registry: Dict[str, List[str]] = {}
    source_rows = rows if rows is not None else load_shared_grade_race_entity_rows()
    for row in source_rows:
        entity_key = str(row.get("entity_key") or "").strip()
        name = str(row.get("name") or "").strip()
        aliases = [str(value).strip() for value in row.get("aliases", []) if str(value).strip()]
        merged_aliases = list(dict.fromkeys([name, *aliases]))
        if re.fullmatch(r"[a-z0-9-]+", entity_key) and merged_aliases:
            registry[entity_key] = merged_aliases
    return registry


_SHARED_GRADE_RACE_ENTITY_ROWS = load_shared_grade_race_entity_rows()
_SHARED_GRADE_RACE_ENTITY_ALIASES = load_shared_grade_race_entities(_SHARED_GRADE_RACE_ENTITY_ROWS)
GRADE_RACE_ARCHIVE_SLUGS_BY_KEY: Dict[str, str] = {
    entity_key: entity_key for entity_key in GRADE_RACE_HUB_SLUGS
}
if _SHARED_GRADE_RACE_ENTITY_ALIASES:
    GRADE_RACE_ENTITY_ALIASES = _SHARED_GRADE_RACE_ENTITY_ALIASES
    GRADE_RACE_ARCHIVE_SLUGS_BY_KEY = {
        str(row.get("entity_key") or "").strip(): str(
            row.get("archive_slug") or row.get("entity_key") or ""
        ).strip()
        for row in _SHARED_GRADE_RACE_ENTITY_ROWS
        if re.fullmatch(r"[a-z0-9-]+", str(row.get("entity_key") or "").strip())
    }
    GRADE_RACE_HUB_SLUGS = set(GRADE_RACE_ARCHIVE_SLUGS_BY_KEY)


def normalize_race_entity_text(value: str) -> str:
    return normalize_grade_race_identity_text(value)


RACE_ENTITY_CONTEXT_PREFIX_PATTERN = re.compile(
    r"^(?:(?:jra|nar|地方競馬|中央競馬|競馬|重賞|交流重賞|地方重賞|"
    r"g[123]|jpn(?:i{1,3}|[123])|jg[123]|s[123]|m[123]|bg[123])+)"
)


def grade_race_entity_alias_rows() -> List[Tuple[str, str]]:
    rows: List[Tuple[str, str]] = []
    for slug, aliases in GRADE_RACE_ENTITY_ALIASES.items():
        for alias in aliases:
            normalized = normalize_race_entity_text(alias)
            if normalized:
                rows.append((normalized, slug))
    return sorted(set(rows), key=lambda item: (-len(item[0]), item[0], item[1]))


def grade_race_entity_key(race_name: str) -> str:
    normalized = normalize_race_entity_text(race_name)
    matches = {
        slug
        for alias, slug in grade_race_entity_alias_rows()
        if alias == normalized
    }
    if len(matches) == 1:
        return next(iter(matches))
    return ""


def grade_race_entity_key_from_text(value: str) -> str:
    """タイトルや検索語の先頭にある重賞だけを安全に解決する。"""
    normalized = normalize_race_entity_text(value)
    if not normalized:
        return ""
    normalized = RACE_ENTITY_CONTEXT_PREFIX_PATTERN.sub("", normalized)
    matches = [
        (alias, slug)
        for alias, slug in grade_race_entity_alias_rows()
        if normalized.startswith(alias)
    ]
    if not matches:
        return ""
    longest = len(matches[0][0])
    entity_keys = {slug for alias, slug in matches if len(alias) == longest}
    return next(iter(entity_keys)) if len(entity_keys) == 1 else ""


def grade_race_canonical_path(entity_key: str) -> str:
    archive_slug = GRADE_RACE_ARCHIVE_SLUGS_BY_KEY.get(entity_key, "")
    return f"/articles/grade-races/{archive_slug}" if archive_slug else ""

OVERSEAS_KEYWORDS = re.compile(
    r"サウジカップ|サウジC|ドバイワールドC|ドバイWC|ドバイシーマ|ドバイターフ|ドバイゴールデン|ドバイSC|ドバイワールドカップ|"
    r"凱旋門賞|香港カップ|香港ヴァーズ|香港マイル|香港スプリント|BCクラシック|ブリーダーズC|BCターフ|マイルチャンピオンシップS|キングジョージ|"
    r"ケンタッキーダービー|プリークネスS|ベルモントS|海外遠征|海外重賞|中東遠征|サウジアラビア|キングアブドゥルアジーズ|メイダン|ロンシャン|シャティン|アスコット|サンタアニタ"
)

SEARCH_INTENT_RULES = [
    ("result_review", "結果・回顧", re.compile(r"レース結果|結果|回顧|勝因|敗因|レース後|優勝|制した|着順"), 34),
    ("local_matchup", "中央馬と地方馬の比較", re.compile(r"交流重賞|中央馬|地方馬|JRA勢|地方勢|遠征馬"), 28),
    ("field_analysis", "出走構成・適性", re.compile(r"出走構成|メンバー構成|距離適性|コース適性|相手関係|斤量|世代比較"), 27),
    ("past_trends", "過去傾向", re.compile(r"過去\d+年|過去結果|傾向|好走条件|歴代|データ分析"), 26),
    ("race_profile", "レース条件・コース", re.compile(r"開催日程|開催情報|コース|距離|舞台|レース概要|条件|特徴"), 25),
    ("entries", "出走馬", re.compile(r"出走予定|出走馬|登録馬|特別登録|出馬表|出走"), 26),
    ("previous_run", "前走後評価", re.compile(r"前走|巻き返し|立て直し|休み明け|敗因|上積み|反動"), 24),
    ("stable_comment", "陣営コメント", re.compile(r"陣営|厩舎|調教師|助手|コメント|手応え|状態|思惑"), 22),
    ("track_condition", "馬場", re.compile(r"馬場|天気|雨|稍重|重馬場|不良馬場|良馬場|道悪|脚質"), 22),
    ("jockey_change", "騎手変更", re.compile(r"騎手変更|乗り替わり|鞍上|騎手|ジョッキー"), 20),
    ("sns_buzz", "話題馬・騎手", re.compile(r"SNS|Ｘ|Xで|話題|反響|注目馬|有力馬|ファン|騎手|ジョッキー"), 20),
    ("training", "追い切り", re.compile(r"追い切り|調教|最終追い|坂路|ウッド|併せ馬"), 28),
    ("waku", "枠順", re.compile(r"枠順|枠順確定|抽選|ゲート|馬番"), 30),
    ("schedule", "開催情報", re.compile(r"開催|日程|発走|確定"), 14),
]

DRAW_PRE_ANNOUNCEMENT_PATTERN = re.compile(
    r"(?:枠順|馬番|出馬表).{0,16}(?:発表予定|発表日|発表は|いつ|見込み|予定)|"
    r"(?:発表予定|発表日).{0,16}(?:枠順|馬番|出馬表)"
)

DRAW_CONFIRMED_PATTERN = re.compile(
    r"枠順確定|枠順が確定|枠順が発表された|枠順を発表|枠順決定|枠順が決定|"
    r"馬番確定|馬番が確定|ゲート番.*確定|出馬表確定|出馬表が発表された|出馬表が公開された|出馬表を発表"
)

KEYWORD_LABEL_BY_INTENT = {
    "waku": "枠順",
    "entries": "出走馬",
    "training": "追い切り",
    "race_profile": "レース条件",
    "field_analysis": "出走構成",
    "past_trends": "過去傾向",
    "local_matchup": "中央馬と地方馬",
    "result_review": "結果回顧",
    "previous_run": "前走後評価",
    "stable_comment": "陣営コメント",
    "track_condition": "馬場",
    "jockey_change": "騎手変更",
    "sns_buzz": "話題馬 騎手",
    "schedule": "開催情報",
    "ai_prediction": "AI予想",
}

ANGLE_RULES_BY_INTENT = {
    "result_review": [
        ("結果回顧", re.compile(r"結果|回顧|勝因|敗因|レース後")),
    ],
    "local_matchup": [
        ("中央馬と地方馬の比較", re.compile(r"中央馬|地方馬|JRA勢|地方勢|交流重賞")),
    ],
    "field_analysis": [
        ("出走構成", re.compile(r"出走構成|メンバー構成|相手関係")),
        ("距離・コース適性", re.compile(r"距離適性|コース適性|条件替わり")),
        ("斤量と世代比較", re.compile(r"斤量|世代比較|古馬|3歳")),
    ],
    "past_trends": [
        ("過去傾向", re.compile(r"過去|傾向|好走条件|データ")),
    ],
    "race_profile": [
        ("開催条件", re.compile(r"開催日程|開催情報|レース概要|条件")),
        ("コースの特徴", re.compile(r"コース|距離|舞台|特徴")),
    ],
    "training": [
        ("最終追い切り", re.compile(r"最終追い|最終追切|最終調教")),
        ("坂路追い", re.compile(r"坂路")),
        ("ウッド追い", re.compile(r"ウッド|CW|Wコース")),
        ("調教評価", re.compile(r"調教|追い切り|追切")),
    ],
    "previous_run": [
        ("巻き返し条件", re.compile(r"巻き返し|反撃|立て直し")),
        ("敗因整理", re.compile(r"敗因|凡走|大敗|崩れ")),
        ("上積み", re.compile(r"上積み|良化|成長")),
        ("前走後評価", re.compile(r"前走|前回")),
    ],
    "stable_comment": [
        ("厩舎コメント", re.compile(r"厩舎|調教師|助手")),
        ("状態面", re.compile(r"状態|仕上がり|気配|手応え")),
        ("陣営コメント", re.compile(r"陣営|コメント")),
    ],
    "sns_buzz": [
        ("騎手ニュース", re.compile(r"騎手|ジョッキー|鞍上|乗り替わり")),
        ("注目馬", re.compile(r"注目馬|有力馬")),
        ("話題馬", re.compile(r"話題|SNS|Ｘ|Xで|反響")),
    ],
    "track_condition": [
        ("道悪馬場", re.compile(r"道悪|重馬場|不良馬場|稍重|雨")),
        ("天気馬場", re.compile(r"天気|雨|気温")),
        ("馬場傾向", re.compile(r"馬場|脚質")),
    ],
    "jockey_change": [
        ("乗り替わり", re.compile(r"乗り替わり|騎手変更|鞍上")),
        ("騎手ニュース", re.compile(r"騎手|ジョッキー")),
    ],
    "entries": [
        ("登録馬", re.compile(r"登録馬|特別登録")),
        ("出馬表", re.compile(r"出馬表|出走馬")),
        ("出走予定", re.compile(r"出走予定|出走")),
    ],
    "waku": [
        ("枠順発表後", DRAW_CONFIRMED_PATTERN),
        ("枠順発表前", re.compile(r"枠順|抽選|ゲート")),
        ("ゲート確認", re.compile(r"ゲート|抽選")),
    ],
}

VENUE_SLUGS = {
    "札幌": "sapporo",
    "函館": "hakodate",
    "福島": "fukushima",
    "新潟": "niigata",
    "東京": "tokyo",
    "中山": "nakayama",
    "中京": "chukyo",
    "京都": "kyoto",
    "阪神": "hanshin",
    "小倉": "kokura",
    "門別": "monbetsu",
    "盛岡": "morioka",
    "水沢": "mizusawa",
    "浦和": "urawa",
    "船橋": "funabashi",
    "大井": "ohi",
    "川崎": "kawasaki",
    "金沢": "kanazawa",
    "笠松": "kasamatsu",
    "名古屋": "nagoya",
    "園田": "sonoda",
    "姫路": "himeji",
    "高知": "kochi",
    "佐賀": "saga",
    "帯広": "obihiro",
    "帯広ば": "obihiro",
    "ばんえい帯広": "obihiro",
}


@dataclass(frozen=True)
class RaceDemand:
    name: str
    aliases: Tuple[str, ...]
    month: int
    day: int
    grade: str
    base_score: int
    year: Optional[int] = None
    venue: str = ""
    distance: str = ""
    conditions: str = ""
    source_kind: str = "fallback"
    source_url: str = ""


RACE_DEMAND_CALENDAR: Tuple[RaceDemand, ...] = (
    RaceDemand("フェブラリーS", ("フェブラリーS", "フェブラリーステークス"), 2, 22, "G1", 38),
    RaceDemand("高松宮記念", ("高松宮記念",), 3, 29, "G1", 38),
    RaceDemand("大阪杯", ("大阪杯",), 4, 5, "G1", 38),
    RaceDemand("桜花賞", ("桜花賞",), 4, 12, "G1", 40),
    RaceDemand("皐月賞", ("皐月賞",), 4, 19, "G1", 42),
    RaceDemand("天皇賞(春)", ("天皇賞(春)", "天皇賞春", "天皇賞・春"), 5, 3, "G1", 40),
    RaceDemand("かしわ記念", ("かしわ記念",), 5, 5, "JpnI", 40),
    RaceDemand("NHKマイルC", ("NHKマイルC", "NHKマイルカップ"), 5, 10, "G1", 36),
    RaceDemand("ヴィクトリアマイル", ("ヴィクトリアマイル",), 5, 17, "G1", 36),
    RaceDemand("オークス", ("オークス", "優駿牝馬"), 5, 24, "G1", 42),
    RaceDemand("日本ダービー", ("日本ダービー", "東京優駿", "ダービー"), 5, 31, "G1", 48),
    RaceDemand("安田記念", ("安田記念",), 6, 7, "G1", 40),
    RaceDemand("関東オークス", ("関東オークス",), 6, 17, "JpnII", 32, 2026, "川崎", "2100m", "3歳牝馬", "nar"),
    RaceDemand("函館SS", ("函館SS", "函館スプリントS", "函館スプリントステークス"), 6, 13, "G3", 30),
    RaceDemand("宝塚記念", ("宝塚記念",), 6, 14, "G1", 46),
    RaceDemand("府中牝馬S", ("府中牝馬S", "府中牝馬ステークス"), 6, 21, "G3", 30, 2026, "東京", "芝1800m", "3歳以上牝馬", "jra"),
    RaceDemand("しらさぎS", ("しらさぎS", "しらさぎステークス"), 6, 21, "G3", 30, 2026, "阪神", "芝1600m", "3歳以上", "jra"),
    RaceDemand("さきたま杯", ("さきたま杯",), 6, 24, "JpnI", 40, 2026, "浦和", "1400m", "3歳以上", "nar"),
    RaceDemand("ラジオNIKKEI賞", ("ラジオNIKKEI賞", "ラジオNIKKEI"), 6, 28, "G3", 30, 2026, "福島", "芝1800m", "3歳", "jra"),
    RaceDemand("函館記念", ("函館記念",), 6, 28, "G3", 30, 2026, "函館", "芝2000m", "3歳以上", "jra"),
    RaceDemand("帝王賞", ("帝王賞",), 7, 1, "JpnI", 46, 2026, "大井", "2000m", "4歳以上", "nar"),
    RaceDemand("北九州記念", ("北九州記念",), 7, 5, "G3", 30, 2026, "小倉", "芝1200m", "3歳以上", "jra"),
    RaceDemand("スパーキングレディーカップ", ("スパーキングレディーカップ",), 7, 8, "JpnIII", 32, 2026, "川崎", "1600m", "3歳以上牝馬", "nar"),
    RaceDemand("スプリンターズS", ("スプリンターズS", "スプリンターズステークス"), 9, 27, "G1", 38),
    RaceDemand("ジャパンダートクラシック", ("ジャパンダートクラシック", "JDC"), 10, 7, "JpnI", 38),
    RaceDemand("秋華賞", ("秋華賞",), 10, 18, "G1", 38),
    RaceDemand("菊花賞", ("菊花賞",), 10, 25, "G1", 40),
    RaceDemand("天皇賞(秋)", ("天皇賞(秋)", "天皇賞秋", "天皇賞・秋"), 11, 1, "G1", 42),
    RaceDemand("JBCクラシック", ("JBCクラシック", "JBC Classic"), 11, 3, "JpnI", 42),
    RaceDemand("JBCスプリント", ("JBCスプリント",), 11, 3, "JpnI", 36),
    RaceDemand("JBCレディスクラシック", ("JBCレディスクラシック",), 11, 3, "JpnI", 34),
    RaceDemand("エリザベス女王杯", ("エリザベス女王杯",), 11, 15, "G1", 36),
    RaceDemand("マイルCS", ("マイルCS", "マイルチャンピオンシップ"), 11, 22, "G1", 38),
    RaceDemand("ジャパンカップ", ("ジャパンカップ", "JC"), 11, 29, "G1", 44),
    RaceDemand("チャンピオンズC", ("チャンピオンズC", "チャンピオンズカップ"), 12, 6, "G1", 36),
    RaceDemand("阪神JF", ("阪神JF", "阪神ジュベナイルF", "阪神ジュベナイルフィリーズ"), 12, 13, "G1", 34),
    RaceDemand("全日本2歳優駿", ("全日本2歳優駿",), 12, 16, "JpnI", 34),
    RaceDemand("朝日杯FS", ("朝日杯FS", "朝日杯フューチュリティS", "朝日杯フューチュリティステークス"), 12, 20, "G1", 34),
    RaceDemand("有馬記念", ("有馬記念",), 12, 27, "G1", 50),
    RaceDemand("東京大賞典", ("東京大賞典",), 12, 29, "G1", 46),
    RaceDemand("ホープフルS", ("ホープフルS", "ホープフルステークス"), 12, 28, "G1", 34),
)


@dataclass
class SourceCard:
    title: str
    url: str
    content: str
    query: str
    source_name: str
    source_type: str
    score: float
    fetched_at: str
    allowed_claims: List[str]


@dataclass
class TopicCandidate:
    topic_key: str
    target_keyword: str
    title_seed: str
    article_type: str
    theme_cluster: str
    search_intent: str
    search_intent_label: str
    search_angle_label: str
    score: float
    reason: str
    race_name: str
    calendar_race: str
    days_to_race: Optional[int]
    source_cards: List[SourceCard]
    is_schedule_backfill: bool = False
    update_stage: str = ""
    deadline_status: str = ""
    schedule_milestone: str = ""
    order_priority: int = 0
    seo_keywords: List[str] = field(default_factory=list)


@dataclass
class WorkflowState:
    run_id: str
    fetched_at: str
    queries: List[str] = field(default_factory=list)
    raw_results: List[Dict[str, Any]] = field(default_factory=list)
    source_cards: List[SourceCard] = field(default_factory=list)
    topic_candidates: List[TopicCandidate] = field(default_factory=list)
    selected_topics: List[TopicCandidate] = field(default_factory=list)
    write_orders: List[Dict[str, Any]] = field(default_factory=list)
    issues: List[str] = field(default_factory=list)


def parse_positive_int(value: Optional[str], fallback: int) -> int:
    try:
        parsed = int(value or "")
        return parsed if parsed > 0 else fallback
    except ValueError:
        return fallback


def parse_csv_env(name: str, fallback: Sequence[str]) -> List[str]:
    raw = os.environ.get(name, "")
    if not raw:
        return list(fallback)
    return [item.strip() for item in raw.split(",") if item.strip()]


def ensure_db_modules() -> bool:
    global SessionLocal, models, text, DB_IMPORT_ERROR, DB_IMPORT_ATTEMPTED
    if DB_IMPORT_ATTEMPTED:
        return SessionLocal is not None and models is not None and text is not None

    DB_IMPORT_ATTEMPTED = True
    try:
        from database.database import SessionLocal as imported_session_local
        from database import models as imported_models
        from sqlalchemy import text as imported_text
    except Exception as exc:
        DB_IMPORT_ERROR = str(exc)
        return False

    SessionLocal = imported_session_local
    models = imported_models
    text = imported_text
    DB_IMPORT_ERROR = ""
    return True


def compact_text(value: str, max_length: int = 180) -> str:
    compacted = re.sub(r"\s+", " ", value).strip()
    if len(compacted) <= max_length:
        return compacted
    return compacted[: max_length - 1].rstrip("、。,. ") + "…"


def hostname(url_value: str) -> str:
    try:
        return urlparse(url_value).netloc.lower().replace("www.", "")
    except Exception:
        return ""


def classify_source_type(url_value: str) -> str:
    host = hostname(url_value)
    if any(host == domain or host.endswith("." + domain) for domain in OFFICIAL_DOMAIN_PATTERNS):
        return "official"
    if any(host == domain or host.endswith("." + domain) for domain in TRUSTED_MEDIA_PATTERNS):
        return "trusted_media"
    return "other"


def normalize_key(value: str) -> str:
    value = re.sub(r"https?://\S+", "", value)
    value = re.sub(r"令和\d+年|\d{1,2}月\d{1,2}日", "", value)
    value = re.sub(r"[【】「」『』（）()\[\]＜＞<>:：｜|・\s　、。,.!?！？]", "", value)
    return value.lower().strip()


def stable_hash(value: str, length: int = 10) -> str:
    return hashlib.sha1(value.encode("utf-8")).hexdigest()[:length]


def current_jst() -> datetime:
    raw = os.environ.get("KEIBA_NEWS_NOW", "").strip()
    if raw:
        try:
            if re.fullmatch(r"\d{4}-\d{2}-\d{2}", raw):
                parsed = datetime.fromisoformat(raw).replace(tzinfo=JST)
            else:
                parsed = datetime.fromisoformat(raw)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=JST)
            return parsed.astimezone(JST)
        except ValueError:
            pass
    return datetime.now(JST)


def explicit_event_dates(text_value: str, now: Optional[datetime] = None) -> List[date]:
    base_now = now or current_jst()
    found: List[date] = []
    seen: Set[date] = set()
    patterns = (
        re.compile(r"(?:(?P<year>20\d{2})年)?(?P<month>\d{1,2})月(?P<day>\d{1,2})日"),
        re.compile(r"(?P<year>20\d{2})[-/](?P<month>\d{1,2})[-/](?P<day>\d{1,2})"),
    )

    for pattern in patterns:
        for match in pattern.finditer(text_value):
            year_text = match.groupdict().get("year")
            month = int(match.group("month"))
            day = int(match.group("day"))
            candidate_years = [int(year_text)] if year_text else [
                base_now.year - 1,
                base_now.year,
                base_now.year + 1,
            ]
            candidates: List[date] = []
            for year in candidate_years:
                try:
                    candidates.append(date(year, month, day))
                except ValueError:
                    continue
            if not candidates:
                continue
            candidate = min(
                candidates,
                key=lambda item: abs((item - base_now.date()).days),
            )
            if candidate not in seen:
                seen.add(candidate)
                found.append(candidate)
    return found


def generic_source_is_fresh(
    title: str,
    content: str,
    now: Optional[datetime] = None,
) -> bool:
    base_now = now or current_jst()
    event_dates = explicit_event_dates(f"{title} {content}", base_now)
    if not event_dates:
        return True

    lookback_days = min(
        parse_positive_int(os.environ.get("KEIBA_NEWS_LOOKBACK_DAYS"), 7),
        30,
    )
    before_days, _after_days = focus_window()
    return any(
        -lookback_days <= (event_date - base_now.date()).days <= before_days
        for event_date in event_dates
    )


_RACE_SCHEDULE_CACHE: Dict[Tuple[int, int], Tuple[RaceDemand, ...]] = {}


def normalize_grade_label(value: str) -> str:
    normalized = re.sub(r"\s+", "", value or "")
    replacements = {
        "GⅠ": "G1",
        "GⅡ": "G2",
        "GⅢ": "G3",
        "J・GⅢ": "JG3",
        "JpnI": "JpnI",
        "JpnII": "JpnII",
        "JpnIII": "JpnIII",
        "JpnⅠ": "JpnI",
        "JpnⅡ": "JpnII",
        "JpnⅢ": "JpnIII",
        "Jpn1": "JpnI",
        "Jpn2": "JpnII",
        "Jpn3": "JpnIII",
        "地方重賞": "重賞",
    }
    return replacements.get(normalized, normalized)


def base_score_for_grade(grade: str) -> int:
    normalized = normalize_grade_label(grade)
    return {
        "G1": 44,
        "JpnI": 44,
        "G2": 36,
        "JpnII": 36,
        "G3": 30,
        "JpnIII": 32,
        "JG3": 18,
        "重賞": 22,
    }.get(normalized, 20)


def grade_priority_rank(grade: str) -> int:
    normalized = normalize_grade_label(grade)
    return {
        "G1": 1,
        "JpnI": 2,
        "G2": 3,
        "JpnII": 4,
        "G3": 5,
        "JpnIII": 6,
    }.get(normalized, 7)


# 検索はレースの前に集まるため、記事のない重賞の最初の1本（レース前）を、既存記事の段階更新と結果回顧より先に書く。
# 1日の注文数は変えない。公開期限（G1はD-21、他はD-14）の決まりもそのまま。
# G1・JpnI 以外の初回を出す時期と D-16 未公開の警告は、下の LATE_INITIAL_ARTICLE_MAX_DAYS で変わった。
# 以前は結果回顧を最優先（120）、初回を最下位（82〜99）にしており、1日3枠が結果回顧と更新で埋まっていた。
# 2026-09-22〜25 の地方重賞8本は、すべてレース翌日の結果回顧が初出だった（記事の検索クリックは7月の約1割に減少）。
INITIAL_ARTICLE_PRIORITY = 120
# 記事のない重賞（優先度120）の中の並び（2026-10-02）。
# score（格・開催の近さ）だけで並べると、G1・JpnI・G2 の遠い初回が、前日のローカル重賞より先になっていた。
# レース週（D-7 以内）はレース日が近い順（同じ日は score 順）、それより遠い初回は後ろに回して score 順にする。
# 注文の priority は120のまま。書く側は同じ priority の中で planner の順を保つ。
INITIAL_ARTICLE_NEAR_RACE_DAYS = 7
# G1・JpnI 以外の「記事のない重賞の最初の1本」は、出馬表が入るころ（D-3 以内）まで候補にしない（2026-10-02）。
# 遠い初回で1日の枠が埋まり、既存記事の更新（枠順確定・当日朝）に枠が回っていなかった。
# 7月に検索で読まれたのは、出馬表・AI予想が入った D-1〜3 の記事だった。1日の注文数は変えない。
# 判定は日数で行う。DB の馬番・枠番（grade_race_has_confirmed_draw）は、前日の午後の取り込みで入るため、
# 朝の題材づくりで待つと初回が当日になる。DB を読まない回でも同じ判定になるようにする。
# D-3 以内で馬番・枠番が入っていれば、段階は due_grade_race_milestones が枠順確定・直前・当日朝を選ぶ。
# G1・JpnI は今のまま（公開期限 D-21 から初回を出す）。公開期限の決まり（grade_race_publish_lead_days）は変えない。
# 格と日数（EARLY_INITIAL_ARTICLE_GRADES・LATE_INITIAL_ARTICLE_MAX_DAYS）は grade_race_publication_policy に置く。
# 計測の「公開が遅い」と監査の「次回公開期限」も、同じ値で判定する（race_article_initial_due_days）。


def initial_article_waits_for_entries(entry: RaceDemand, days_to_race: Optional[int]) -> bool:
    """記事のない重賞の最初の1本を、出馬表が入るころまで待つかどうか（G1・JpnI は待たない）。"""
    if days_to_race is None:
        return False
    if normalize_grade_label(entry.grade) in EARLY_INITIAL_ARTICLE_GRADES:
        return False
    return days_to_race > LATE_INITIAL_ARTICLE_MAX_DAYS


def topic_candidate_sort_key(candidate: TopicCandidate) -> Tuple[int, int, int, float]:
    """題材の候補を並べる鍵（大きい方が先）。"""
    priority = candidate.order_priority or 0
    days_to_race = candidate.days_to_race
    if priority != INITIAL_ARTICLE_PRIORITY or days_to_race is None or days_to_race < 0:
        return (priority, 0, 0, candidate.score)
    if days_to_race <= INITIAL_ARTICLE_NEAR_RACE_DAYS:
        return (priority, 2, -days_to_race, candidate.score)
    return (priority, 1, 0, candidate.score)


def grade_calendar_priority(grade: str, deadline_status: str = "") -> int:
    urgent_priority = {
        "due_field_refresh": 100,
        "due_race_week": 102,
        "due_draw_confirmed": 105,
        "due_final_48h": 110,
        "due_race_morning": 115,
        "due_post_race": 95,
        "due_result_review": 95,
    }.get(deadline_status)
    if urgent_priority is not None:
        return urgent_priority
    # missed_preview は旧WriteOrderとの互換
    if deadline_status in {"due_initial", "missed_preview"}:
        return INITIAL_ARTICLE_PRIORITY
    rank = grade_priority_rank(grade)
    return min(99, max(82, 102 - rank * 3))


def load_grade_race_search_demand() -> Dict[str, Dict[str, Any]]:
    """確定済みGSC監査から作った重賞別需要スナップショットを読む。"""
    try:
        with open(GRADE_RACE_SEARCH_DEMAND_PATH, "r", encoding="utf-8") as handle:
            payload = json.load(handle)
        races = payload.get("races") if isinstance(payload, dict) else None
        if not isinstance(races, dict):
            return {}
        return {
            str(name): dict(metrics)
            for name, metrics in races.items()
            if isinstance(metrics, dict)
        }
    except (OSError, ValueError, TypeError) as error:
        print(f"[Planner] 重賞検索需要スナップショットを読めません: {error}")
        return {}


GRADE_RACE_SEARCH_DEMAND = load_grade_race_search_demand()


def search_demand_profile(entry: RaceDemand) -> Dict[str, Any]:
    aliases = (entry.name, *entry.aliases)
    normalized_aliases = {normalize_race_alias(alias) for alias in aliases}
    for race_name, profile in GRADE_RACE_SEARCH_DEMAND.items():
        if normalize_race_alias(race_name) in normalized_aliases:
            return profile
    return {}


def race_article_initial_lead_days(entry: RaceDemand) -> Optional[int]:
    """全重賞の初回公開期限を返す。検索需要は優先順位だけに使う。"""
    # JRA G2/G3、交流重賞、地方重賞は需要の大小で除外しない（期限はD-14）。
    # 初回を実際に出すのはD-3以内（initial_article_waits_for_entries）。
    return grade_race_publish_lead_days(normalize_grade_label(entry.grade))


def race_article_initial_due_days(entry: RaceDemand) -> int:
    """最初の1本を実際に出す期限（レースの何日前までか）。G1・JpnI はD-21、ほかはD-3。"""
    return grade_race_initial_article_due_days(normalize_grade_label(entry.grade))


def is_race_article_eligible(entry: RaceDemand) -> bool:
    return race_article_initial_lead_days(entry) is not None


def is_jra_grade_entry(entry: RaceDemand) -> bool:
    source_kind = (entry.source_kind or "").lower()
    if source_kind.startswith("jra"):
        return True
    if entry.venue in NAR_VENUES:
        return False
    return not normalize_grade_label(entry.grade).startswith("Jpn")


def race_demand_circuit(entry: RaceDemand) -> str:
    source_kind = str(entry.source_kind or "").strip().lower()
    if source_kind.startswith("jra"):
        return "jra"
    if source_kind == "nar" or entry.venue in NAR_VENUES or normalize_grade_label(entry.grade).startswith("Jpn"):
        return "nar"
    return "jra" if is_jra_grade_entry(entry) else "nar"


def resolve_grade_race_schedule_identity(
    entry: RaceDemand,
    *,
    registry: Optional[Sequence[Dict[str, Any]]] = None,
) -> GradeRaceIdentityResolution:
    source_kind = str(entry.source_kind or "").strip().lower()
    return resolve_grade_race_identity(
        entry.name,
        race_demand_circuit(entry),
        trusted_schedule=source_kind in TRUSTED_GRADE_RACE_SCHEDULE_SOURCES | {"nar_official_pdf"},
        registry=registry if registry is not None else _SHARED_GRADE_RACE_ENTITY_ROWS,
    )


def grade_race_identity_key(entry: RaceDemand) -> str:
    resolution = resolve_grade_race_schedule_identity(entry)
    return resolution.entity_key if resolution.resolved else ""


def aliases_for_schedule_race(name: str) -> Tuple[str, ...]:
    aliases: List[str] = [name]
    if name.endswith("S"):
        aliases.append(f"{name[:-1]}ステークス")
    if name.endswith("C"):
        aliases.append(f"{name[:-1]}カップ")
    if "ステークス" in name:
        aliases.append(name.replace("ステークス", "S"))
    if "カップ" in name:
        aliases.append(name.replace("カップ", "C"))
    return tuple(dict.fromkeys(alias for alias in aliases if alias))


def schedule_identity(name: str) -> str:
    return (
        normalize_key(name)
        .replace("ステークス", "s")
        .replace("スプリント", "s")
        .replace("カップ", "c")
    )


def parse_jra_schedule_html(html_text: str, year: int) -> List[RaceDemand]:
    soup = BeautifulSoup(html_text, "lxml")
    venue_pattern = r"札幌|函館|福島|新潟|東京|中山|中京|京都|阪神|小倉"
    row_pattern = re.compile(
        rf"^(?P<month>\d{{1,2}})月(?P<day>\d{{1,2}})日\s+\S+\s+"
        rf"(?P<grade>J\s*・\s*G[ⅠⅡⅢ]|G[ⅠⅡⅢ])\s+"
        rf"(?P<name>.+?)\s+(?P<venue>{venue_pattern})\s+"
        rf"(?P<conditions>.+?)\s+(?P<surface>芝|ダ|障)\s+(?P<distance>[\d,]+)\s*メートル"
    )
    entries: List[RaceDemand] = []
    for row in soup.find_all("tr"):
        text_value = " ".join(row.stripped_strings)
        match = row_pattern.search(text_value)
        if not match:
            continue
        name = match.group("name").strip()
        grade = normalize_grade_label(match.group("grade"))
        surface = {"ダ": "ダート", "障": "障害"}.get(match.group("surface"), match.group("surface"))
        distance = match.group("distance").replace(",", "")
        entries.append(
            RaceDemand(
                name=name,
                aliases=aliases_for_schedule_race(name),
                month=int(match.group("month")),
                day=int(match.group("day")),
                grade=grade,
                base_score=base_score_for_grade(grade),
                year=year,
                venue=match.group("venue"),
                distance=f"{surface}{distance}m",
                conditions=match.group("conditions").strip(),
                source_kind="jra",
                source_url=f"https://www.jra.go.jp/datafile/seiseki/replay/{year}/jyusyo.html",
            )
        )
    return entries


def parse_nar_schedule_html(html_text: str, year: int) -> List[RaceDemand]:
    soup = BeautifulSoup(html_text, "lxml")
    venue_pattern = "|".join(sorted(NAR_VENUES, key=len, reverse=True))
    row_pattern = re.compile(
        rf"^(?P<month>\d{{1,2}})/(?P<day>\d{{1,2}})\([^)]+\)\s+"
        rf"(?P<name>.+?)\s+(?P<grade>Jpn[123]|重賞)\s+"
        rf"(?P<venue>{venue_pattern})\s+(?P<distance>\d+m)\s+(?P<conditions>.+)$"
    )
    entries: List[RaceDemand] = []
    for row in soup.find_all("tr"):
        text_value = " ".join(row.stripped_strings)
        match = row_pattern.search(text_value)
        if not match:
            continue
        name = match.group("name").strip()
        grade = normalize_grade_label(match.group("grade"))
        entries.append(
            RaceDemand(
                name=name,
                aliases=aliases_for_schedule_race(name),
                month=int(match.group("month")),
                day=int(match.group("day")),
                grade=grade,
                base_score=base_score_for_grade(grade),
                year=year,
                venue=match.group("venue"),
                distance=match.group("distance"),
                conditions=match.group("conditions").strip(),
                source_kind="nar",
                source_url=f"https://nar.sp.netkeiba.com/top/schedule.html?year={year}&month={int(match.group('month'))}",
            )
        )
    return entries


def parse_nar_official_schedule_text(text_value: str, year: int, source_url: str) -> List[RaceDemand]:
    """NAR月別重賞PDFから、列がそろう行だけを公式日程として取り込む。"""
    venue_pattern = "|".join(sorted((*NAR_VENUES, "帯広"), key=len, reverse=True))
    row_pattern = re.compile(
        rf"^(?P<venue>{venue_pattern})\s+(?P<month>\d{{1,2}})/(?P<day>\d{{1,2}})\s+\S+\s+(?P<rest>.+)$"
    )
    grade_pattern = re.compile(r"(?:Jpn(?:III|II|I|3|2|1)|重賞(?:III|II|I|3|2|1)|(?:SP|BG|[MHS])(?:III|II|I|3|2|1))")
    entries: List[RaceDemand] = []
    seen: Set[Tuple[str, int, int]] = set()
    for raw_line in text_value.splitlines():
        line = re.sub(r"\s+", " ", unicodedata.normalize("NFKC", raw_line or "")).strip()
        match = row_pattern.match(line)
        if not match:
            continue
        try:
            month = int(match.group("month"))
            day = int(match.group("day"))
            date(year, month, day)
        except ValueError:
            continue
        rest = match.group("rest")
        condition_match = re.search(r"\s+(?P<conditions>(?:サラ\s*系|\d+歳).+)$", rest)
        if not condition_match:
            continue
        before_conditions = rest[:condition_match.start()].strip()
        distance_match = re.search(r"\s+(?P<distance>\d{3,4})\s*$", before_conditions)
        if not distance_match:
            continue
        label = before_conditions[:distance_match.start()].strip()
        grade_match = grade_pattern.search(label)
        if not grade_match:
            continue
        grade = normalize_grade_label(re.sub(r"\s+", "", grade_match.group(0)))
        if not NAR_OFFICIAL_GRADE_PATTERN.fullmatch(grade):
            continue
        name_part = label[:grade_match.start()].strip()
        name_part = re.sub(r"(?:\s+(?:GDJ|3SS|未来))+$", "", name_part)
        name = re.sub(r"^第\d+回", "", re.sub(r"\s+", "", name_part)).strip()
        conditions = re.sub(r"\s+", "", condition_match.group("conditions"))
        conditions = re.sub(r"(?:指定交流|地方全国交流|東日本交流|西日本交流|北陸・東海・近畿交流|北陸・東海交流)$", "", conditions)
        if not name or not conditions:
            continue
        venue = "帯広ば" if match.group("venue") == "帯広" else match.group("venue")
        key = (schedule_identity(name), month, day)
        if key in seen:
            continue
        seen.add(key)
        entries.append(
            RaceDemand(
                name=name,
                aliases=aliases_for_schedule_race(name),
                month=month,
                day=day,
                grade=grade,
                base_score=base_score_for_grade(grade),
                year=year,
                venue=venue,
                distance=f"{distance_match.group('distance')}m",
                conditions=conditions,
                source_kind="nar_official_pdf",
                source_url=source_url,
            )
        )
    return entries


def parse_nar_official_schedule_pdf(pdf_bytes: bytes, year: int, source_url: str) -> List[RaceDemand]:
    """壊れた・過大なPDFは空として扱い、既存キューを推測で更新しない。"""
    if not pdf_bytes or len(pdf_bytes) > NAR_OFFICIAL_PDF_MAX_BYTES:
        return []
    try:
        from pypdf import PdfReader

        reader = PdfReader(BytesIO(pdf_bytes), strict=True)
        text_pages = [page.extract_text() or "" for page in reader.pages]
    except Exception as exc:
        print(f"[NewsPlanner] NAR公式重賞PDFの解析に失敗: {exc}")
        return []
    return parse_nar_official_schedule_text("\n".join(text_pages), year, source_url)


def normalize_schedule_course_text(course_text: str) -> str:
    text_value = re.sub(r"\s+", "", course_text or "")
    text_value = text_value.replace(",", "")
    text_value = text_value.replace("メートル", "m")
    text_value = text_value.replace("ダ", "ダート", 1) if text_value.startswith("ダ") else text_value
    return text_value


def parse_local_jra_schedule_html(html_text: str, year: int) -> List[RaceDemand]:
    soup = BeautifulSoup(html_text, "lxml")
    entries: List[RaceDemand] = []
    for row in soup.select("tbody tr"):
        date_cell = row.select_one("td.date")
        race_cell = row.select_one("td.race")
        venue_cell = row.select_one("td.place")
        condition_cell = row.select_one("td.age")
        course_cell = row.select_one("td.course")
        if not date_cell or not race_cell or not venue_cell or not course_cell:
            continue

        date_match = re.search(r"(\d{1,2})月(\d{1,2})日", date_cell.get_text(" ", strip=True))
        if not date_match:
            continue

        grade_text = race_cell.select_one(".grade_icon")
        grade = normalize_grade_label(grade_text.get_text(strip=True) if grade_text else "重賞")
        if grade_text:
            grade_text.extract()
        race_name = race_cell.get_text(" ", strip=True)
        if not race_name:
            continue

        course_label = normalize_schedule_course_text(course_cell.get_text("", strip=True))
        entries.append(
            RaceDemand(
                name=race_name,
                aliases=aliases_for_schedule_race(race_name),
                month=int(date_match.group(1)),
                day=int(date_match.group(2)),
                grade=grade,
                base_score=base_score_for_grade(grade),
                year=year,
                venue=venue_cell.get_text(" ", strip=True),
                distance=course_label,
                conditions=condition_cell.get_text(" ", strip=True) if condition_cell else "",
                source_kind="jra_local",
                source_url=f"https://www.jra.go.jp/datafile/seiseki/replay/{year}/jyusyo.html",
            )
        )
    return entries


def parse_local_nar_schedule_html(html_text: str, year: int) -> List[RaceDemand]:
    soup = BeautifulSoup(html_text, "lxml")
    entries: List[RaceDemand] = []
    for item in soup.select("li"):
        date_text = item.select_one("p.date")
        name_text = item.select_one("p.name")
        venue_text = item.select_one("p.area")
        course_text = item.select_one("p.course")
        if not date_text or not name_text or not venue_text or not course_text:
            continue

        date_match = re.search(r"(\d{1,2})/(\d{1,2})", date_text.get_text(" ", strip=True))
        if not date_match:
            continue

        race_name = name_text.get_text(" ", strip=True)
        venue = venue_text.get_text(" ", strip=True)
        grade_node = item.select_one("p.icon.--grade, p.icon.--other")
        grade = normalize_grade_label(grade_node.get_text(" ", strip=True) if grade_node else "地方重賞")
        if grade.startswith("重賞"):
            grade = "重賞"
        if not race_name or not venue:
            continue

        entries.append(
            RaceDemand(
                name=race_name,
                aliases=aliases_for_schedule_race(race_name),
                month=int(date_match.group(1)),
                day=int(date_match.group(2)),
                grade=grade,
                base_score=base_score_for_grade(grade),
                year=year,
                venue=venue,
                distance=normalize_schedule_course_text(course_text.get_text(" ", strip=True)),
                conditions="地方競馬重賞",
                source_kind="nar",
                source_url="https://www.keiba.go.jp/dirtrace/race_horse/grade_race/index.html",
            )
        )
    return entries


def detect_local_schedule_year(html_text: str, fallback_year: int) -> int:
    years = [int(match) for match in re.findall(r"20\d{2}", html_text or "")]
    if not years:
        return fallback_year
    year_counts: Dict[int, int] = {}
    for year in years:
        year_counts[year] = year_counts.get(year, 0) + 1
    return sorted(year_counts.items(), key=lambda item: (-item[1], item[0]))[0][0]


def load_local_race_schedule(now: datetime) -> List[RaceDemand]:
    entries: List[RaceDemand] = []
    for path_value, parser in (
        (LOCAL_JRA_GRADE_SCHEDULE_PATH, parse_local_jra_schedule_html),
        (LOCAL_NAR_GRADE_SCHEDULE_PATH, parse_local_nar_schedule_html),
    ):
        if not os.path.exists(path_value):
            continue
        try:
            with open(path_value, "r", encoding="utf-8") as f:
                html_text = f.read()
            entries.extend(parser(html_text, detect_local_schedule_year(html_text, now.year)))
        except Exception as exc:
            print(f"[NewsPlanner] ローカル重賞日程の読み込みに失敗 ({os.path.basename(path_value)}): {exc}")
    return entries


def schedule_months_in_window(now: datetime) -> List[Tuple[int, int]]:
    before, after = focus_window()
    start = now.date() - timedelta(days=after + 2)
    end = now.date() + timedelta(days=before + 2)
    months: List[Tuple[int, int]] = []
    cursor = date(start.year, start.month, 1)
    while cursor <= end:
        months.append((cursor.year, cursor.month))
        cursor = date(cursor.year + (1 if cursor.month == 12 else 0), 1 if cursor.month == 12 else cursor.month + 1, 1)
    return months


def fetch_remote_race_schedule(now: datetime) -> List[RaceDemand]:
    remote_enabled = os.environ.get("KEIBA_NEWS_REMOTE_SCHEDULE_ENABLED", "true").lower() not in {
        "0",
        "false",
        "no",
    }
    if not remote_enabled:
        return []

    timeout_seconds = min(parse_positive_int(os.environ.get("KEIBA_NEWS_SCHEDULE_TIMEOUT_SECONDS"), 15), 30)
    headers = {
        "User-Agent": "Mozilla/5.0 (compatible; UMA-FREE schedule verifier/1.0)",
        "Accept-Language": "ja,en;q=0.7",
    }
    entries: List[RaceDemand] = []

    try:
        response = requests.get(
            f"https://www.jra.go.jp/datafile/seiseki/replay/{now.year}/jyusyo.html",
            headers=headers,
            timeout=timeout_seconds,
        )
        response.raise_for_status()
        response.encoding = "cp932"
        entries.extend(parse_jra_schedule_html(response.text, now.year))
    except Exception as exc:
        print(f"[NewsPlanner] JRA重賞日程の取得に失敗。内蔵日程へフォールバック: {exc}")

    official_nar_enabled = os.environ.get("KEIBA_NEWS_OFFICIAL_NAR_SCHEDULE_ENABLED", "true").lower() not in {
        "0", "false", "no",
    }
    if official_nar_enabled:
        for year, month in schedule_months_in_window(now)[:NAR_OFFICIAL_PDF_MAX_MONTHS]:
            source_url = NAR_OFFICIAL_HEAVYPRIZE_URL.format(year=year, month=month)
            response = None
            try:
                response = requests.get(
                    source_url,
                    headers=headers,
                    timeout=timeout_seconds,
                    allow_redirects=False,
                    stream=True,
                )
                response.raise_for_status()
                if (
                    300 <= response.status_code < 400
                    or response.url != source_url
                ):
                    raise ValueError("NAR公式日程PDFのリダイレクトを拒否")
                content_type = response.headers.get("content-type", "").lower()
                content_length = response.headers.get("content-length", "")
                if content_length.isdigit() and int(content_length) > NAR_OFFICIAL_PDF_MAX_BYTES:
                    raise ValueError("NAR公式日程PDFがサイズ上限を超過")
                if "pdf" not in content_type:
                    raise ValueError("NAR公式日程PDFの形式またはサイズが不正")
                pdf_bytes = bytearray()
                for chunk in response.iter_content(chunk_size=64 * 1024):
                    pdf_bytes.extend(chunk)
                    if len(pdf_bytes) > NAR_OFFICIAL_PDF_MAX_BYTES:
                        raise ValueError("NAR公式日程PDFがサイズ上限を超過")
                entries.extend(parse_nar_official_schedule_pdf(bytes(pdf_bytes), year, source_url))
            except Exception as exc:
                print(f"[NewsPlanner] NAR公式重賞日程の取得に失敗 ({year}-{month:02d})。既存日程を保持: {exc}")
            finally:
                if response is not None:
                    response.close()

    remote_nar_enabled = os.environ.get("KEIBA_NEWS_REMOTE_NAR_SCHEDULE_ENABLED", "true").lower() not in {
        "0", "false", "no",
    }
    if not remote_nar_enabled:
        return entries

    for year, month in schedule_months_in_window(now):
        try:
            response = requests.get(
                f"https://nar.sp.netkeiba.com/top/schedule.html?year={year}&month={month}",
                headers=headers,
                timeout=timeout_seconds,
            )
            response.raise_for_status()
            response.encoding = "utf-8"
            entries.extend(parse_nar_schedule_html(response.text, year))
        except Exception as exc:
            print(f"[NewsPlanner] 地方重賞日程の取得に失敗 ({year}-{month:02d})。内蔵日程へフォールバック: {exc}")
    return entries


def available_race_demands(now: Optional[datetime] = None) -> Tuple[RaceDemand, ...]:
    base_now = now or current_jst()
    cache_key = (base_now.year, base_now.month)
    cached = _RACE_SCHEDULE_CACHE.get(cache_key)
    if cached is not None:
        return cached

    merged: Dict[Tuple[str, int, int, int], RaceDemand] = {}

    def merge_entry(entry: RaceDemand) -> None:
        entry_year = entry.year or base_now.year
        if entry.year is not None and entry.year not in {base_now.year - 1, base_now.year, base_now.year + 1}:
            return
        identity = schedule_identity(entry.name)
        matching_keys = [
            existing_key for existing_key in merged
            if existing_key[0] == identity and existing_key[1] == entry_year
        ]
        # 同一実行でJRA公式から解析した日程は、ローカルキャッシュで上書きしない。
        official_sources = {"jra", "nar_official_pdf"}
        if any(merged[key].source_kind in official_sources for key in matching_keys) and entry.source_kind not in official_sources:
            return
        for existing_key in matching_keys:
            if existing_key[0] == identity and existing_key[1] == entry_year:
                merged.pop(existing_key, None)
        key = (schedule_identity(entry.name), entry_year, entry.month, entry.day)
        merged[key] = entry

    for entry in RACE_DEMAND_CALENDAR:
        merge_entry(entry)

    for entry in fetch_remote_race_schedule(base_now):
        merge_entry(entry)

    for entry in load_local_race_schedule(base_now):
        merge_entry(entry)

    schedule = tuple(merged.values())
    _RACE_SCHEDULE_CACHE[cache_key] = schedule
    return schedule


def race_demand_date(entry: RaceDemand, now: Optional[datetime] = None) -> date:
    base_now = now or current_jst()
    target = date(entry.year or base_now.year, entry.month, entry.day)
    if entry.year is not None:
        return target
    delta = (target - base_now.date()).days
    if delta < -180:
        target = date(base_now.year + 1, entry.month, entry.day)
    elif delta > 210:
        target = date(base_now.year - 1, entry.month, entry.day)
    return target


def days_until_race(entry: RaceDemand, now: Optional[datetime] = None) -> int:
    base_now = now or current_jst()
    return (race_demand_date(entry, base_now) - base_now.date()).days


def jst_at(target_date: date, hour: int, minute: int) -> datetime:
    return datetime(target_date.year, target_date.month, target_date.day, hour, minute, tzinfo=JST)


def preview_deadline_at(entry: RaceDemand, now: Optional[datetime] = None) -> datetime:
    base_now = now or current_jst()
    race_date = race_demand_date(entry, base_now)
    if is_jra_grade_entry(entry):
        if race_date.weekday() in {5, 6}:
            deadline_date = race_date - timedelta(days=race_date.weekday() - 4)
        else:
            deadline_date = race_date - timedelta(days=2)
        return jst_at(deadline_date, CENTRAL_DRAW_READY_HOUR, CENTRAL_DRAW_READY_MINUTE)
    return jst_at(race_date - timedelta(days=2), NAR_PREVIEW_READY_HOUR, NAR_PREVIEW_READY_MINUTE)


def result_review_deadline_at(entry: RaceDemand, now: Optional[datetime] = None) -> datetime:
    base_now = now or current_jst()
    race_date = race_demand_date(entry, base_now)
    return jst_at(race_date, CENTRAL_RESULT_READY_HOUR, CENTRAL_RESULT_READY_MINUTE)


def preview_deadline_status(entry: RaceDemand, days_to_race: int, now: Optional[datetime] = None) -> str:
    if days_to_race < 0:
        return ""
    base_now = now or current_jst()
    deadline = preview_deadline_at(entry, base_now)
    if base_now < deadline:
        return ""
    return "missed_preview" if base_now.date() > deadline.date() else "due_preview"


def result_review_is_due(entry: RaceDemand, days_to_race: int, now: Optional[datetime] = None) -> bool:
    if not is_jra_grade_entry(entry):
        return False
    _before_days, after_days = focus_window()
    if days_to_race > 0 or days_to_race < -after_days:
        return False
    return (now or current_jst()) >= result_review_deadline_at(entry, now)


def focus_window() -> Tuple[int, int]:
    before = parse_positive_int(os.environ.get("KEIBA_NEWS_RACE_WINDOW_BEFORE_DAYS"), 21)
    after = parse_positive_int(os.environ.get("KEIBA_NEWS_RACE_WINDOW_AFTER_DAYS"), 3)
    return before, after


def is_in_focus_window(days_to_race: int) -> bool:
    before, after = focus_window()
    return -after <= days_to_race <= before


def race_window_score(days_to_race: Optional[int]) -> float:
    if days_to_race is None:
        return 0
    if not is_in_focus_window(days_to_race):
        return -70
    if 0 <= days_to_race <= 3:
        return 34
    if 4 <= days_to_race <= 7:
        return 28
    if 8 <= days_to_race <= 14:
        return 18
    if 15 <= days_to_race <= 21:
        return 12
    if days_to_race < 0:
        return 12
    return 10


def normalize_race_alias(value: str) -> str:
    return normalize_key(value).replace("ステークス", "s").replace("スプリント", "s")


def find_race_demand(
    text: str,
    race_name: str = "",
    schedule: Optional[Sequence[RaceDemand]] = None,
) -> Optional[RaceDemand]:
    haystack = normalize_race_alias(f"{race_name} {text}")
    if not haystack:
        return None

    alias_rows: List[Tuple[str, RaceDemand]] = []
    for entry in schedule or available_race_demands():
        for alias in (entry.name, *entry.aliases):
            alias_key = normalize_race_alias(alias)
            if alias_key:
                alias_rows.append((alias_key, entry))

    race_name_key = normalize_race_alias(race_name)
    text_key = normalize_race_alias(text)

    # 1. 完全一致を先に見る。日程由来の候補は race_name が日程の行の名前そのものなので、
    #    「マイルチャンピオンシップ南部杯」が「マイルチャンピオンシップ」の行に化けない。
    for exact_key in (race_name_key, text_key):
        if not exact_key:
            continue
        for alias_key, entry in alias_rows:
            if alias_key == exact_key:
                return entry

    # 2. 含む一致は、いちばん長く合う別名の行を選ぶ（同じ長さなら日程の並びで先の行）。
    #    取り出し済みの race_name の中を先に見て、無ければニュースの文の全体から探す。
    for scope in (race_name_key, haystack):
        if not scope:
            continue
        best_entry: Optional[RaceDemand] = None
        best_length = 0
        for alias_key, entry in alias_rows:
            if len(alias_key) > best_length and alias_key in scope:
                best_entry = entry
                best_length = len(alias_key)
        if best_entry is not None:
            return best_entry
    return None


def focus_races(
    now: Optional[datetime] = None,
    schedule: Optional[Sequence[RaceDemand]] = None,
) -> List[Tuple[RaceDemand, int]]:
    base_now = now or current_jst()
    entries: List[Tuple[RaceDemand, int]] = []
    for entry in schedule or available_race_demands(base_now):
        days = days_until_race(entry, base_now)
        if is_in_focus_window(days):
            entries.append((entry, days))
    entries.sort(
        key=lambda item: (
            grade_priority_rank(item[0].grade),
            -(item[0].base_score + race_window_score(item[1])),
            abs(item[1]),
            race_demand_date(item[0], base_now),
            item[0].name,
        )
    )
    return entries


def detect_search_intent(title: str, content: str = "", query: str = "") -> Tuple[str, str, int]:
    ranked: List[Tuple[float, str, str, int]] = []
    for key, label, pattern, score in SEARCH_INTENT_RULES:
        title_hits = len(pattern.findall(title))
        content_hits = len(pattern.findall(content))
        query_hits = len(pattern.findall(query))
        if title_hits + content_hits + query_hits == 0:
            continue

        # 検索クエリに含めた語だけで記事テーマを決めると、先頭クエリの
        # 「枠順」「追い切り」に全件が吸い寄せられる。タイトルと本文を重くする。
        weighted = score + title_hits * 9 + content_hits * 3 + query_hits * 0.5
        if title_hits + content_hits == 0:
            weighted -= 18
        ranked.append((weighted, key, label, score))

    if not ranked:
        return "race_profile", "レース条件・コース", 16
    ranked.sort(key=lambda item: (-item[0], -item[3], item[1]))
    _, key, label, score = ranked[0]
    return key, label, score


def race_phase(days_to_race: int) -> str:
    if days_to_race < 0:
        return "post_race"
    if days_to_race == 0:
        return "race_day"
    if days_to_race <= 2:
        return "final_48h"
    if days_to_race <= 5:
        return "race_week"
    if days_to_race <= 10:
        return "field_building"
    return "early_preview"


def query_intents_for_race(entry: RaceDemand, days_to_race: int) -> List[str]:
    phase = race_phase(days_to_race)
    is_local = entry.source_kind == "nar" or entry.venue in NAR_VENUES or entry.grade.startswith("Jpn")

    if phase == "post_race":
        return ["result_review"]
    if phase == "race_day":
        intents = ["field_analysis", "track_condition", "waku", "stable_comment"]
    elif phase == "final_48h":
        intents = ["field_analysis", "track_condition", "stable_comment", "waku", "training"]
    elif phase == "race_week":
        intents = ["field_analysis", "previous_run", "stable_comment", "track_condition", "training"]
    elif phase == "field_building":
        intents = ["field_analysis", "race_profile", "previous_run", "entries", "jockey_change"]
    else:
        intents = ["race_profile", "past_trends", "field_analysis", "entries", "previous_run"]

    if is_local and "local_matchup" not in intents:
        intents.insert(1, "local_matchup")
    return intents


def intent_has_source_evidence(intent: str, title: str, content: str) -> bool:
    for key, _label, pattern, _score in SEARCH_INTENT_RULES:
        if key == intent:
            return bool(pattern.search(f"{title} {content}"))
    return False


def normalize_intent_for_race_phase(
    intent: str,
    days_to_race: Optional[int],
    title: str,
    content: str,
) -> Optional[str]:
    if days_to_race is None:
        return intent

    if days_to_race < 0:
        return "result_review" if intent_has_source_evidence("result_review", title, content) else None

    # 開催前に検索結果の「結果」「優勝」などを拾った場合、それは前年以前の
    # レース結果であり、当年レースの回顧として扱ってはいけない。
    # 過去結果は今年の条件と照合する材料として「過去傾向」へ変換する。
    if intent == "result_review":
        return "past_trends"

    # 枠順・追い切りは、検索クエリに語があるだけでは主題にしない。
    # 開催が近く、かつ取得ソース自体に明示された場合だけ採用する。
    if intent == "waku":
        if days_to_race > 4 or not intent_has_source_evidence("waku", title, content):
            return "field_analysis"
    if intent == "training":
        if days_to_race > 5 or not intent_has_source_evidence("training", title, content):
            return "previous_run"
    return intent


def infer_target_year(title: str, demand: Optional[RaceDemand]) -> str:
    year_match = re.search(r"20\d{2}", title)
    if year_match:
        return year_match.group(0)
    if demand:
        return str(race_demand_date(demand).year)
    return str(current_jst().year)


def detect_angle_label(search_intent: str, title: str, content: str = "", query: str = "") -> str:
    if search_intent == "waku":
        source_text = f"{title} {content}"
        if DRAW_PRE_ANNOUNCEMENT_PATTERN.search(source_text):
            return "枠順発表前"
        if DRAW_CONFIRMED_PATTERN.search(source_text):
            return "枠順発表後"
        return "枠順発表前"

    joined = f"{title} {content} {query}"
    for label, pattern in ANGLE_RULES_BY_INTENT.get(search_intent, []):
        if pattern.search(joined):
            return label
    return keyword_label_for_intent(search_intent, "")


def make_topic_key(
    race_name: str,
    title: str,
    search_intent: str,
    demand: Optional[RaceDemand],
    angle_label: str = "",
) -> str:
    year = infer_target_year(title, demand)
    base = race_name or (demand.name if demand else title)
    angle = angle_label or keyword_label_for_intent(search_intent, "")
    return normalize_key(f"{base}{year}:{search_intent}:{angle}")


def recent_news_history(days: int) -> List[Dict[str, Any]]:
    cutoff = current_jst() - timedelta(days=days)
    recent: List[Dict[str, Any]] = []
    for item in load_json_array(NEWS_HISTORY_PATH):
        created_at = str(item.get("created_at") or "")
        try:
            parsed = datetime.fromisoformat(created_at)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=JST)
        except ValueError:
            continue
        if parsed.astimezone(JST) >= cutoff:
            recent.append(item)
    return recent


def sentence_split(content: str) -> List[str]:
    normalized = content.replace("\r\n", "\n")
    parts = re.split(r"。|\n", normalized)
    return [compact_text(part, 180) for part in parts if len(part.strip()) >= 18]


def extract_allowed_claims(content: str) -> List[str]:
    claims: List[str] = []
    for sentence in sentence_split(content):
        if SOURCE_METRIC_REJECT_PATTERN.search(sentence):
            continue
        if len(sentence) < 18:
            continue
        claims.append(sentence)
        if len(claims) >= 4:
            break
    return claims


def extract_race_name(title: str) -> str:
    match = RACE_NAME_PATTERN.search(title)
    if not match:
        return ""
    race_name = match.group(1)
    race_name = re.sub(r"^(?:JRA|NAR|地方競馬|競馬)", "", race_name).strip()
    return race_name[:24]


def extract_race_name_from_text(title: str, content: str = "") -> str:
    race_name = extract_race_name(title) or extract_race_name(content)
    demand = find_race_demand(f"{title} {content}", race_name)
    if demand:
        return demand.name
    return race_name


def load_json_array(path: str) -> List[Dict[str, Any]]:
    if not os.path.exists(path):
        return []
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except Exception:
        return []


def load_existing_article_keywords() -> Set[str]:
    keywords: Set[str] = set()
    if not os.path.exists(ARTICLES_DIR):
        return keywords

    for filepath in glob.glob(os.path.join(ARTICLES_DIR, "*.md")):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            if not content.startswith("---"):
                continue
            frontmatter = content.split("---", 2)[1]
            is_draft = any(
                line.strip().lower() == "draft: true"
                for line in frontmatter.splitlines()
            )
            if is_draft:
                continue
            for line in frontmatter.splitlines():
                if line.strip().startswith("target_keyword:"):
                    keyword = line.split(":", 1)[1].strip().strip("\"'")
                    if keyword:
                        keywords.add(keyword)
                    break
        except Exception:
            continue
    return keywords


def frontmatter_fields(frontmatter: str) -> Dict[str, str]:
    fields: Dict[str, str] = {}
    for raw_line in frontmatter.splitlines():
        match = re.match(r"^([A-Za-z0-9_]+):\s*(.*)$", raw_line.strip())
        if not match:
            continue
        value = match.group(2).strip().strip("\"'")
        fields[match.group(1)] = value
    return fields


def grade_race_stage_key(identity_key: str, season_year: str, stage: str) -> str:
    if not identity_key or not season_year or not stage:
        return ""
    return f"{normalize_key(identity_key)}:{season_year}:{stage}"


def infer_stage_key_year(fields: Dict[str, Any]) -> str:
    for key in ("season_year", "scheduled_race_date", "race_date", "date", "article_published_time"):
        raw = str(fields.get(key) or "").strip().strip("\"'")
        year_match = re.search(r"20\d{2}", raw)
        if year_match:
            return year_match.group(0)
    return str(current_jst().year)


def normalize_update_stage(value: Any) -> str:
    stage = str(value or "").strip()
    return {
        "one_week_before": "race_week",
        "eve_update": "final_48h",
        "result_review": "post_race",
    }.get(stage, stage)


def milestones_from_fields(fields: Dict[str, Any]) -> Set[str]:
    raw_history = fields.get("schedule_milestones")
    if isinstance(raw_history, (list, tuple, set)):
        values = [str(value).strip() for value in raw_history]
    else:
        values = re.split(r"\s*,\s*", str(raw_history or ""))
    milestones = {value for value in values if value}

    current = str(fields.get("schedule_milestone") or "").strip()
    if current:
        milestones.add(current)
    if milestones:
        return milestones

    # 旧記事は現在段階だけを最低限の履歴として扱う。
    stage = normalize_update_stage(fields.get("update_stage"))
    fallback = {
        "field_building": INITIAL_STAGE_KEY,
        "race_week": RACE_WEEK_STAGE_KEY,
        "draw_confirmed": DRAW_CONFIRMED_STAGE_KEY,
        "final_48h": FINAL_48H_STAGE_KEY,
        "race_morning": RACE_MORNING_STAGE_KEY,
        "post_race": POST_RACE_STAGE_KEY,
    }.get(stage)
    return {fallback} if fallback else set()


def grade_race_stage_keys_from_fields(fields: Dict[str, Any]) -> Set[str]:
    text_value = " ".join(
        str(fields.get(key) or "")
        for key in ("target_keyword", "title", "description", "race_name", "calendar_race")
    )
    entity_type = str(fields.get("entity_type") or "").strip()
    entity_key = str(fields.get("entity_key") or "").strip()
    race_name = extract_race_name_from_text(text_value)
    if not entity_key:
        entity_key = grade_race_entity_key(race_name) if race_name else grade_race_entity_key_from_text(text_value)
    if not entity_key and race_name:
        entity_key = normalize_race_alias(race_name)
    if entity_type != "grade_race" and not grade_race_entity_key_from_text(text_value) and not entity_key:
        return set()

    season_year = infer_stage_key_year(fields)
    return {
        key
        for milestone in milestones_from_fields(fields)
        if (key := grade_race_stage_key(entity_key, season_year, milestone))
    }


def load_existing_grade_race_stage_keys() -> Set[str]:
    keys: Set[str] = set()
    if not os.path.exists(ARTICLES_DIR):
        return keys

    for filepath in glob.glob(os.path.join(ARTICLES_DIR, "*.md")):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                content = f.read()
            if not content.startswith("---"):
                continue
            frontmatter = content.split("---", 2)[1]
            is_draft = any(
                line.strip().lower() == "draft: true"
                for line in frontmatter.splitlines()
            )
            if is_draft:
                continue
            keys.update(grade_race_stage_keys_from_fields(frontmatter_fields(frontmatter)))
        except Exception:
            continue
    return keys


def load_pending_order_keywords() -> Set[str]:
    keywords: Set[str] = set()
    if not os.path.exists(WRITE_ORDERS_DIR):
        return keywords

    for filepath in glob.glob(os.path.join(WRITE_ORDERS_DIR, "*.json")):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                order = json.load(f)
            keyword = order.get("target_keyword")
            if keyword:
                keywords.add(str(keyword))
        except Exception:
            continue
    return keywords


def load_pending_grade_race_stage_keys() -> Set[str]:
    keys: Set[str] = set()
    if not os.path.exists(WRITE_ORDERS_DIR):
        return keys

    for filepath in glob.glob(os.path.join(WRITE_ORDERS_DIR, "*.json")):
        try:
            with open(filepath, "r", encoding="utf-8") as f:
                order = json.load(f)
            if not isinstance(order, dict):
                continue
            ref = order.get("reference_data") if isinstance(order.get("reference_data"), dict) else {}
            fields: Dict[str, Any] = {**ref, **order}
            keys.update(grade_race_stage_keys_from_fields(fields))
        except Exception:
            continue
    return keys


def load_known_topic_keys() -> Set[str]:
    known: Set[str] = set()

    for item in load_json_array(POSTED_HISTORY_PATH):
        for key in (item.get("target_keyword"), item.get("title"), item.get("news_topic_key")):
            if key:
                known.add(normalize_key(str(key)))

    recent_history_days = parse_positive_int(os.environ.get("KEIBA_NEWS_RECENT_TOPIC_DEDUP_DAYS"), 2)
    for item in recent_news_history(recent_history_days):
        for key in (item.get("topic_key"), item.get("target_keyword"), item.get("source_url")):
            if key:
                known.add(normalize_key(str(key)))

    for keyword in load_existing_article_keywords() | load_pending_order_keywords():
        known.add(normalize_key(keyword))

    return known


def schedule_source_url(entry: RaceDemand, now: Optional[datetime] = None) -> str:
    if entry.source_url:
        return entry.source_url
    base_now = now or current_jst()
    if str(entry.source_kind).startswith("jra"):
        return f"https://www.jra.go.jp/datafile/seiseki/replay/{base_now.year}/jyusyo.html"
    return "https://www.keiba.go.jp/"


def has_confirmed_official_schedule_facts(entry: RaceDemand, now: Optional[datetime] = None) -> bool:
    """LLMなし定型記事に必要な公式日程の4項目がそろう場合だけTrue。"""
    # 現時点で自動公開できるのは、この実行でJRA公式日程を解析したentryだけ。
    # 内蔵・ローカル日程とnetkeiba由来の地方日程は、公式URLへ置換して扱わない。
    source_kind = str(entry.source_kind or "").lower()
    if source_kind not in {"jra", "nar_official_pdf"}:
        return False
    if not all((entry.venue.strip(), entry.distance.strip(), entry.conditions.strip())):
        return False
    source_url = schedule_source_url(entry, now)
    parsed_url = urlparse(source_url)
    try:
        has_port = parsed_url.port is not None
    except ValueError:
        return False
    if parsed_url.scheme != "https" or parsed_url.username or parsed_url.password or has_port:
        return False
    host = (parsed_url.hostname or "").lower()
    if source_kind == "jra":
        return host == "www.jra.go.jp" and f"/{race_demand_date(entry, now).year}/" in source_url
    expected_url = NAR_OFFICIAL_HEAVYPRIZE_URL.format(
        year=race_demand_date(entry, now).year,
        month=entry.month,
    )
    return source_url == expected_url and host == "www.keiba.go.jp"


def seo_keywords_for_grade_race(
    entry: RaceDemand,
    scheduled_date: date,
    update_stage: str,
    *,
    has_predictions: bool = False,
    result_confirmed: bool = False,
) -> List[str]:
    year = str(scheduled_date.year)
    keywords = [
        f"{entry.name}{year}",
        f"{entry.name} {year}",
        entry.name,
    ]
    if entry.grade:
        keywords.append(f"{entry.name} {normalize_grade_label(entry.grade)}")
    if entry.venue:
        keywords.append(f"{entry.name} {entry.venue}")
        keywords.append(f"{entry.venue}競馬場")
    if entry.distance:
        keywords.append(f"{entry.name} {entry.distance}")
        if entry.venue:
            keywords.append(f"{entry.venue}{entry.distance} 傾向")
        keywords.append(f"{entry.distance} 傾向")
    if update_stage == "post_race" and result_confirmed:
        keywords.extend([f"{entry.name} 結果", f"{entry.name} 回顧", f"{entry.name}{year} 結果"])
    else:
        if has_predictions:
            # 上限（18件）で落ちないように先に入れる。後ろに置くと、レース直前の段階で「AI予想」が切れていた。
            keywords.append(f"{entry.name} AI予想")
        keywords.extend([f"{entry.name} 開催日", f"{entry.name} 出走予定", f"{entry.name} コース傾向"])
        if update_stage in {"race_week", "draw_confirmed", "final_48h", "race_morning"}:
            keywords.extend([f"{entry.name} 登録馬", f"{entry.name} 比較データ"])
        if update_stage in {"draw_confirmed", "final_48h", "race_morning"}:
            keywords.extend([f"{entry.name} 枠順", f"{entry.name} 出馬表", f"{entry.name}{year} 枠順確定"])
        if update_stage in {"final_48h", "race_morning"}:
            keywords.extend([f"{entry.name} 展開", f"{entry.name} 脚質", f"{entry.name} 馬場"])
        if update_stage == "race_morning":
            keywords.append(f"{entry.name} 当日")
        if has_predictions:
            keywords.extend([f"{entry.name} AI分析", f"{entry.name} AI予想"])
    deduped: List[str] = []
    seen: Set[str] = set()
    for keyword in keywords:
        normalized = normalize_key(keyword)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        deduped.append(keyword)
        if len(deduped) >= 18:
            break
    return deduped


def query_intents_for_update_stage(
    update_stage: str,
    *,
    has_predictions: bool = False,
    result_confirmed: bool = False,
) -> List[str]:
    if update_stage == "post_race" and result_confirmed:
        return ["race_year", "result", "review", "course"]
    intents = ["race_year", "schedule", "venue", "course", "entries", "past_trends"]
    if update_stage in {"race_week", "draw_confirmed", "final_48h", "race_morning"}:
        intents.extend(["registered_field", "comparison"])
    if update_stage in {"draw_confirmed", "final_48h", "race_morning"}:
        intents.extend(["draw", "race_card"])
    if update_stage in {"final_48h", "race_morning"}:
        intents.extend(["pace", "running_style", "track_condition"])
    if update_stage == "race_morning":
        intents.append("race_morning")
    if has_predictions:
        intents.append("ai_analysis")
    return list(dict.fromkeys(intents))


def grade_race_target_keyword(
    race_name: str,
    year: Any,
    update_stage: str,
    search_intent: str,
    *,
    has_predictions: bool = False,
) -> str:
    """公式日程から作る重賞の注文の、検索の語（target_keyword）を決める（2026-10-02）。

    決まり（AGENTS.md）：予測がない段階では「AI予想」を、馬番・枠番がない段階では「枠順」を、
    確定着順がない段階では「結果」を使わない。
    - 予測がある段階：「<レース名><年> AI予想 …」。7月に読まれた記事は題に「AI予想」があり、
      「<レース名> 予想」で探す人に届いていた。予測がある段階だけ、この形にする。
    - 予測がない段階：「<レース名><年> 過去データ …」。「予想」を名乗らない。
      書く側は、枠順の前の題に「出走予定」「比較データ」を使わない決まりなので、ここでも使わない。
    - field_building は予測があっても「過去データ」の形にする。この段階の注文は、
      公式の事実だけの定型記事になることがあり、そこには予測が入らないため。
    - 段階ごとに違う語にする。書く側は、既存記事とまったく同じ語の注文を重複として飛ばすため。
    当てはまる形がないときは空文字を返す（呼ぶ側は元の語をそのまま使う）。
    """
    head = f"{race_name}{year}"
    if search_intent == "result_review":
        return f"{head} 結果 回顧"
    if search_intent == "waku" and update_stage == "draw_confirmed":
        return f"{head} AI予想 枠順確定後" if has_predictions else f"{head} 枠順確定後 確認ポイント"
    if update_stage == "field_building":
        return f"{head} 過去データ コース傾向 開催概要"
    if update_stage == "race_week":
        return f"{head} AI予想 過去データ" if has_predictions else f"{head} 過去データ 傾向 レース条件"
    if update_stage == "final_48h":
        return f"{head} AI予想 枠順確定後 最終確認" if has_predictions else f"{head} 枠順確定後 最終確認"
    if update_stage == "race_morning":
        return f"{head} AI予想 当日 馬場" if has_predictions else f"{head} 当日 馬場 確認ポイント"
    return ""


def schedule_backfill_candidate(
    entry: RaceDemand,
    days_to_race: int,
    now: Optional[datetime] = None,
    search_intent_override: str = "",
    update_stage: str = "",
    deadline_status: str = "",
    schedule_milestone: str = "",
) -> TopicCandidate:
    base_now = now or current_jst()
    scheduled_date = race_demand_date(entry, base_now)
    intents = query_intents_for_race(entry, days_to_race)
    if search_intent_override:
        intents = [search_intent_override]
    search_intent = intents[0] if intents else "race_profile"
    search_intent_label = KEYWORD_LABEL_BY_INTENT.get(search_intent, "レース条件")
    if search_intent == "waku":
        search_intent_label = "枠順"
    source_url = schedule_source_url(entry, base_now)
    distance_text = f"、{entry.distance}" if entry.distance else ""
    conditions_text = f"、{entry.conditions}" if entry.conditions else ""
    if search_intent == "result_review":
        claim = (
            f"{entry.name}は{scheduled_date.isoformat()}に{entry.venue or '開催競馬場'}で"
            f"行われた{entry.grade}競走{distance_text}{conditions_text}。UMA-FREE内の結果データ反映後に回顧する。"
        )
    else:
        claim = (
            f"{entry.name}は{scheduled_date.isoformat()}に{entry.venue or '開催競馬場'}で"
            f"行われる{entry.grade}競走{distance_text}{conditions_text}。"
        )
    source_type = classify_source_type(source_url)
    score = float(130 + entry.base_score + race_window_score(days_to_race) - grade_priority_rank(entry.grade))
    card = SourceCard(
        title=f"{entry.name} {scheduled_date.isoformat()} 開催日程",
        url=source_url,
        content=claim,
        query=f"{entry.name} {scheduled_date.year} 公式日程",
        source_name=hostname(source_url),
        source_type=source_type,
        score=score,
        fetched_at=base_now.isoformat(),
        allowed_claims=[claim],
    )
    if search_intent == "waku":
        search_angle_label = "枠順発表後" if update_stage == "draw_confirmed" else "枠順発表前"
    elif search_intent == "result_review":
        search_angle_label = "結果回顧"
    else:
        search_angle_label = search_intent_label
    topic_key = make_topic_key(
        entry.name,
        card.title,
        search_intent,
        entry,
        search_angle_label,
    )
    target_keyword = make_target_keyword(
        card,
        entry.name,
        search_intent,
        search_intent_label,
        search_angle_label,
        entry,
    )
    # 候補の時点では予測の有無がまだ分からないので、予測なしの形にしておく。
    # 注文を作る所（build_write_orders_node）で、予測の有無を見て決め直す。
    target_keyword = grade_race_target_keyword(
        entry.name,
        scheduled_date.year,
        update_stage,
        search_intent,
    ) or target_keyword
    if not update_stage:
        if search_intent == "result_review":
            update_stage = "post_race"
        elif search_intent == "waku":
            update_stage = "draw_confirmed"
        elif days_to_race == 0:
            update_stage = "race_morning"
        elif days_to_race <= 2:
            update_stage = "final_48h"
        elif days_to_race <= 7:
            update_stage = "race_week"
        else:
            update_stage = "field_building"
    if not schedule_milestone:
        schedule_milestone = {
            "field_building": INITIAL_STAGE_KEY,
            "race_week": RACE_WEEK_STAGE_KEY,
            "draw_confirmed": DRAW_CONFIRMED_STAGE_KEY,
            "final_48h": FINAL_48H_STAGE_KEY,
            "race_morning": RACE_MORNING_STAGE_KEY,
            "post_race": POST_RACE_STAGE_KEY,
            "result_review": POST_RACE_STAGE_KEY,
        }.get(update_stage, "")
    seo_keywords = seo_keywords_for_grade_race(entry, scheduled_date, update_stage)
    status_reason = {
        "due_preview": "重賞カレンダー締切到達",
        "missed_preview": "2日前超過の未生成チェック",
        "due_result_review": "中央重賞の結果反映後チェック",
    }.get(deadline_status, "公式日程から補完")
    return TopicCandidate(
        topic_key=topic_key,
        target_keyword=target_keyword,
        title_seed=card.title,
        article_type="race_update",
        theme_cluster="race_update",
        search_intent=search_intent,
        search_intent_label=search_intent_label,
        search_angle_label=search_angle_label,
        score=card.score + 50,
        reason=(
            f"{status_reason} / レース名検出: {entry.name} / "
            f"検索意図: {search_intent_label} / 開催接近: {days_to_race}日"
        ),
        race_name=entry.name,
        calendar_race=entry.name,
        days_to_race=days_to_race,
        source_cards=[card],
        is_schedule_backfill=True,
        update_stage=update_stage,
        deadline_status=deadline_status,
        schedule_milestone=schedule_milestone,
        order_priority=grade_calendar_priority(entry.grade, deadline_status),
        seo_keywords=seo_keywords,
    )


def build_queries_node(state: WorkflowState) -> WorkflowState:
    now = current_jst()
    year = now.year
    custom_queries = parse_csv_env("KEIBA_NEWS_CUSTOM_QUERIES", [])
    if custom_queries:
        state.queries = custom_queries
        return state

    queries: List[str] = []
    max_focus_races = min(parse_positive_int(os.environ.get("KEIBA_NEWS_MAX_FOCUS_RACES"), 4), 6)
    focus_entries = focus_races(now)[:max_focus_races]
    max_queries = min(parse_positive_int(os.environ.get("KEIBA_NEWS_MAX_QUERIES_PER_RUN"), 8), 12)
    intent_caps = {
        "waku": 1,
        "training": 1,
        "track_condition": 2,
        "result_review": 2,
    }
    intent_counts: Dict[str, int] = {}

    # 1巡目で各レースに1クエリずつ配り、2巡目以降で深掘りする。
    # これにより上位レースの枠順・追い切りだけで上限を使い切らない。
    for round_index in range(3):
        for race, days in focus_entries:
            available_intents = query_intents_for_race(race, days)
            chosen_intent = ""
            for intent in available_intents[round_index:]:
                cap = intent_caps.get(intent, max_queries)
                if intent_counts.get(intent, 0) >= cap:
                    continue
                chosen_intent = intent
                break
            if not chosen_intent:
                continue

            intent_counts[chosen_intent] = intent_counts.get(chosen_intent, 0) + 1
            primary_alias = race.aliases[0] if race.aliases else race.name
            intent_words = QUERY_TERMS_BY_INTENT[chosen_intent]
            source_hint = "地方競馬 公式 競馬ニュース" if race.source_kind == "nar" else "JRA 公式 競馬ニュース"
            queries.append(f"{primary_alias} {year} {intent_words} {source_hint}")
            if len(queries) >= max_queries:
                break
        if len(queries) >= max_queries:
            break

    queries.extend(template.format(year=year) for template in QUERY_TEMPLATES)

    deduped: List[str] = []
    seen: Set[str] = set()
    for query in queries:
        key = normalize_key(query)
        if key in seen:
            continue
        seen.add(key)
        deduped.append(query)
        if len(deduped) >= max_queries:
            break

    state.queries = deduped
    return state


def tavily_search(query: str, include_domains: List[str], max_results: int, days: int) -> Dict[str, Any]:
    api_key = os.environ.get("TAVILY_API_KEY")
    if not api_key:
        raise RuntimeError("TAVILY_API_KEY is not set.")

    response = requests.post(
        "https://api.tavily.com/search",
        headers={
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json",
        },
        json={
            "query": query,
            "search_depth": "advanced",
            "topic": "news",
            "days": days,
            "max_results": max_results,
            "include_answer": False,  # answerは未使用のため要求しない
            "include_raw_content": False,
            "include_images": False,
            "include_domains": include_domains,
        },
        timeout=45,
    )
    if not response.ok:
        raise RuntimeError(f"Tavily search failed: {response.status_code} {response.text[:160]}")
    return response.json()


def fetch_tavily_node(state: WorkflowState) -> WorkflowState:
    if os.environ.get("KEIBA_NEWS_TAVILY_ENABLED", "true").lower() in {"0", "false", "no"}:
        state.issues.append("Tavily search is disabled. Official schedule coverage continues.")
        return state
    if not os.environ.get("TAVILY_API_KEY"):
        state.issues.append("TAVILY_API_KEY is not set. News topic planner skipped.")
        return state

    include_domains = parse_csv_env("KEIBA_NEWS_INCLUDE_DOMAINS", DEFAULT_INCLUDE_DOMAINS)
    max_results = min(parse_positive_int(os.environ.get("KEIBA_NEWS_MAX_RESULTS_PER_QUERY"), 5), 8)
    days = min(parse_positive_int(os.environ.get("KEIBA_NEWS_LOOKBACK_DAYS"), 7), 30)
    sleep_seconds = float(os.environ.get("KEIBA_NEWS_REQUEST_SLEEP_SECONDS", "1.0"))

    for query in state.queries:
        try:
            response = tavily_search(query, include_domains, max_results, days)
            for result in response.get("results", []) or []:
                if isinstance(result, dict):
                    result["_query"] = query
                    state.raw_results.append(result)
            time.sleep(max(0.0, sleep_seconds))
        except Exception as exc:
            state.issues.append(f"Tavily query failed: {query} / {exc}")
    return state


def score_source(title: str, content: str, url_value: str) -> float:
    source_type = classify_source_type(url_value)
    score = 0.0
    if source_type == "official":
        score += 35
    elif source_type == "trusted_media":
        score += 18
    else:
        score -= 30

    joined = f"{title} {content}"
    race_name = extract_race_name_from_text(title, content)
    demand = find_race_demand(joined, race_name)
    intent_key, _intent_label, intent_score = detect_search_intent(title, content)

    if HIGH_VALUE_TOPIC_PATTERN.search(joined):
        score += 24
    if re.search(r"開催|日程|コース|距離|出走予定|出走馬|登録馬|前走|結果|回顧|交流重賞", joined):
        score += 16
    if re.search(r"枠順|追い切り|調教", joined):
        score += 5
    if re.search(r"G1|G2|G3|Ｇ１|Ｇ２|Ｇ３|重賞", joined):
        score += 12
    score += intent_score
    if demand:
        days = days_until_race(demand)
        score += demand.base_score + race_window_score(days)
        if days < 0 and intent_key != "result_review":
            score -= 55
        if intent_key == "waku" and days > 4:
            score -= 24
        if intent_key == "training" and days > 5:
            score -= 20
    elif race_name:
        score -= 18
    if re.search(r"予想|買い目|的中|オッズ", joined):
        score -= 8
    if len(content) >= 120:
        score += 6
    return score


def filter_sources_node(state: WorkflowState) -> WorkflowState:
    seen_urls: Set[str] = set()
    min_score = float(os.environ.get("KEIBA_NEWS_MIN_SOURCE_SCORE", "28"))

    for result in state.raw_results:
        title = compact_text(str(result.get("title") or ""), 140)
        url_value = str(result.get("url") or "").strip()
        content = compact_text(str(result.get("content") or ""), 560)
        query = str(result.get("_query") or "")
        if not title or not url_value or not content or url_value in seen_urls:
            continue
        seen_urls.add(url_value)

        source_type = classify_source_type(url_value)
        if source_type == "other":
            continue

        allowed_claims = extract_allowed_claims(content)
        if not allowed_claims:
            continue

        source_score = score_source(title, content, url_value)
        if source_score < min_score:
            continue

        state.source_cards.append(
            SourceCard(
                title=title,
                url=url_value,
                content=content,
                query=query,
                source_name=hostname(url_value),
                source_type=source_type,
                score=source_score,
                fetched_at=state.fetched_at,
                allowed_claims=allowed_claims,
            )
        )

    state.source_cards.sort(key=lambda card: card.score, reverse=True)
    return state


def keyword_label_for_intent(search_intent: str, search_intent_label: str) -> str:
    return KEYWORD_LABEL_BY_INTENT.get(search_intent, search_intent_label or "AI予想")


def make_target_keyword(
    card: SourceCard,
    race_name: str,
    search_intent: str,
    search_intent_label: str,
    search_angle_label: str,
    demand: Optional[RaceDemand],
) -> str:
    title = re.sub(r"【[^】]+】|\[[^\]]+]", "", card.title).strip()
    year = infer_target_year(title, demand)
    keyword_label = search_angle_label or keyword_label_for_intent(search_intent, search_intent_label)

    if race_name:
        if search_intent == "result_review":
            return f"{race_name}{year} 結果 回顧"
        if search_intent == "ai_prediction":
            return f"{race_name}{year} AI予想"
        if search_intent in {
            "waku",
            "entries",
            "training",
            "race_profile",
            "field_analysis",
            "past_trends",
            "local_matchup",
            "result_review",
            "previous_run",
            "stable_comment",
            "track_condition",
            "jockey_change",
            "sns_buzz",
            "schedule",
        }:
            return f"{race_name}{year} {keyword_label} 確認ポイント"
        return f"{race_name}{year} {keyword_label} AI予想"

    normalized_title = re.sub(r"\s+", " ", title)
    normalized_title = re.sub(r"https?://\S+", "", normalized_title)
    normalized_title = normalized_title[:30].strip(" 、。-_|｜")
    return f"{normalized_title} 確認ポイント"


OFF_TOPIC_NEWS_PATTERN = re.compile(
    r"陸上|駅伝|マラソン|サッカー|野球|バスケット|テニス|ゴルフ|芸能|ドラマ|映画"
)
BEGINNER_TOPIC_PATTERN = re.compile(
    r"出馬表|オッズ|馬券(?:種類|の買い方)?|競馬用語|控除率|パドック|馬場状態|脚質|枠順の見方"
)


def extract_venue_from_text(text: str) -> str:
    for venue in sorted(VENUE_SLUGS, key=len, reverse=True):
        if venue in text:
            return venue
    return ""


def extract_jockey_from_text(text: str) -> str:
    match = re.search(r"([一-龯々ヶァ-ヴー]{2,8})騎手", text)
    return match.group(1) if match else ""


def new_articles_limited_to_grade_races() -> bool:
    """新しい記事を重賞だけにする印（KEIBA_ARTICLE_SCOPE=grade_race）が立っているか。"""
    return os.environ.get("KEIBA_ARTICLE_SCOPE", "").strip().lower() == "grade_race"


def classify_publishable_generic_topic(
    cards: List[SourceCard],
    search_intent: str,
) -> Optional[Tuple[str, str, str]]:
    """一般候補を競馬固有の記事型へ寄せ、根拠の薄い話題は公開候補にしない。"""
    joined = " ".join(f"{card.title} {card.content}" for card in cards)
    if OFF_TOPIC_NEWS_PATTERN.search(joined):
        return None

    # レースに紐付かない候補は、少なくとも公式情報が1件必要。
    # trusted_media は話題探索には使えるが、単独では公開根拠にしない。
    if not any(card.source_type == "official" for card in cards):
        return None

    venue = extract_venue_from_text(joined)
    if venue and re.search(r"競馬場|コース|芝\d|ダート\d|馬場", joined):
        return "course_venue", "course_venue", f"{venue}競馬場 コース分析"

    jockey = extract_jockey_from_text(joined)
    if jockey:
        return "jockey_profile", "jockey_profile", f"{jockey}騎手 成績 確認ポイント"

    if BEGINNER_TOPIC_PATTERN.search(joined):
        intent_keyword = {
            "waku": "枠順の見方",
            "track_condition": "馬場状態の見方",
            "jockey_change": "騎手変更の見方",
        }.get(search_intent, "出馬表の見方")
        return "beginner_guide", "beginner_guide", f"競馬 {intent_keyword} 基本"

    return None


def cluster_topics_node(state: WorkflowState) -> WorkflowState:
    grouped: Dict[str, List[SourceCard]] = {}
    enforce_season_window = os.environ.get("KEIBA_NEWS_ENFORCE_SEASON_WINDOW", "true").lower() not in {"0", "false", "no"}
    require_schedule_match = os.environ.get("KEIBA_NEWS_REQUIRE_SCHEDULE_MATCH", "true").lower() not in {
        "0",
        "false",
        "no",
    }

    for card in state.source_cards:
        race_name = extract_race_name_from_text(card.title, card.content)
        demand = find_race_demand(f"{card.title} {card.content}", race_name)
        if race_name and not demand and require_schedule_match:
            continue
        if demand:
            race_name = demand.name
        if demand and enforce_season_window and not is_in_focus_window(days_until_race(demand)):
            continue
        if not demand and enforce_season_window and not generic_source_is_fresh(card.title, card.content):
            continue

        search_intent, _label, _score = detect_search_intent(card.title, card.content, card.query)
        days_to_race = days_until_race(demand) if demand else None
        normalized_intent = normalize_intent_for_race_phase(
            search_intent,
            days_to_race,
            card.title,
            card.content,
        )
        if normalized_intent is None:
            continue
        search_intent = normalized_intent
        search_angle_label = detect_angle_label(search_intent, card.title, card.content, card.query)
        topic_key = make_topic_key(race_name, card.title, search_intent, demand, search_angle_label)
        if not topic_key:
            topic_key = stable_hash(card.url)
        grouped.setdefault(topic_key, []).append(card)

    known_keys = load_known_topic_keys()
    grade_stage_keys = load_existing_grade_race_stage_keys() | load_pending_grade_race_stage_keys()
    candidates: List[TopicCandidate] = []
    waiting_initial_races: List[str] = []

    for topic_key, cards in grouped.items():
        cards.sort(key=lambda card: card.score, reverse=True)
        primary = cards[0]
        race_name = extract_race_name_from_text(primary.title, primary.content)
        demand = find_race_demand(f"{primary.title} {primary.content}", race_name)
        if race_name and not demand and require_schedule_match:
            continue
        if demand:
            race_name = demand.name
        if not demand and enforce_season_window and not generic_source_is_fresh(primary.title, primary.content):
            continue
        search_intent, search_intent_label, intent_score = detect_search_intent(primary.title, primary.content, primary.query)
        days_to_race = days_until_race(demand) if demand else None
        normalized_intent = normalize_intent_for_race_phase(
            search_intent,
            days_to_race,
            primary.title,
            primary.content,
        )
        if normalized_intent is None:
            continue
        search_intent = normalized_intent
        search_intent_label = KEYWORD_LABEL_BY_INTENT.get(search_intent, search_intent_label)
        search_angle_label = detect_angle_label(search_intent, primary.title, primary.content, primary.query)
        if demand and enforce_season_window and days_to_race is not None and not is_in_focus_window(days_to_race):
            continue
        if demand and initial_article_waits_for_entries(demand, days_to_race):
            # ニュースから作る候補も、記事のない重賞の初回は同じ決まりで待つ（空いた枠へ遠い初回が入らないように）
            news_identity = resolve_grade_race_schedule_identity(demand)
            news_initial_key = (
                grade_race_stage_key(news_identity.entity_key, str(race_demand_date(demand).year), INITIAL_STAGE_KEY)
                if news_identity.resolved
                else ""
            )
            if news_initial_key and news_initial_key not in grade_stage_keys:
                continue

        target_keyword = make_target_keyword(primary, race_name, search_intent, search_intent_label, search_angle_label, demand)
        if race_name:
            article_type = "race_update"
            theme_cluster = "race_update"
        elif new_articles_limited_to_grade_races():
            # コース・騎手・入門の話題からは新しい記事を作らない（利用者の決定 2026-12-20）。
            continue
        else:
            generic_classification = classify_publishable_generic_topic(cards, search_intent)
            if generic_classification is None:
                continue
            article_type, theme_cluster, target_keyword = generic_classification
        target_key = normalize_key(target_keyword)
        url_key = normalize_key(primary.url)
        if topic_key in known_keys or target_key in known_keys or url_key in known_keys:
            continue
        source_bonus = min(len(cards), 3) * 5
        score = primary.score + source_bonus + intent_score
        reason_bits = []
        if primary.source_type == "official":
            reason_bits.append("公式ソースあり")
        if race_name:
            reason_bits.append(f"レース名検出: {race_name}")
        if search_intent_label:
            reason_bits.append(f"検索意図: {search_intent_label}")
        if search_angle_label and search_angle_label != search_intent_label:
            reason_bits.append(f"切り口: {search_angle_label}")
        if demand and days_to_race is not None:
            reason_bits.append(f"開催接近: {days_to_race}日")
        if HIGH_VALUE_TOPIC_PATTERN.search(primary.title + primary.content):
            reason_bits.append("検索需要が高い競馬トピック")
        reason = " / ".join(reason_bits) or "競馬テーマ候補"

        candidates.append(
            TopicCandidate(
                topic_key=topic_key,
                target_keyword=target_keyword,
                title_seed=primary.title if race_name else target_keyword,
                article_type=article_type,
                theme_cluster=theme_cluster,
                search_intent=search_intent,
                search_intent_label=search_intent_label,
                search_angle_label=search_angle_label,
                score=score,
                reason=reason,
                race_name=race_name,
                calendar_race=demand.name if demand else "",
                days_to_race=days_to_race,
                source_cards=cards[:3],
            )
        )

    # Tavilyの有無とは独立して、重賞ごとの需要時期と事実の反映状況から
    # 同一年度記事の次の更新だけを候補化する。枠順・結果はDB確認なしで進めない。
    added_calendar_stage_keys: Set[str] = set()
    # 件数capはWriteOrder処理側にだけ適用する。公開期限の重賞候補を探索段階で捨てない。
    # ただし G1・JpnI 以外の記事のない初回は、出馬表が入るころ（D-3 以内）まで候補にしない。
    for entry, days_to_race in focus_races():
        if not is_race_article_eligible(entry):
            continue
        identity_resolution = resolve_grade_race_schedule_identity(entry)
        identity_key = identity_resolution.entity_key
        entity_key = identity_resolution.entity_key
        if not identity_resolution.resolved:
            state.issues.append(
                f"重賞識別子を安全に解決できないため記事候補を停止: "
                f"{entry.name} / {identity_resolution.error}"
            )
            continue
        if identity_resolution.source == "deterministic_schedule":
            state.issues.append(
                f"重賞識別子を日程から自動解決: {entry.name} / {identity_resolution.entity_key}"
            )
        season_year = str(race_demand_date(entry).year)
        initial_stage_key = grade_race_stage_key(identity_key, season_year, INITIAL_STAGE_KEY)
        if initial_stage_key not in grade_stage_keys and initial_article_waits_for_entries(entry, days_to_race):
            # 待っている間は、公開準備・未公開の警告も出さない（期限切れではないため）
            waiting_initial_races.append(f"{entry.name}(D-{days_to_race})")
            continue
        readiness = grade_race_publication_readiness(entry, days_to_race, grade_stage_keys)
        if readiness == "preparation_d21":
            state.issues.append(f"D-21公開準備: {entry.name} / 初回公開期限D-{race_article_initial_lead_days(entry)}")
        elif readiness == "warning_d16_unpublished":
            state.issues.append(f"D-16未公開警告: {entry.name} / 初回公開期限D-{race_article_initial_lead_days(entry)}")
        draw_confirmed = days_to_race <= 3 and grade_race_has_confirmed_draw(entry)
        result_confirmed = days_to_race <= 0 and grade_race_has_results(entry)
        due_milestones = due_grade_race_milestones(
            entry,
            days_to_race,
            draw_confirmed=draw_confirmed,
            result_confirmed=result_confirmed,
        )
        for milestone, update_stage, search_intent, deadline_status in due_milestones:
            stage_key = grade_race_stage_key(identity_key, season_year, milestone)
            if stage_key in grade_stage_keys or stage_key in added_calendar_stage_keys:
                continue
            uncovered = initial_stage_key not in grade_stage_keys
            if uncovered and milestone == POST_RACE_STAGE_KEY:
                # レース後が初出の記事は検索で読まれないため、結果回顧だけの注文は作らない。
                # 結果が出たあとに、レース前の段階へ戻って書くこともしない。
                state.issues.append(f"レース前の記事が無いため結果回顧の候補を見送り: {entry.name}")
                break
            candidate = schedule_backfill_candidate(
                entry,
                days_to_race,
                search_intent_override=search_intent,
                update_stage=update_stage,
                deadline_status=deadline_status,
                schedule_milestone=milestone,
            )
            if uncovered:
                # 記事のない重賞は、最初の段階が当日・直前・週内の更新でも、最初の1本として扱う
                candidate.order_priority = INITIAL_ARTICLE_PRIORITY
            candidates.append(candidate)
            for completed in completed_milestones_for(milestone):
                completed_key = grade_race_stage_key(identity_key, season_year, completed)
                if completed_key:
                    added_calendar_stage_keys.add(completed_key)
            break

    if waiting_initial_races:
        state.issues.append(
            f"出馬表が入るころ（D-{LATE_INITIAL_ARTICLE_MAX_DAYS}）まで初回を待つ重賞 "
            f"{len(waiting_initial_races)}件: {'、'.join(waiting_initial_races)}"
        )

    state.topic_candidates = sorted(candidates, key=topic_candidate_sort_key, reverse=True)
    return state


def source_cards_to_claim_rows(cards: List[SourceCard]) -> List[Dict[str, str]]:
    """Writerへ渡せる公式事実だけを、媒体タイトルを含めずに整形する。"""
    rows: List[Dict[str, str]] = []
    official_cards = [card for card in cards if card.source_type == "official"]
    for card_index, card in enumerate(official_cards, start=1):
        for claim_index, claim in enumerate(card.allowed_claims[:2], start=1):
            rows.append(
                {
                    "確認項目": f"公式確認事項{card_index}-{claim_index}",
                    "内容": claim,
                    "出典種別": "公式",
                }
            )
    return rows[:8]


def build_writer_evidence(candidate: TopicCandidate, internal_data: Dict[str, Any]) -> Dict[str, Any]:
    facts = [
        {"text": claim, "origin": "official"}
        for card in candidate.source_cards
        if card.source_type == "official"
        for claim in card.allowed_claims[:2]
        if claim.strip()
    ]
    metrics = [
        {
            "label": str(row.get("確認項目") or "").strip(),
            "value": str(row.get("内容") or "").strip(),
            "origin": "uma_free",
        }
        for row in internal_metric_rows(internal_data)
        if str(row.get("確認項目") or "").strip() and str(row.get("内容") or "").strip()
    ]
    return {
        "facts": facts[:8],
        "metrics": metrics,
        "as_of": current_jst().isoformat(),
    }


def display_course_type(course_type: str) -> str:
    if course_type == "ダ":
        return "ダート"
    return course_type or ""


def normalize_venue_name(venue_name: str) -> str:
    return re.sub(r"\s+", "", venue_name.strip().replace("競馬場", ""))


def venue_slug(venue_name: str) -> str:
    normalized = normalize_venue_name(venue_name)
    return VENUE_SLUGS.get(normalized, quote(normalized.lower()))


def race_date_to_string(value: Any) -> str:
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    return str(value or "")


def race_detail_path(race: Any) -> str:
    race_date = race_date_to_string(getattr(race, "race_date", ""))
    venue = getattr(race, "venue_name", "")
    race_number = getattr(race, "race_number", "")
    if not race_date or not venue or not race_number:
        return "/races/today"
    return f"/races/{race_date}/{venue_slug(str(venue))}/{race_number}"


def candidate_aliases(candidate: TopicCandidate) -> List[str]:
    aliases: List[str] = []
    for value in (candidate.race_name, candidate.calendar_race):
        if value and value not in aliases:
            aliases.append(value)

    demand = find_race_demand(
        f"{candidate.race_name} {candidate.calendar_race} {candidate.title_seed}",
        candidate.race_name,
    )
    if demand:
        for alias in (demand.name, *demand.aliases):
            if alias and alias not in aliases:
                aliases.append(alias)
    return aliases


def matching_race_score(race: Any, aliases: Sequence[str], target_date: date) -> float:
    race_key = normalize_race_alias(str(getattr(race, "race_name", "")))
    if not race_key:
        return -999

    name_score = 0.0
    for alias in aliases:
        alias_key = normalize_race_alias(alias)
        if not alias_key:
            continue
        if alias_key == race_key:
            name_score = max(name_score, 100)
        elif alias_key in race_key or race_key in alias_key:
            name_score = max(name_score, 76)

    if name_score <= 0:
        return -999

    race_date = getattr(race, "race_date", None)
    if isinstance(race_date, datetime):
        race_date = race_date.date()
    date_score = 0.0
    if isinstance(race_date, date):
        date_score = max(0, 36 - abs((race_date - target_date).days) * 6)

    horse_bonus = 4 if getattr(race, "total_horses", None) else 0
    return name_score + date_score + horse_bonus


def find_matching_race(db: Any, candidate: TopicCandidate) -> Optional[Any]:
    if models is None:
        return None

    aliases = candidate_aliases(candidate)
    if not aliases:
        return None

    now_date = current_jst().date()
    if candidate.days_to_race is not None:
        target_date = now_date + timedelta(days=candidate.days_to_race)
    else:
        demand = find_race_demand(
            f"{candidate.race_name} {candidate.calendar_race} {candidate.title_seed}",
            candidate.race_name,
        )
        target_date = race_demand_date(demand) if demand else now_date

    start_date = target_date - timedelta(days=5)
    end_date = target_date + timedelta(days=5)

    races = (
        db.query(models.Race)
        .filter(models.Race.race_date >= start_date)
        .filter(models.Race.race_date <= end_date)
        .all()
    )
    if not races:
        return None

    scored = [(matching_race_score(race, aliases, target_date), race) for race in races]
    scored.sort(key=lambda item: item[0], reverse=True)
    if scored[0][0] < 70:
        return None
    return scored[0][1]


def prediction_rows(db: Any, race_id: str) -> List[Dict[str, Any]]:
    if models is None:
        return []
    try:
        predictions = (
            db.query(models.Prediction)
            .filter(models.Prediction.race_id == race_id)
            .filter(models.Prediction.deviation_score.isnot(None))
            .order_by(models.Prediction.deviation_score.desc())
            .limit(5)
            .all()
        )
    except Exception:
        return []

    rows: List[Dict[str, Any]] = []
    for prediction in predictions:
        waku_number = getattr(prediction, "waku_number", None)
        horse_number = getattr(prediction, "horse_number", None)
        horse_label = f"{horse_number}番" if horse_number else ""
        if waku_number and horse_number:
            horse_label = f"{waku_number}枠{horse_number}番"

        row: Dict[str, Any] = {
            "馬番": horse_label,
            "馬名": getattr(prediction, "horse_name", ""),
            "AI偏差値": round(float(prediction.deviation_score), 2),
            "印": getattr(prediction, "mark", "") or "",
        }
        start_indicator = getattr(prediction, "start_1c_indicator", None)
        if start_indicator is not None:
            row["先行指標"] = round(float(start_indicator), 1)
        reason = getattr(prediction, "unpredictable_reason", None)
        if reason:
            row["補足"] = compact_text(str(reason), 80)
        rows.append(row)
    return rows


def race_result_rows(db: Any, race_id: str) -> List[Dict[str, Any]]:
    if models is None:
        return []
    try:
        results = (
            db.query(models.Result)
            .filter(models.Result.race_id == race_id)
            .filter(models.Result.rank.isnot(None))
            .order_by(models.Result.rank.asc())
            .limit(5)
            .all()
        )
    except Exception:
        return []

    rows: List[Dict[str, Any]] = []
    for result in results:
        horse = getattr(result, "horse", None)
        row: Dict[str, Any] = {
            "着順": getattr(result, "rank", "") or "",
            "馬番": getattr(result, "horse_number", "") or "",
            "馬名": getattr(horse, "name", "") or "",
            "人気": getattr(result, "popularity", "") or "",
        }
        time_diff = getattr(result, "time_diff", None)
        if time_diff is not None:
            row["着差"] = time_diff
        corner_positions = getattr(result, "corner_positions", None)
        if corner_positions:
            row["通過順"] = corner_positions
        rows.append(row)
    return rows


def grade_race_has_results(entry: RaceDemand, now: Optional[datetime] = None) -> bool:
    if os.environ.get("KEIBA_NEWS_DB_ENRICH_ENABLED", "true").lower() in {"0", "false", "no"}:
        return False
    if not ensure_db_modules() or SessionLocal is None or models is None:
        return False

    base_now = now or current_jst()
    target_date = race_demand_date(entry, base_now)
    aliases = [entry.name, *entry.aliases]
    db = SessionLocal()
    try:
        races = db.query(models.Race).filter(models.Race.race_date == target_date).all()
        if not races:
            return False
        scored = [(matching_race_score(race, aliases, target_date), race) for race in races]
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored or scored[0][0] < 70:
            return False
        count = (
            db.query(models.Result)
            .filter(models.Result.race_id == getattr(scored[0][1], "id", ""))
            .filter(models.Result.rank.isnot(None))
            .count()
        )
        return count >= 3
    except Exception:
        return False
    finally:
        db.close()


def grade_race_has_confirmed_draw(entry: RaceDemand, now: Optional[datetime] = None) -> bool:
    """該当レースの馬番・枠番がDBへ反映済みの場合だけTrueにする。"""
    if os.environ.get("KEIBA_NEWS_DB_ENRICH_ENABLED", "true").lower() in {"0", "false", "no"}:
        return False
    if not ensure_db_modules() or SessionLocal is None or models is None:
        return False

    base_now = now or current_jst()
    target_date = race_demand_date(entry, base_now)
    aliases = [entry.name, *entry.aliases]
    db = SessionLocal()
    try:
        races = db.query(models.Race).filter(models.Race.race_date == target_date).all()
        scored = [(matching_race_score(race, aliases, target_date), race) for race in races]
        scored.sort(key=lambda item: item[0], reverse=True)
        if not scored or scored[0][0] < 70:
            return False
        race = scored[0][1]
        total_horses = int(getattr(race, "total_horses", 0) or 0)
        if total_horses < 2:
            return False
        numbered = (
            db.query(models.Prediction)
            .filter(models.Prediction.race_id == getattr(race, "id", ""))
            .filter(models.Prediction.horse_number.isnot(None))
            .filter(models.Prediction.waku_number.isnot(None))
            .count()
        )
        return numbered >= min(total_horses, 3)
    except Exception:
        return False
    finally:
        db.close()


GRADE_RACE_MILESTONE_ORDER = (
    INITIAL_STAGE_KEY,
    FIELD_REFRESH_STAGE_KEY,
    RACE_WEEK_STAGE_KEY,
    DRAW_CONFIRMED_STAGE_KEY,
    FINAL_48H_STAGE_KEY,
    RACE_MORNING_STAGE_KEY,
    POST_RACE_STAGE_KEY,
)


def completed_milestones_for(milestone: str) -> List[str]:
    if milestone not in GRADE_RACE_MILESTONE_ORDER:
        return [milestone] if milestone else []
    index = GRADE_RACE_MILESTONE_ORDER.index(milestone)
    return list(GRADE_RACE_MILESTONE_ORDER[: index + 1])


def due_grade_race_milestones(
    entry: RaceDemand,
    days_to_race: int,
    *,
    now: Optional[datetime] = None,
    draw_confirmed: bool = False,
    result_confirmed: bool = False,
) -> List[Tuple[str, str, str, str]]:
    """期限到達済みのマイルストーンを優先度順に返す。

    tupleは (milestone, update_stage, search_intent, deadline_status)。
    """
    lead_days = race_article_initial_lead_days(entry)
    if lead_days is None or days_to_race < -focus_window()[1] or days_to_race > lead_days:
        return []

    base_now = now or current_jst()
    due: List[Tuple[str, str, str, str]] = []
    if (
        result_confirmed
        and days_to_race <= 0
        and base_now >= result_review_deadline_at(entry, base_now)
    ):
        due.append((POST_RACE_STAGE_KEY, "post_race", "result_review", "due_post_race"))
    if days_to_race == 0 and draw_confirmed and base_now.hour >= NAR_PREVIEW_READY_HOUR:
        due.append((RACE_MORNING_STAGE_KEY, "race_morning", "track_condition", "due_race_morning"))
    if 0 <= days_to_race <= 1 and draw_confirmed:
        due.append((FINAL_48H_STAGE_KEY, "final_48h", "field_analysis", "due_final_48h"))
    if days_to_race >= 0 and draw_confirmed:
        due.append((DRAW_CONFIRMED_STAGE_KEY, "draw_confirmed", "waku", "due_draw_confirmed"))
    if 0 <= days_to_race <= 7 and lead_days >= 7:
        due.append((RACE_WEEK_STAGE_KEY, "race_week", "field_analysis", "due_race_week"))
    if 0 <= days_to_race <= 14 and lead_days >= 21:
        due.append((FIELD_REFRESH_STAGE_KEY, "field_building", "entries", "due_field_refresh"))
    if 0 <= days_to_race <= lead_days:
        due.append((INITIAL_STAGE_KEY, "field_building", "field_analysis", "due_initial"))
    return due


def grade_race_publication_readiness(
    entry: RaceDemand,
    days_to_race: int,
    completed_stage_keys: Set[str],
    *,
    now: Optional[datetime] = None,
) -> str:
    """初回公開の準備・警告・期限を、生成可否とは分けて表す。"""
    lead_days = race_article_initial_lead_days(entry)
    if lead_days is None or days_to_race < 0 or days_to_race > 21:
        return ""
    season_year = str(race_demand_date(entry, now).year)
    initial_key = grade_race_stage_key(grade_race_identity_key(entry), season_year, INITIAL_STAGE_KEY)
    if initial_key and initial_key in completed_stage_keys:
        return "published_or_queued"
    if days_to_race == 21 and lead_days == 21:
        return "preparation_d21"
    if days_to_race <= 14:
        return "due_initial"
    if days_to_race <= 16:
        return "warning_d16_unpublished"
    return "preparation_d21"


def course_stat_rows(db: Any, race: Any) -> List[Dict[str, Any]]:
    if text is None:
        return []

    venue = getattr(race, "venue_name", "") or ""
    course_type = getattr(race, "course_type", "") or ""
    distance = getattr(race, "distance", None)
    if not venue or not course_type or not distance:
        return []

    cutoff_date = (current_jst().date() - timedelta(days=365 * 3)).isoformat()
    try:
        result = db.execute(
            text(
                """
                SELECT
                  res.waku_number AS waku_number,
                  COUNT(res.id) AS runs,
                  SUM(CASE WHEN res.rank = 1 THEN 1 ELSE 0 END) AS wins,
                  SUM(CASE WHEN res.rank BETWEEN 1 AND 3 THEN 1 ELSE 0 END) AS places
                FROM results res
                JOIN races r ON res.race_id = r.id
                WHERE r.venue_name = :venue
                  AND r.course_type = :course_type
                  AND r.distance = :distance
                  AND r.race_date >= :cutoff_date
                  AND res.waku_number BETWEEN 1 AND 8
                GROUP BY res.waku_number
                ORDER BY res.waku_number
                """
            ),
            {
                "venue": venue,
                "course_type": course_type,
                "distance": int(distance),
                "cutoff_date": cutoff_date,
            },
        )
        rows = result.mappings().all()
    except Exception:
        return []

    stats: List[Dict[str, Any]] = []
    for row in rows:
        runs = int(row.get("runs") or 0)
        wins = int(row.get("wins") or 0)
        places = int(row.get("places") or 0)
        if runs <= 0:
            continue
        stats.append(
            {
                "枠番": f"{int(row.get('waku_number'))}枠",
                "出走数": runs,
                "勝率": f"{round(wins / runs * 100, 1)}%",
                "複勝率": f"{round(places / runs * 100, 1)}%",
            }
        )
    return stats


def horse_number_advantage_rows(db: Any, race: Any) -> List[Dict[str, Any]]:
    if models is None:
        return []

    venue = getattr(race, "venue_name", "") or ""
    course_type = getattr(race, "course_type", "") or ""
    distance = getattr(race, "distance", None)
    if not venue or not course_type or not distance:
        return []

    try:
        advantages = (
            db.query(models.HorseNumberAdvantage)
            .filter(models.HorseNumberAdvantage.venue_name == venue)
            .filter(models.HorseNumberAdvantage.course_type == course_type)
            .filter(models.HorseNumberAdvantage.distance == int(distance))
            .order_by(models.HorseNumberAdvantage.advantage_score.desc())
            .all()
        )
    except Exception:
        return []

    if not advantages:
        return []

    selected = advantages[:3]
    for item in advantages[-2:]:
        if item not in selected:
            selected.append(item)

    rows: List[Dict[str, Any]] = []
    for item in selected:
        score = float(getattr(item, "advantage_score", 0.0) or 0.0)
        if score > 0.05:
            note = "数値上はプラス"
        elif score < -0.05:
            note = "評価を下げたい馬番"
        else:
            note = "平均付近"
        rows.append(
            {
                "馬番": f"{getattr(item, 'horse_number', '')}番",
                "有利度スコア": round(score, 3),
                "見方": note,
            }
        )
    return rows


def build_internal_data_bundle(candidate: TopicCandidate) -> Dict[str, Any]:
    if os.environ.get("KEIBA_NEWS_DB_ENRICH_ENABLED", "true").lower() in {"0", "false", "no"}:
        return {}
    if not ensure_db_modules() or SessionLocal is None:
        return {"db_enrichment_error": DB_IMPORT_ERROR or "database module unavailable"}

    db = SessionLocal()
    try:
        race = find_matching_race(db, candidate)
        if race is None:
            return {"matched_race": None}

        race_id = getattr(race, "id", "")
        course_type = display_course_type(str(getattr(race, "course_type", "") or ""))
        distance = getattr(race, "distance", None)
        venue = getattr(race, "venue_name", "") or ""
        condition = f"{venue}競馬場 {course_type}{distance}m" if venue and course_type and distance else venue

        predictions = prediction_rows(db, race_id)
        results = race_result_rows(db, race_id)
        course_stats = course_stat_rows(db, race)
        horse_number_advantages = horse_number_advantage_rows(db, race)
        ai_analysis_text = compact_text(str(getattr(race, "ai_analysis_text", "") or ""), 220)

        return {
            "matched_race": {
                "race_id": race_id,
                "race_name": getattr(race, "race_name", ""),
                "race_date": race_date_to_string(getattr(race, "race_date", "")),
                "venue_name": venue,
                "race_number": getattr(race, "race_number", None),
                "course_type": course_type,
                "distance": distance or 0,
                "total_horses": getattr(race, "total_horses", None) or 0,
                "weather": getattr(race, "weather", "") or "",
                "ground_condition": getattr(race, "ground_condition", "") or "",
                "condition": condition,
                "race_url": race_detail_path(race),
            },
            "predictions": predictions,
            "results": results,
            "course_stats": course_stats,
            "horse_number_advantages": horse_number_advantages,
            "ai_analysis_text": ai_analysis_text,
            "source": "UMA-FREE DB: races / predictions / results / horse_number_advantages",
        }
    except Exception as exc:
        return {"db_enrichment_error": str(exc)}
    finally:
        db.close()


def internal_data_has_confirmed_draw(internal_data: Dict[str, Any]) -> bool:
    matched = internal_data.get("matched_race")
    predictions = internal_data.get("predictions")
    if not isinstance(matched, dict) or not isinstance(predictions, list) or not predictions:
        return False
    total_horses = int(matched.get("total_horses") or 0)
    numbered = 0
    for row in predictions:
        if not isinstance(row, dict):
            continue
        horse_label = str(row.get("馬番") or "")
        if re.search(r"\d+番", horse_label):
            numbered += 1
    return total_horses >= 2 and numbered >= min(total_horses, 3)


def internal_metric_rows(internal_data: Dict[str, Any]) -> List[Dict[str, str]]:
    rows: List[Dict[str, str]] = []
    matched = internal_data.get("matched_race")
    if not isinstance(matched, dict):
        return rows

    rows.append(
        {
            "確認項目": "UMA-FREE該当レース",
            "内容": f"{matched.get('race_date', '')} {matched.get('venue_name', '')}{matched.get('race_number', '')}R {matched.get('race_name', '')}",
            "出典種別": "内部データ",
        }
    )

    results = internal_data.get("results")
    if isinstance(results, list) and results:
        top_results: List[str] = []
        for result in results[:3]:
            if not isinstance(result, dict):
                continue
            top_results.append(
                " ".join(
                    str(result.get(key) or "")
                    for key in ("着順", "馬番", "馬名", "人気")
                    if result.get(key) not in {None, ""}
                )
            )
        if top_results:
            rows.append(
                {
                    "確認項目": "確定結果",
                    "内容": " / ".join(top_results),
                    "出典種別": "内部結果データ",
                }
            )

    predictions = internal_data.get("predictions")
    if isinstance(predictions, list) and predictions:
        top = predictions[0]
        rows.append(
            {
                "確認項目": "AI予想上位",
                "内容": f"{top.get('馬番', '')} {top.get('馬名', '')} AI偏差値{top.get('AI偏差値', '')}",
                "出典種別": "内部AI予想",
            }
        )

    course_stats = internal_data.get("course_stats")
    if isinstance(course_stats, list) and course_stats:
        best = max(course_stats, key=lambda row: float(str(row.get("複勝率", "0")).replace("%", "") or 0))
        rows.append(
            {
                "確認項目": "コース傾向",
                "内容": f"{matched.get('condition', '')}は{best.get('枠番', '')}の複勝率{best.get('複勝率', '')}を先に確認",
                "出典種別": "内部成績データ",
            }
        )

    advantages = internal_data.get("horse_number_advantages")
    if isinstance(advantages, list) and advantages:
        best_advantage = advantages[0]
        rows.append(
            {
                "確認項目": "馬番傾向",
                "内容": f"{best_advantage.get('馬番', '')}は有利度スコア{best_advantage.get('有利度スコア', '')}",
                "出典種別": "内部馬番傾向",
            }
        )
    return rows[:5]


def topic_bridge(candidate: TopicCandidate, internal_data: Dict[str, Any]) -> Dict[str, Any]:
    matched = internal_data.get("matched_race")
    has_internal = isinstance(matched, dict)
    data_bits: List[str] = []
    if internal_data.get("results"):
        data_bits.append("確定結果")
    if internal_data.get("predictions"):
        data_bits.append("AI予想")
    if internal_data.get("course_stats"):
        data_bits.append("コース統計")
    if internal_data.get("horse_number_advantages"):
        data_bits.append("馬番傾向")
    if internal_data.get("ai_analysis_text"):
        data_bits.append("AI展望")

    angle_label = candidate.search_angle_label or candidate.search_intent_label
    guidance_by_intent = {
        "race_profile": (
            f"{angle_label}を起点に、開催場・距離・コース形態が求める適性を整理する",
            "開催条件とコース特性を主役にし、枠順や追い切りは未発表なら広げない",
        ),
        "field_analysis": (
            f"{angle_label}から、距離適性・相手関係・斤量・ローテーションの違いを整理する",
            "出走構成の比較を主役にし、個別馬の事実は入力済みデータの範囲だけで扱う",
        ),
        "past_trends": (
            f"{angle_label}を、今回も使える条件と今年は変わる条件に分ける",
            "過去傾向を機械的に当てはめず、開催条件と出走構成の違いを先に確認する",
        ),
        "local_matchup": (
            f"{angle_label}を、所属・コース経験・輸送・距離適性の観点で整理する",
            "交流重賞の条件差を主役にし、中央G1風の書き方へ寄せない",
        ),
        "result_review": (
            f"{angle_label}を、展開・馬場・位置取りに分けて振り返る",
            "レース後の記事として書き、枠順発表前や追い切り確認のCTAへ戻さない",
        ),
        "training": (
            f"{angle_label}を状態面の一材料として扱い、入力済みの出走データと分けて確認する",
            "追い切りだけで評価を断定せず、同じ調教表現を複数見出しへ繰り返さない",
        ),
        "waku": (
            f"{angle_label}を、コース形態と位置取りの関係に限定して確認する",
            "枠順を主題にするのは発表済みの事実がある場合だけとし、他テーマへ横展開しない",
        ),
        "previous_run": (
            f"{angle_label}を、今回の距離・コース・相手関係の変化と照合する",
            "前走の着順だけでなく、条件替わりで評価が変わる理由を整理する",
        ),
        "stable_comment": (
            f"{angle_label}を確認済み事実と見解に分け、出走条件との接点を整理する",
            "コメントを結論にせず、入力済みデータと矛盾しない範囲で扱う",
        ),
        "track_condition": (
            f"{angle_label}がコース適性と位置取りへ与える影響を整理する",
            "天気予報を断定せず、良馬場と道悪で変わる確認項目を分ける",
        ),
    }
    angle, writer_focus = guidance_by_intent.get(
        candidate.search_intent,
        (
            f"{angle_label}を、出馬表とUMA-FREEの入力済みデータで確認する",
            f"{angle_label}を主役にし、関係の薄い枠順・追い切り・馬場を定型的に足さない",
        ),
    )

    return {
        "source_count": len(candidate.source_cards),
        "primary_angle": angle,
        "evidence_policy": "公式の確認事項と掲載データだけを根拠にする",
        "internal_data_available": data_bits,
        "matched_race_id": matched.get("race_id") if isinstance(matched, dict) else "",
        "matched_race_url": matched.get("race_url") if isinstance(matched, dict) else "/races/today",
        "writer_focus": writer_focus,
        "primary_search_intent": candidate.search_intent,
        "avoid_overuse": ["枠順", "追い切り"] if candidate.search_intent not in {"waku", "training"} else [],
        "has_internal_data": has_internal,
    }


def topic_bridge_rows(candidate: TopicCandidate, internal_data: Dict[str, Any]) -> List[Dict[str, str]]:
    bridge = topic_bridge(candidate, internal_data)
    rows = [
        {
            "確認項目": "記事の切り口",
            "内容": str(bridge["primary_angle"]),
            "出典種別": "複数ソース整理",
        },
        {
            "確認項目": "データの使い分け",
            "内容": str(bridge["evidence_policy"]),
            "出典種別": "確認方針",
        },
    ]
    available = bridge.get("internal_data_available")
    if isinstance(available, list) and available:
        rows.append(
            {
                "確認項目": "内部データ",
                "内容": " / ".join(str(item) for item in available),
                "出典種別": "UMA-FREE",
            }
        )
    return rows


def build_competing_structure(candidate: TopicCandidate) -> List[str]:
    angle_label = candidate.search_angle_label or candidate.search_intent_label
    structures_by_intent = {
        "race_profile": [
            "公式日程と開催条件",
            "コース形態と距離が求める適性",
            "今年の出走構成で変わる論点",
            "入力済みデータから確認できる材料",
            "レース当日までに更新する項目",
        ],
        "field_analysis": [
            "出走予定馬とメンバー構成",
            "距離・コース適性の比較軸",
            "前走から変わる条件",
            "斤量・所属・相手関係の見方",
            "UMA-FREEの出馬表で確認する順番",
        ],
        "past_trends": [
            "過去結果から残る傾向",
            "今年も使える条件と使いにくい条件",
            "開催場・距離・出走構成の違い",
            "入力済みデータとの照合",
            "当日に更新する判断材料",
        ],
        "local_matchup": [
            "交流重賞の開催条件",
            "中央馬と地方馬で異なる比較軸",
            "コース経験・輸送・距離適性",
            "所属だけで評価を決めない条件",
            "当日の出馬表で確認する順番",
        ],
        "result_review": [
            "確定した結果とレース条件",
            "展開・位置取り・馬場の振り返り",
            "枠順・コース傾向と結果の照らし合わせ",
            "評価を上げたい内容と慎重に見る内容",
            "次走で条件が変わる馬の見方",
        ],
        "previous_run": [
            "前走内容を事実ベースで整理",
            "今回の距離・コース・相手関係との差",
            "上積みと反動を分ける材料",
            "出走構成の中での位置付け",
            "当日の出馬表で確認する順番",
        ],
        "training": [
            "追い切りで確認された事実",
            "時計・負荷・併せ方を分ける見方",
            "調教評価と実戦条件を混同しない線引き",
            "入力済みデータとの照合",
            "追い切り以外で残す確認項目",
        ],
        "waku": [
            "枠順発表で確定した事実",
            "コース形態と位置取りの関係",
            "内外だけで評価を決めない条件",
            "出走構成と脚質の組み合わせ",
            "当日の馬場で更新する項目",
        ],
    }
    intent_structure = structures_by_intent.get(candidate.search_intent)
    if intent_structure:
        return intent_structure
    if candidate.article_type == "race_update":
        return [
            "複数ニュースで確認された事実",
            f"{angle_label}の話題とUMA-FREEデータの結び付け",
            f"{angle_label}を出馬表で確認する順番",
            "同レースで先に見るべき開催条件と出走構成",
            "UMA-FREEの出馬表で確認する順番",
            "確認・相手候補・慎重に見る条件",
        ]
    return [
        "複数ニュースで確認された事実",
        f"{angle_label}の話題とUMA-FREEデータの結び付け",
        f"{angle_label}として見るべき論点",
        "出馬表や開催情報で確認する順番",
        "確認・相手候補・慎重に見る条件",
    ]


def build_write_orders_node(state: WorkflowState) -> WorkflowState:
    max_orders = min(parse_positive_int(os.environ.get("KEIBA_NEWS_MAX_ORDERS_PER_RUN"), 5), 8)
    max_topics_per_race = parse_positive_int(os.environ.get("KEIBA_NEWS_MAX_TOPICS_PER_RACE_PER_RUN"), 1)
    min_topic_score = float(os.environ.get("KEIBA_NEWS_MIN_TOPIC_SCORE", "45"))
    selected: List[TopicCandidate] = []
    selected_angle_keys: Set[str] = set()
    selected_race_counts: Dict[str, int] = {}
    narrow_topic_count = 0

    # 注文になった候補だけを入れる（下のループの中で足していく）
    state.selected_topics = selected

    # 関門（枠順・確定結果・記事の材料・重賞の鍵）で止まった候補に、注文の枠を使わせない（2026-10-02）。
    # 以前は上から max_orders 件を選んでから関門にかけていたため、止まった件数だけ注文が減っていた。
    # 関門を通った注文が max_orders 件になるまで、候補を上から見続ける。上限の数字は変えない。
    # 止まった候補も「同じレース・同じ切り口」の数には入れたままにする（同じ回に、同じレースを別の候補で書かない）。
    for candidate in state.topic_candidates:
        if len(selected) >= max_orders:
            break
        if candidate.score < min_topic_score:
            continue

        race_key = normalize_key(candidate.race_name or candidate.calendar_race or candidate.target_keyword)
        angle_key = normalize_key(
            f"{race_key}:{candidate.search_intent}:{candidate.search_angle_label or candidate.search_intent_label}"
        )
        if angle_key in selected_angle_keys:
            continue
        if race_key and selected_race_counts.get(race_key, 0) >= max_topics_per_race:
            continue
        is_narrow_topic = candidate.search_intent in {"waku", "training"} and not candidate.deadline_status
        if is_narrow_topic and narrow_topic_count >= 1:
            continue

        selected_angle_keys.add(angle_key)
        if race_key:
            selected_race_counts[race_key] = selected_race_counts.get(race_key, 0) + 1
        if is_narrow_topic:
            narrow_topic_count += 1

        race_name = candidate.race_name or ""
        calendar_race = candidate.calendar_race or ""
        title_seed = candidate.title_seed or ""
        joined_text = f"{race_name} {calendar_race} {title_seed}"
        is_overseas = bool(OVERSEAS_KEYWORDS.search(joined_text))

        internal_data = build_internal_data_bundle(candidate)
        draw_confirmed = internal_data_has_confirmed_draw(internal_data)
        result_rows = internal_data.get("results") if isinstance(internal_data.get("results"), list) else []
        result_confirmed = len(result_rows) >= 3
        update_stage = normalize_update_stage(candidate.update_stage)
        if not update_stage:
            if candidate.search_intent == "result_review":
                update_stage = "post_race"
            elif candidate.days_to_race == 0:
                update_stage = "race_morning" if draw_confirmed else "race_week"
            elif candidate.days_to_race is not None and candidate.days_to_race <= 2:
                update_stage = "final_48h" if draw_confirmed else "race_week"
            elif candidate.days_to_race is not None and candidate.days_to_race <= 7:
                update_stage = "race_week"
            else:
                update_stage = "field_building"

        if update_stage in {"draw_confirmed", "final_48h", "race_morning"} and not draw_confirmed:
            if candidate.is_schedule_backfill:
                state.issues.append(
                    f"馬番・枠番未確認のため段階更新を停止: {candidate.race_name} / {update_stage}"
                )
                continue
            update_stage = "race_week" if (candidate.days_to_race or 0) <= 7 else "field_building"
            if candidate.search_intent == "waku":
                candidate.search_intent = "field_analysis"
                candidate.search_intent_label = "出走構成・適性"
                candidate.search_angle_label = "枠順発表前"
        if update_stage == "post_race" and not result_confirmed:
            state.issues.append(f"確定結果不足のため結果更新を停止: {candidate.race_name}")
            continue

        if update_stage == "post_race":
            # 結果回顧では、レース前のAI偏差値・予想印と確定着順を並べない（2026-12-22 利用者の決定）。
            # 書き手に渡す材料から外す。枠順確定の判定は上で済んでいる。
            internal_data = {**internal_data, "predictions": [], "ai_analysis_text": ""}

        candidate.update_stage = update_stage
        if not candidate.schedule_milestone:
            candidate.schedule_milestone = {
                "field_building": INITIAL_STAGE_KEY,
                "race_week": RACE_WEEK_STAGE_KEY,
                "draw_confirmed": DRAW_CONFIRMED_STAGE_KEY,
                "final_48h": FINAL_48H_STAGE_KEY,
                "race_morning": RACE_MORNING_STAGE_KEY,
                "post_race": POST_RACE_STAGE_KEY,
            }.get(update_stage, "")
        source_urls = [card.url for card in candidate.source_cards]
        key_metrics = source_cards_to_claim_rows(candidate.source_cards) + internal_metric_rows(internal_data)
        if not key_metrics:
            state.issues.append(
                f"記事の材料（出典・内部データ）が無いためWriteOrderを停止: "
                f"{race_name or calendar_race or candidate.target_keyword}"
            )
            continue
        writer_evidence = build_writer_evidence(candidate, internal_data)

        matched_race = internal_data.get("matched_race")
        race_url = ""
        if isinstance(matched_race, dict) and matched_race.get("race_url"):
            race_url = str(matched_race["race_url"])

        draw_status = "confirmed" if draw_confirmed else "pre_draw"

        schedule_entry = find_race_demand(joined_text, race_name)
        scheduled_date = race_demand_date(schedule_entry).isoformat() if schedule_entry else ""
        phase = (
            "post_race"
            if update_stage == "post_race"
            else (race_phase(candidate.days_to_race) if candidate.days_to_race is not None else "")
        )
        entity_source_name = race_name or calendar_race
        identity_resolution: Optional[GradeRaceIdentityResolution] = None
        if schedule_entry:
            identity_resolution = resolve_grade_race_schedule_identity(schedule_entry)
        elif entity_source_name:
            curated_key = grade_race_entity_key(entity_source_name)
            curated_row = next(
                (
                    row
                    for row in _SHARED_GRADE_RACE_ENTITY_ROWS
                    if str(row.get("entity_key") or "").strip() == curated_key
                ),
                None,
            )
            if curated_key and curated_row:
                identity_resolution = GradeRaceIdentityResolution(
                    entity_key=curated_key,
                    source="curated_registry",
                    circuit=str(curated_row.get("circuit") or ""),
                    normalized_name=normalize_race_entity_text(entity_source_name),
                    archive_slug=str(curated_row.get("archive_slug") or curated_key),
                )
        entity_key = identity_resolution.entity_key if identity_resolution and identity_resolution.resolved else ""
        entity_path = identity_resolution.entity_path if identity_resolution and identity_resolution.resolved else ""
        entity_key_source = identity_resolution.source if identity_resolution and identity_resolution.resolved else ""
        race_circuit = identity_resolution.circuit if identity_resolution and identity_resolution.resolved else ""
        entity_archive_slug = identity_resolution.archive_slug if identity_resolution and identity_resolution.resolved else ""
        canonical_path = ""
        season_year = int(scheduled_date[:4]) if scheduled_date else current_jst().year
        entity_type = "grade_race" if (entity_key or schedule_entry or calendar_race) else ""
        if entity_type == "grade_race" and not entity_key:
            resolution_error = identity_resolution.error if identity_resolution else "schedule_not_verified"
            state.issues.append(
                f"entity_keyを安全に解決できないためWriteOrderを停止: "
                f"{entity_source_name} / {resolution_error}"
            )
            continue
        content_target_by_theme = {
            "course_venue": "course_venue_article",
            "jockey_profile": "jockey_profile_article",
            "beginner_guide": "beginner_guide_article",
        }
        content_target = (
            "grade_race_trend_article"
            if entity_type == "grade_race"
            else content_target_by_theme.get(candidate.theme_cluster, "race_update_article")
        )
        category_by_theme = {
            "course_venue": "コース分析",
            "jockey_profile": "騎手分析",
            "beginner_guide": "入門ガイド",
        }
        article_category = (
            "海外競馬"
            if is_overseas
            else ("重賞攻略" if entity_type == "grade_race" else category_by_theme.get(candidate.theme_cluster, "重賞攻略"))
        )
        order_priority = candidate.order_priority or int(min(99, max(35, candidate.score)))
        has_predictions = bool(internal_data.get("predictions"))
        seo_keywords = candidate.seo_keywords
        if schedule_entry:
            seo_keywords = seo_keywords_for_grade_race(
                schedule_entry,
                race_demand_date(schedule_entry),
                update_stage,
                has_predictions=has_predictions,
                result_confirmed=result_confirmed,
            )
        query_intents = query_intents_for_update_stage(
            update_stage,
            has_predictions=has_predictions,
            result_confirmed=result_confirmed,
        ) if schedule_entry else [candidate.search_intent]
        # 公式日程から作った重賞の注文は、予測の有無が分かったここで、検索の語を決め直す。
        # 予測がある段階だけ「AI予想」を入れる（無い段階は「過去データ」の形のまま）。
        # 同じ記事かどうかは節目の鍵（entity_key・年・節目）で見ているので、語を変えても見分けは変わらない。
        if schedule_entry and candidate.is_schedule_backfill:
            candidate.target_keyword = grade_race_target_keyword(
                race_name or schedule_entry.name,
                season_year,
                update_stage,
                candidate.search_intent,
                has_predictions=has_predictions,
            ) or candidate.target_keyword
        external_queries: List[str] = []
        if schedule_entry:
            year_text = scheduled_date[:4] if scheduled_date else str(current_jst().year)
            venue_query = f" {schedule_entry.venue}" if schedule_entry.venue else ""
            distance_query = f" {schedule_entry.distance}" if schedule_entry.distance else ""
            if candidate.search_intent == "result_review":
                external_queries = [
                    f"{entity_source_name} {year_text} 結果 回顧{venue_query}{distance_query}",
                    f"{entity_source_name} {year_text} レース結果 JRA",
                ]
            elif candidate.search_intent == "waku":
                external_queries = [
                    f"{entity_source_name} {year_text} 枠順 出馬表{venue_query}{distance_query}",
                    f"{entity_source_name} {year_text} {schedule_entry.venue} {schedule_entry.distance} 傾向",
                ]
            else:
                external_queries = [
                    f"{entity_source_name} {year_text} 出走予定{venue_query}{distance_query}",
                    f"{entity_source_name} {year_text} {schedule_entry.venue} {schedule_entry.distance} コース傾向",
                ]
            external_queries = [re.sub(r"\s+", " ", query).strip() for query in external_queries if query.strip()]

        order = {
            "target_keyword": candidate.target_keyword,
            "theme_cluster": candidate.theme_cluster,
            "entity_type": entity_type,
            "entity_key": entity_key,
            "race_entity_key": entity_key,
            "entity_key_source": entity_key_source,
            "race_identity_version": GRADE_RACE_IDENTITY_VERSION if entity_type else "",
            "race_circuit": race_circuit,
            "entity_archive_slug": entity_archive_slug,
            "season_year": season_year if entity_type else "",
            "entity_path": entity_path,
            "canonical_path": canonical_path,
            "content_target": content_target,
            "priority": order_priority,
            "has_external_research": True,
            "has_predictions": has_predictions,
            "is_overseas": is_overseas,
            "category": article_category,
            "keywords": seo_keywords,
            "reference_data": {
                "period": current_jst().strftime("%Y年%m月%d日取得"),
                "condition": candidate.search_intent_label or candidate.target_keyword,
                "sample_size": len(candidate.source_cards) + len(internal_data.get("predictions") or []),
                "key_metrics": key_metrics,
                "source": "公式確認事項・UMA-FREE掲載データ",
                "writer_evidence": writer_evidence,
                "article_type": candidate.article_type,
                "entity_type": entity_type,
                "entity_key": entity_key,
                "race_entity_key": entity_key,
                "entity_key_source": entity_key_source,
                "race_identity_version": GRADE_RACE_IDENTITY_VERSION if entity_type else "",
                "race_circuit": race_circuit,
                "entity_archive_slug": entity_archive_slug,
                "season_year": season_year if entity_type else "",
                "entity_path": entity_path,
                "canonical_path": canonical_path,
                "content_target": content_target,
                "is_overseas": is_overseas,
                "category": article_category,
                "keywords": seo_keywords,
                "seo_keywords": seo_keywords,
                "query_intents": query_intents,
                "update_stage": update_stage,
                "deadline_status": candidate.deadline_status,
                "schedule_milestone": candidate.schedule_milestone,
                "schedule_milestones": ",".join(completed_milestones_for(candidate.schedule_milestone)),
                "result_confirmed": result_confirmed and update_stage == "post_race",
                "news_topic": candidate.title_seed,
                "news_topic_key": candidate.topic_key,
                "news_reason": candidate.reason,
                "race_name": entity_source_name,
                "calendar_race": candidate.calendar_race,
                "days_to_race": candidate.days_to_race,
                "race_phase": phase,
                "race_date": scheduled_date,
                "scheduled_race_date": scheduled_date,
                "scheduled_venue": schedule_entry.venue if schedule_entry else "",
                "scheduled_distance": schedule_entry.distance if schedule_entry else "",
                "scheduled_conditions": schedule_entry.conditions if schedule_entry else "",
                "scheduled_grade": normalize_grade_label(schedule_entry.grade) if schedule_entry else "",
                "schedule_source_url": schedule_source_url(schedule_entry) if schedule_entry else "",
                "official_schedule_confirmed": bool(
                    schedule_entry and has_confirmed_official_schedule_facts(schedule_entry)
                ),
                "official_fact_fallback_eligible": bool(
                    schedule_entry
                    and update_stage == "field_building"
                    and has_confirmed_official_schedule_facts(schedule_entry)
                ),
                "search_intent": candidate.search_intent,
                "search_intent_label": candidate.search_intent_label,
                "search_angle_label": candidate.search_angle_label,
                "draw_status": draw_status,
                "topic_bridge": topic_bridge(candidate, internal_data),
                "matched_race": matched_race,
                "race_id": matched_race.get("race_id") if isinstance(matched_race, dict) else "",
                "race_number": matched_race.get("race_number") if isinstance(matched_race, dict) else "",
                "race_bridge_enabled": False,
                "results": internal_data.get("results") or [],
                "predictions": internal_data.get("predictions") or [],
                "course_stats": internal_data.get("course_stats") or [],
                "horse_number_advantages": internal_data.get("horse_number_advantages") or [],
                "ai_analysis_text": internal_data.get("ai_analysis_text") or "",
                "db_enrichment_error": internal_data.get("db_enrichment_error", ""),
                "source_urls": source_urls,
                "source_cards": [
                    {
                        "source_url": card.url,
                        "source_name": card.source_name,
                        "source_type": card.source_type,
                        "fetched_at": card.fetched_at,
                        "title": card.title,
                        "allowed_claims": card.allowed_claims,
                    }
                    for card in candidate.source_cards
                ],
                "external_research_required": True,
                "external_research_queries": external_queries,
                "race_url": race_url,
            },
            "research_sources": [
                {
                    "source_url": card.url,
                    "source_name": card.source_name,
                    "source_type": card.source_type,
                    "fetched_at": card.fetched_at,
                    "title": card.title,
                    "allowed_claims": card.allowed_claims,
                }
                for card in candidate.source_cards
            ],
            "competing_article_structure": build_competing_structure(candidate),
        }
        state.write_orders.append(order)
        selected.append(candidate)
    return state


def unique_order_path(index: int) -> str:
    now = current_jst()
    base = now.strftime("%Y%m%d_%H%M%S")
    filename = f"{base}_news_{index}.json"
    path = os.path.join(WRITE_ORDERS_DIR, filename)
    suffix = 2
    while os.path.exists(path):
        filename = f"{base}_news_{index}_{suffix}.json"
        path = os.path.join(WRITE_ORDERS_DIR, filename)
        suffix += 1
    return path


def persist_orders_node(state: WorkflowState) -> WorkflowState:
    if not state.write_orders:
        return state

    os.makedirs(WRITE_ORDERS_DIR, exist_ok=True)
    history = load_json_array(NEWS_HISTORY_PATH)

    for index, order in enumerate(state.write_orders, start=1):
        output_path = unique_order_path(index)
        with open(output_path, "w", encoding="utf-8") as f:
            json.dump(order, f, ensure_ascii=False, indent=2)
        print(f"[NewsTopicPlanner] WriteOrder generated: {output_path}")

        ref = order.get("reference_data", {})
        history.append(
            {
                "run_id": state.run_id,
                "created_at": state.fetched_at,
                "target_keyword": order.get("target_keyword"),
                "theme_cluster": order.get("theme_cluster"),
                "topic_key": ref.get("news_topic_key"),
                "race_name": ref.get("race_name"),
                "search_intent": ref.get("search_intent"),
                "search_intent_label": ref.get("search_intent_label"),
                "search_angle_label": ref.get("search_angle_label"),
                "days_to_race": ref.get("days_to_race"),
                "source_url": (ref.get("source_urls") or [""])[0],
                "score": order.get("priority"),
                "status": "write_order_created",
            }
        )

    os.makedirs(os.path.dirname(NEWS_HISTORY_PATH), exist_ok=True)
    with open(NEWS_HISTORY_PATH, "w", encoding="utf-8") as f:
        json.dump(history[-500:], f, ensure_ascii=False, indent=2)
    return state


def run_graph() -> WorkflowState:
    now = current_jst()
    state = WorkflowState(
        run_id=f"news-{now.strftime('%Y%m%d-%H%M%S')}-{stable_hash(str(now.timestamp()), 6)}",
        fetched_at=now.isoformat(),
    )

    nodes = [
        ("BuildQueries", build_queries_node),
        ("FetchTavily", fetch_tavily_node),
        ("FilterSources", filter_sources_node),
        ("ClusterTopics", cluster_topics_node),
        ("BuildWriteOrders", build_write_orders_node),
        ("PersistOrders", persist_orders_node),
    ]

    for name, node in nodes:
        print(f"[NewsTopicPlanner] Node start: {name}")
        state = node(state)
        print(
            "[NewsTopicPlanner] Node done: "
            f"{name} / raw={len(state.raw_results)} sources={len(state.source_cards)} "
            f"topics={len(state.topic_candidates)} orders={len(state.write_orders)}"
        )

    if state.issues:
        print("[NewsTopicPlanner] Issues:")
        for issue in state.issues:
            print(f"  - {issue}")

    if not state.write_orders:
        print("[NewsTopicPlanner] No news write orders generated.")

    return state


if __name__ == "__main__":
    if os.environ.get("KEIBA_NEWS_PIPELINE_ENABLED", "true").lower() in {"0", "false", "no"}:
        print("[NewsTopicPlanner] KEIBA_NEWS_PIPELINE_ENABLED=false. Skipping.")
    else:
        run_graph()
