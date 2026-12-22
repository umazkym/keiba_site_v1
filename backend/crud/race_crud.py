from sqlalchemy.orm import Session, joinedload, selectinload
from sqlalchemy import desc, or_, func, case, and_
from database import models
from core.race_name import display_race_name
from datetime import date, timedelta, datetime, timezone
from typing import Dict, Any, List, Optional
from collections import defaultdict
import time
import threading
import re
import unicodedata
from urllib.parse import quote, unquote

# ==============================================================================
# TTLキャッシュ（Neon通信量削減）
#
# 【OOMクラッシュ修正 - 2026-03-21】
#
# 症状: /predictions/2026-03-22 へのリクエストが毎回 503 を返す
# ログ: "Memory limit of 512 MiB exceeded with 583 MiB used"
#       → リクエストのたびにコンテナがOOMキルされ、無限再起動ループ
#
# 原因: joinedload(models.Race.matchup) が全レースのmatchupを一括ロード
#       16頭レース = 120通りの対戦組み合わせ × 対戦履歴 × ORMオーバーヘッド
#       47レース分を一括展開すると97MB超 → 他のデータと合計で512MB超過
#
# 修正: joinedload(matchup) を削除
#       matchupは /matchups/{race_id} エンドポイントで個別提供済み。
#       フロントエンドはレース詳細ページで個別に呼ぶため影響なし。
#       スキーマの matchup: Optional[Matchup] は None を返す形に変更。
# ==============================================================================

_JST = timezone(timedelta(hours=9))
_RESULTS_DONE_HOUR_JST = 6


class _TTLCache:
    """スレッドセーフ・最大エントリ数制限付きTTLキャッシュ（外部依存なし）"""

    def __init__(self, max_entries: int = 50):
        self._store: dict = {}
        self._lock = threading.Lock()
        self._max_entries = max_entries

    def get(self, key: str):
        with self._lock:
            entry = self._store.get(key)
            if entry is None:
                return None
            value, expires_at = entry
            if time.monotonic() < expires_at:
                return value
            del self._store[key]
            return None

    def set(self, key: str, value, ttl_seconds: int):
        with self._lock:
            if key not in self._store and len(self._store) >= self._max_entries:
                oldest = min(self._store, key=lambda k: self._store[k][1])
                del self._store[oldest]
            self._store[key] = (value, time.monotonic() + ttl_seconds)

    def invalidate(self, key: str):
        with self._lock:
            self._store.pop(key, None)

    def invalidate_prefix(self, prefix: str):
        with self._lock:
            for key in [key for key in self._store if key.startswith(prefix)]:
                del self._store[key]

    def clear(self):
        with self._lock:
            self._store.clear()


_predictions_cache = _TTLCache(max_entries=50)
_top_payout_cache = _TTLCache(max_entries=10)
_sitemap_cache = _TTLCache(max_entries=5)
_weekly_grade_cache = _TTLCache(max_entries=5)
_special_pick_cache = _TTLCache(max_entries=10)
_matchup_cache = _TTLCache(max_entries=30)
_accuracy_cache = _TTLCache(max_entries=5)
_article_preview_cache = _TTLCache(max_entries=100)
_race_detail_cache = _TTLCache(max_entries=200)


_VENUE_SLUGS = {
    "札幌": "sapporo", "函館": "hakodate", "福島": "fukushima", "新潟": "niigata",
    "東京": "tokyo", "中山": "nakayama", "中京": "chukyo", "京都": "kyoto",
    "阪神": "hanshin", "小倉": "kokura", "門別": "monbetsu", "盛岡": "morioka",
    "水沢": "mizusawa", "浦和": "urawa", "船橋": "funabashi", "大井": "ohi",
    "川崎": "kawasaki", "金沢": "kanazawa", "笠松": "kasamatsu", "名古屋": "nagoya",
    "園田": "sonoda", "姫路": "himeji", "高知": "kochi", "佐賀": "saga",
    "帯広": "obihiro", "帯広ば": "obihiro", "ばんえい帯広": "obihiro",
}


def _normalize_article_race_name(value: str) -> str:
    """記事とDBのレース名を一意照合するための保守的な正規化。"""
    normalized = unicodedata.normalize("NFKC", value or "")
    normalized = re.sub(r"20\d{2}年?", "", normalized)
    normalized = re.sub(r"^第\d+回", "", normalized)
    normalized = re.sub(
        r"[（(]?(?:Jpn|G)(?:[123]|I{1,3})[)）]?$",
        "",
        normalized,
        flags=re.IGNORECASE,
    )
    normalized = re.sub(r"[\s　・･()（）【】「」『』\[\]｜|:：_-]", "", normalized)
    return normalized.casefold()


def _article_race_url(race: models.Race) -> str:
    venue_name = re.sub(r"\s+", "", (race.venue_name or "").replace("競馬場", ""))
    venue = _VENUE_SLUGS.get(venue_name, quote(venue_name.lower()))
    return f"/races/{race.race_date.isoformat()}/{venue}/{race.race_number}"


def _article_preview_cache_ttl(target_date: date) -> int:
    """記事プレビューは現在・未来を5分、過去を1時間キャッシュする。"""
    return 3600 if target_date < datetime.now(_JST).date() else 300


def get_article_race_preview(db: Session, target_date: date, race_name: str) -> Dict[str, Any]:
    """
    記事導線用の最小レスポンスを返す。

    同日内で正規化名が一意に一致した場合だけレースを返し、部分一致や推測は行わない。
    """
    normalized_name = _normalize_article_race_name(race_name)
    cache_key = f"article_preview:{target_date.isoformat()}:{normalized_name}"
    cached = _article_preview_cache.get(cache_key)
    if cached is not None:
        return cached

    now = datetime.now(timezone.utc)
    if not normalized_name:
        result = {"status": "not_found", "race": None, "top_predictions": [], "as_of": now}
        _article_preview_cache.set(cache_key, result, _article_preview_cache_ttl(target_date))
        return result

    races = (
        db.query(models.Race)
        .options(selectinload(models.Race.predictions))
        .filter(models.Race.race_date == target_date)
        .order_by(models.Race.venue_name, models.Race.race_number)
        .all()
    )
    matched = [race for race in races if _normalize_article_race_name(race.race_name) == normalized_name]
    if len(matched) != 1:
        result = {"status": "not_found", "race": None, "top_predictions": [], "as_of": now}
        _article_preview_cache.set(cache_key, result, _article_preview_cache_ttl(target_date))
        return result

    race = matched[0]
    predictions = sorted(
        [item for item in race.predictions if item.deviation_score is not None],
        key=lambda item: (
            item.deviation_score is not None,
            item.deviation_score if item.deviation_score is not None else float("-inf"),
            -item.horse_number,
        ),
        reverse=True,
    )[:3]
    status = "available" if predictions else "race_only"
    result = {
        "status": status,
        "race": {
            "id": race.id,
            "race_date": race.race_date,
            "venue_name": race.venue_name,
            "race_number": race.race_number,
            "race_name": display_race_name(race.race_name),
            "course_type": race.course_type,
            "distance": race.distance,
            "race_url": _article_race_url(race),
        },
        "top_predictions": [
            {
                "horse_number": item.horse_number,
                "horse_name": item.horse_name,
                "deviation_score": item.deviation_score,
                "mark": item.mark,
            }
            for item in predictions
        ],
        "as_of": now,
    }
    _article_preview_cache.set(cache_key, result, _article_preview_cache_ttl(target_date))
    return result


def invalidate_predictions_cache(target_date: date) -> None:
    """同一プロセス内のキャッシュを強制削除（GitHub Actions→Render間は不可）"""
    _predictions_cache.invalidate(f"pred_{target_date.isoformat()}")
    _race_detail_cache.invalidate_prefix(f"race_detail:{target_date.isoformat()}:")


def _get_cache_ttl(target_date: date, has_data: bool, has_results: bool = True) -> int:
    """日付・時刻・データ有無に応じた TTL（秒）を返す"""
    if not has_data:
        return 60  # 空データは60秒のみ（パイプライン完了後に自動更新）

    today = datetime.now(_JST).date()

    if target_date < today and not has_results:
        return 60  # 過去日の予想はあるが結果未反映なら、SNS・表示用に長時間キャッシュしない

    age_days = (today - target_date).days
    if age_days >= 15:
        return 2592000  # 15日以上前: 30日

    if age_days >= 2:
        return 86400  # 2〜14日前: 24時間

    if target_date == today - timedelta(days=1):
        now_jst = datetime.now(_JST)
        if now_jst.hour >= _RESULTS_DONE_HOUR_JST:
            return 14400  # 昨日・結果確定後: 4時間
        else:
            return 300    # 昨日・結果未確定: 5分

    if target_date == today:
        return 900   # 当日: 15分

    return 1800  # 翌日以降: 30分


def _published_entity_ids(
    db: Session,
    entity_type: str,
    entity_ids: List[str],
) -> set[str]:
    """検索公開済みの詳細ページIDを一括取得する。"""
    normalized_ids = sorted({str(entity_id) for entity_id in entity_ids if entity_id})
    if not normalized_ids:
        return set()
    rows = (
        db.query(models.DataPagePublication.entity_id)
        .filter(
            models.DataPagePublication.entity_type == entity_type,
            models.DataPagePublication.entity_id.in_(normalized_ids),
            models.DataPagePublication.status == "published",
        )
        .all()
    )
    return {str(row[0]) for row in rows}


# 地方の出馬表では、発表前の馬場・天候が「−」（U+2212）などの記号で入っている。値として返すと
# レース見出しに「馬場 −」と出るため、記号だけの値は未発表（None）として扱う。
# 空白は strip で落ちるため含めない。ハイフン類・長音・波ダッシュ・中黒・句点・疑問符
_PLACEHOLDER_CONDITION_CHARS = set(
    "-~.*?"
    "‐‑‒–—―−"
    "－ー～・．？"
)


def _known_condition(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text or all(char in _PLACEHOLDER_CONDITION_CHARS for char in text):
        return None
    return text


def _serialize_race_for_cache(
    race,
    advantages: list,
    published_horse_ids: set[str] | None = None,
    jockey_names: Dict[str, str] | None = None,
) -> dict:
    """
    SQLAlchemy オブジェクトを純粋な dict に変換してキャッシュする。

    ★ matchup は含めない（OOM修正）
       matchupデータは /matchups/{race_id} エンドポイントで個別提供する。
       メインレスポンスに含めるとOOMクラッシュの原因になる。
    """
    return {
        'id': race.id,
        'race_date': race.race_date,
        'venue_name': race.venue_name,
        'race_number': race.race_number,
        # gradeは整形前の生のレース名から判定する。地方重賞は名前の末尾に
        # 付く「重賞」表記が唯一の判定材料なので、順序を入れ替えないこと。
        'grade': _detect_grade(race.race_name, race.race_type),
        'race_name': display_race_name(race.race_name),
        'course_type': race.course_type,
        'distance': race.distance,
        # レース見出しに出す条件。出馬表の取得時に入るため、発表前は None のことがある。
        'total_horses': race.total_horses,
        'ground_condition': _known_condition(race.ground_condition),
        'weather': _known_condition(race.weather),
        'ai_analysis_text': race.ai_analysis_text,
        'predictions': [
            {
                'horse_id': p.horse_id,
                'horse_name': p.horse_name,
                'horse_number': p.horse_number,
                'waku_number': p.waku_number,
                'deviation_score': p.deviation_score,
                'mark': p.mark,
                'start_1c_indicator': p.start_1c_indicator,
                'unpredictable_reason': p.unpredictable_reason,
                'detail_page_indexable': p.horse_id in (published_horse_ids or set()),
                # 騎手名はレース詳細だけで渡す（日別一覧では None）
                'jockey_name': (jockey_names or {}).get(p.horse_id),
            }
            for p in sorted(
                race.predictions,
                key=lambda p: p.deviation_score if p.deviation_score is not None else -float('inf'),
                reverse=True
            )
        ],
        # ★ matchup を None に固定（OOMクラッシュ修正）
        # matchup は /matchups/{race_id} エンドポイントで個別取得する設計
        'matchup': None,
        'horse_number_advantages': [
            {'horse_number': a.horse_number, 'advantage_score': a.advantage_score}
            for a in advantages
        ],
        'results': [
            {
                'horse_id': r.horse_id,
                'horse_number': r.horse_number,
                'rank': r.rank,
                'horse_name': r.horse.name if r.horse else 'N/A',
            }
            for r in race.results
        ],
    }


def _jockey_names_for_race(db: Session, race_id: str) -> Dict[str, str]:
    """1レース分の馬IDと騎手名の対応。騎手の発表前は空になる。"""
    rows = (
        db.query(models.Result.horse_id, models.Jockey.name)
        .join(models.Jockey, models.Result.jockey_id == models.Jockey.id)
        .filter(models.Result.race_id == race_id)
        .all()
    )
    return {str(horse_id): name.strip() for horse_id, name in rows if horse_id and name and name.strip()}


def get_predictions_by_date(db: Session, target_date: date) -> Dict[str, Any]:
    """
    指定日のレース予測を返す（TTLキャッシュ付き）。
    キャッシュヒット時はDBへの接続ゼロ。
    """
    cache_key = f"pred_{target_date.isoformat()}"
    cached = _predictions_cache.get(cache_key)
    if cached is not None:
        return cached

    valid_race_ids_query = db.query(models.Prediction.race_id)\
        .join(models.Race, models.Race.id == models.Prediction.race_id)\
        .filter(models.Race.race_date == target_date)\
        .distinct()

    # ★ joinedload(models.Race.matchup) を削除（OOMクラッシュ修正）
    # matchupは /matchups/{race_id} エンドポイントで個別提供するため不要
    races_with_preds = db.query(models.Race)\
        .options(
            # 複数の一対多リレーションをjoinedloadすると、
            # predictions件数 × results件数の直積になり、DB通信量が膨らむ。
            # selectinloadで個別取得し、返却内容を維持したまま行数を抑える。
            selectinload(models.Race.predictions),
            selectinload(models.Race.results).selectinload(models.Result.horse),
            # joinedload(models.Race.matchup) ← 削除: OOMの原因
        )\
        .filter(models.Race.id.in_(valid_race_ids_query))\
        .order_by(models.Race.venue_name, models.Race.race_number)\
        .all()

    if not races_with_preds:
        empty = {"jra": [], "nar": []}
        _predictions_cache.set(cache_key, empty, 60)
        return empty

    published_horse_ids = _published_entity_ids(
        db,
        "horse",
        [prediction.horse_id for race in races_with_preds for prediction in race.predictions],
    )

    race_conditions = {
        (race.venue_name, race.course_type, race.distance)
        for race in races_with_preds
        if race.venue_name and race.course_type and race.distance
    }

    advantages_map = defaultdict(list)
    if race_conditions:
        filters = [
            (models.HorseNumberAdvantage.venue_name == v_name) &
            (models.HorseNumberAdvantage.course_type == c_type) &
            (models.HorseNumberAdvantage.distance == dist)
            for v_name, c_type, dist in race_conditions
        ]
        for adv in db.query(models.HorseNumberAdvantage).filter(or_(*filters)).all():
            advantages_map[(adv.venue_name, adv.course_type, adv.distance)].append(adv)
        for key in advantages_map:
            advantages_map[key].sort(key=lambda x: x.horse_number)

    jra_venues: Dict[str, List] = defaultdict(list)
    nar_venues: Dict[str, List] = defaultdict(list)

    for race in races_with_preds:
        advantages = advantages_map.get(
            (race.venue_name, race.course_type, race.distance), []
        ) if race.venue_name and race.course_type and race.distance else []

        race_dict = _serialize_race_for_cache(race, advantages, published_horse_ids)

        if race.race_type == '中央':
            jra_venues[race.venue_name].append(race_dict)
        elif race.race_type == '地方':
            nar_venues[race.venue_name].append(race_dict)

    jra_result = [{"venue_name": v, "races": r} for v, r in jra_venues.items()]
    nar_result = [{"venue_name": v, "races": r} for v, r in nar_venues.items()]
    result = {"jra": jra_result, "nar": nar_result}

    has_data = bool(jra_result or nar_result)
    has_results = (
        all(bool(race.results) for race in races_with_preds)
        if target_date < datetime.now(_JST).date()
        else any(race.results for race in races_with_preds)
    )
    _predictions_cache.set(cache_key, result, _get_cache_ttl(target_date, has_data, has_results))
    return result


def _venue_names_for_slug(venue_slug: str) -> List[str]:
    """安定URLのslugをDB上の競馬場名候補へ変換する。"""
    try:
        decoded = unquote(venue_slug).strip()
    except (UnicodeDecodeError, ValueError):
        return []
    normalized_slug = decoded.casefold()
    names = [
        venue_name
        for venue_name, slug in _VENUE_SLUGS.items()
        if slug.casefold() == normalized_slug
    ]
    if names:
        return names
    if re.fullmatch(r"[a-z0-9-]+", normalized_slug):
        return []
    normalized_name = re.sub(r"\s+", "", decoded.replace("競馬場", ""))
    return [normalized_name] if normalized_name else []


def get_prediction_detail(
    db: Session,
    target_date: date,
    venue_slug: str,
    race_number: int,
) -> Optional[Dict[str, Any]]:
    """レース詳細ページ用に対象レース1件と最小限の場内導線だけを返す。"""
    normalized_slug = venue_slug.strip().casefold()
    cache_key = f"race_detail:{target_date.isoformat()}:{normalized_slug}:{race_number}"
    cached = _race_detail_cache.get(cache_key)
    if cached is not None:
        return cached

    venue_names = _venue_names_for_slug(venue_slug)
    if not venue_names or not 1 <= race_number <= 18:
        return None

    race = (
        db.query(models.Race)
        .options(
            selectinload(models.Race.predictions),
            selectinload(models.Race.results).selectinload(models.Result.horse),
        )
        .filter(
            models.Race.race_date == target_date,
            models.Race.venue_name.in_(venue_names),
            models.Race.race_number == race_number,
        )
        .first()
    )
    if race is None or not race.predictions:
        return None

    # 予測のないレースは詳細ページが404になるため、場内ナビのリンク対象から外す。
    race_numbers = [
        int(row[0])
        for row in (
            db.query(models.Race.race_number)
            .join(models.Prediction, models.Prediction.race_id == models.Race.id)
            .filter(
                models.Race.race_date == target_date,
                models.Race.venue_name == race.venue_name,
            )
            .distinct()
            .order_by(models.Race.race_number)
            .all()
        )
    ]
    advantages = []
    if race.venue_name and race.course_type and race.distance:
        advantages = (
            db.query(models.HorseNumberAdvantage)
            .filter(
                models.HorseNumberAdvantage.venue_name == race.venue_name,
                models.HorseNumberAdvantage.course_type == race.course_type,
                models.HorseNumberAdvantage.distance == race.distance,
            )
            .order_by(models.HorseNumberAdvantage.horse_number)
            .all()
        )
    published_horse_ids = _published_entity_ids(
        db,
        "horse",
        [prediction.horse_id for prediction in race.predictions],
    )
    result = {
        "race_type": race.race_type,
        "venue_name": race.venue_name,
        "race": _serialize_race_for_cache(
            race,
            advantages,
            published_horse_ids,
            _jockey_names_for_race(db, race.id),
        ),
        "race_numbers": race_numbers,
    }
    has_results = bool(race.results) if target_date < datetime.now(_JST).date() else True
    _race_detail_cache.set(
        cache_key,
        result,
        _get_cache_ttl(target_date, has_data=True, has_results=has_results),
    )
    return result


def get_special_pick_for_date(db: Session, target_date: date) -> Optional[models.Prediction]:
    cache_key = f"special_pick_{target_date.isoformat()}"
    cached = _special_pick_cache.get(cache_key)
    if cached is not None:
        return cached

    result = db.query(models.Prediction)\
        .join(models.Race, models.Prediction.race_id == models.Race.id)\
        .filter(models.Race.race_date == target_date)\
        .filter(models.Prediction.deviation_score.isnot(None))\
        .order_by(desc(models.Prediction.deviation_score))\
        .first()

    # データの有無に関わらずキャッシュ（15分）
    _special_pick_cache.set(cache_key, result, 900)
    return result


def get_filtered_matchups_for_race(
    db: Session, race_id: str, start_date: date, end_date: date
) -> Optional[Dict[str, Any]]:
    cache_key = f"matchup_{race_id}_{start_date}_{end_date}"
    cached = _matchup_cache.get(cache_key)
    if cached is not None:
        return cached

    horse_results = db.query(models.Result.horse_id).filter(
        models.Result.race_id == race_id
    ).all()
    if not horse_results:
        return None
    horse_ids = [r.horse_id for r in horse_results]
    from crud.matchup_calculator import calculate_matchups
    result = calculate_matchups(db, horse_ids, start_date, end_date)

    # マッチアップデータは変化頻度が低い（1時間キャッシュ）
    _matchup_cache.set(cache_key, result, 3600)
    return result


def _build_hit_condition(top_preds_sq):
    return case(
        (
            models.RaceReturn.bet_type == 'wakuren',
            and_(
                models.RaceReturn.number_1 == func.any(top_preds_sq.c.top_waku_numbers),
                models.RaceReturn.number_2 == func.any(top_preds_sq.c.top_waku_numbers)
            )
        ),
        (
            models.RaceReturn.bet_type.in_(['tansho', 'fukusho']),
            models.RaceReturn.number_1 == func.any(top_preds_sq.c.top_horse_numbers)
        ),
        (
            models.RaceReturn.bet_type.in_(['umaren', 'wide', 'umatan']),
            and_(
                models.RaceReturn.number_1 == func.any(top_preds_sq.c.top_horse_numbers),
                models.RaceReturn.number_2 == func.any(top_preds_sq.c.top_horse_numbers)
            )
        ),
        (
            models.RaceReturn.bet_type.in_(['sanrenpuku', 'sanrentan']),
            and_(
                models.RaceReturn.number_1 == func.any(top_preds_sq.c.top_horse_numbers),
                models.RaceReturn.number_2 == func.any(top_preds_sq.c.top_horse_numbers),
                models.RaceReturn.number_3 == func.any(top_preds_sq.c.top_horse_numbers)
            )
        ),
        else_=False
    )


_BET_TYPE_MAP_JA = {
    'tansho': '単勝', 'fukusho': '複勝', 'wakuren': '枠連', 'umaren': '馬連',
    'wide': 'ワイド', 'umatan': '馬単', 'sanrenpuku': '3連複', 'sanrentan': '3連単'
}


def _format_hit(hit, str_date: bool = False) -> dict:
    delim = '→' if hit.bet_type in ['umatan', 'sanrentan'] else '-'
    nums = [str(n) for n in [hit.number_1, hit.number_2, hit.number_3] if n is not None]
    return {
        "race_id": hit.race_id,
        "race_date": hit.race_date.strftime('%Y-%m-%d') if str_date else hit.race_date,
        "venue_name": hit.venue_name,
        "race_number": hit.race_number,
        "race_name": display_race_name(hit.race_name),
        "bet_type": _BET_TYPE_MAP_JA.get(hit.bet_type, hit.bet_type),
        "winning_numbers": delim.join(nums),
        "payout": hit.payout
    }


def get_top_payout_hits(db: Session, days: int = 7, limit: int = 5) -> List[Dict[str, Any]]:
    cache_key = f"top_hits_{days}_{limit}"
    cached = _top_payout_cache.get(cache_key)
    if cached is not None:
        return cached

    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=days - 1)

    top_preds_sq = db.query(
        models.Prediction.race_id,
        func.array_agg(models.Prediction.horse_number).label('top_horse_numbers'),
        func.array_agg(models.Prediction.waku_number).label('top_waku_numbers')
    ).filter(
        models.Prediction.mark.in_(['◎', '〇', '▲', '△', '☆'])
    ).group_by(models.Prediction.race_id).subquery('top_preds_sq')

    results = db.query(
        models.Race.id.label("race_id"),
        models.Race.race_date, models.Race.venue_name,
        models.Race.race_number, models.Race.race_name,
        models.RaceReturn.bet_type, models.RaceReturn.payout,
        models.RaceReturn.number_1, models.RaceReturn.number_2, models.RaceReturn.number_3,
    ).select_from(models.RaceReturn)\
     .join(models.Race, models.RaceReturn.race_id == models.Race.id)\
     .join(top_preds_sq, models.RaceReturn.race_id == top_preds_sq.c.race_id)\
     .filter(
         models.Race.race_date.between(start_date, end_date),
         _build_hit_condition(top_preds_sq)
     )\
     .order_by(desc(models.RaceReturn.payout))\
     .limit(limit)\
     .all()

    hits = [_format_hit(r) for r in results]
    _top_payout_cache.set(cache_key, hits, 3600)
    return hits


def get_high_payout_hits_for_date(db: Session, target_date: date) -> List[Dict[str, Any]]:
    top_preds_sq = db.query(
        models.Prediction.race_id,
        func.array_agg(models.Prediction.horse_number).label('top_horse_numbers'),
        func.array_agg(models.Prediction.waku_number).label('top_waku_numbers')
    ).filter(
        models.Prediction.mark.in_(['◎', '〇', '▲', '△', '☆'])
    ).group_by(models.Prediction.race_id).subquery('top_preds_sq')

    results = db.query(
        models.Race.id.label("race_id"),
        models.Race.race_date, models.Race.venue_name,
        models.Race.race_number, models.Race.race_name,
        models.RaceReturn.bet_type, models.RaceReturn.payout,
        models.RaceReturn.number_1, models.RaceReturn.number_2, models.RaceReturn.number_3,
    ).select_from(models.RaceReturn)\
     .join(models.Race, models.RaceReturn.race_id == models.Race.id)\
     .join(top_preds_sq, models.RaceReturn.race_id == top_preds_sq.c.race_id)\
     .filter(
         models.Race.race_date == target_date,
         models.RaceReturn.payout >= 10000,
         _build_hit_condition(top_preds_sq)
     )\
     .order_by(desc(models.RaceReturn.payout))\
     .all()

    return [_format_hit(r, str_date=True) for r in results]


def _rate(label: str, hits: int, total: int, races: int) -> Dict[str, Any]:
    return {
        "label": label,
        "races": races,
        "rate": round((hits / total) * 100, 1) if total else 0.0,
        "hits": hits,
        "total": total,
    }


def _distance_bucket(distance: Optional[int]) -> str:
    if distance is None:
        return "距離不明"
    if distance <= 1400:
        return "短距離（1400m以下）"
    if distance <= 1800:
        return "マイル前後（1600〜1800m）"
    if distance <= 2200:
        return "中距離（2000〜2200m）"
    return "長距離（2400m以上）"


def get_prediction_accuracy_summary(db: Session, days: int = 30) -> Dict[str, Any]:
    safe_days = max(7, min(days, 180))
    cache_key = f"accuracy_summary_{safe_days}"
    cached = _accuracy_cache.get(cache_key)
    if cached is not None:
        return cached

    end_date = date.today() - timedelta(days=1)
    start_date = end_date - timedelta(days=safe_days - 1)

    rows = db.query(
        models.Race.id.label("race_id"),
        models.Race.race_date,
        models.Race.venue_name,
        models.Race.race_number,
        models.Race.race_name,
        models.Race.course_type,
        models.Race.distance,
        models.Prediction.horse_id,
        models.Prediction.horse_name,
        models.Prediction.deviation_score,
        models.Result.rank,
    ).select_from(models.Prediction)\
     .join(models.Race, models.Prediction.race_id == models.Race.id)\
     .join(
        models.Result,
        and_(
            models.Result.race_id == models.Prediction.race_id,
            models.Result.horse_id == models.Prediction.horse_id,
        ),
     )\
     .filter(
        models.Race.race_date.between(start_date, end_date),
        models.Prediction.deviation_score.isnot(None),
        models.Result.rank.isnot(None),
     )\
     .order_by(models.Race.race_date.desc(), models.Race.id, desc(models.Prediction.deviation_score))\
     .all()

    grouped: Dict[str, List[Any]] = defaultdict(list)
    for row in rows:
        grouped[row.race_id].append(row)

    race_groups = [sorted(items, key=lambda item: item.deviation_score or 0, reverse=True) for items in grouped.values()]
    race_count = len(race_groups)

    top1_win_hits = 0
    top1_place_hits = 0
    top3_place_hits = 0
    top3_total = 0
    condition_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"races": 0, "top1_place": 0, "top3_place": 0, "top3_total": 0})
    distance_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"races": 0, "top1_place": 0, "top3_place": 0, "top3_total": 0})
    venue_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"races": 0, "top1_place": 0, "top3_place": 0, "top3_total": 0})
    score_band_stats: Dict[str, Dict[str, int]] = defaultdict(lambda: {"races": 0, "top1_place": 0, "top3_place": 0, "top3_total": 0})
    misses: List[Dict[str, Any]] = []

    for predictions in race_groups:
        top1 = predictions[0]
        top3 = predictions[:3]
        top1_rank = top1.rank
        top1_placed = top1_rank is not None and top1_rank <= 3

        if top1_rank == 1:
            top1_win_hits += 1
        if top1_placed:
            top1_place_hits += 1
        else:
            misses.append({
                "race_date": top1.race_date,
                "venue_name": top1.venue_name,
                "race_number": top1.race_number,
                "race_name": display_race_name(top1.race_name),
                "horse_name": top1.horse_name,
                "deviation_score": round(top1.deviation_score or 0, 2),
                "rank": top1.rank,
                "course_type": top1.course_type,
                "distance": top1.distance,
            })

        top3_hits = sum(1 for item in top3 if item.rank is not None and item.rank <= 3)
        top3_place_hits += top3_hits
        top3_total += len(top3)

        course_label = top1.course_type or "不明"
        bucket = _distance_bucket(top1.distance)
        score = float(top1.deviation_score or 0)
        if score >= 70:
            score_band = "70以上"
        elif score >= 65:
            score_band = "65〜69.9"
        elif score >= 60:
            score_band = "60〜64.9"
        elif score >= 55:
            score_band = "55〜59.9"
        else:
            score_band = "54.9以下"
        for store, label in [
            (condition_stats, course_label),
            (distance_stats, bucket),
            (venue_stats, top1.venue_name or "不明"),
            (score_band_stats, score_band),
        ]:
            store[label]["races"] += 1
            if top1_placed:
                store[label]["top1_place"] += 1
            store[label]["top3_place"] += top3_hits
            store[label]["top3_total"] += len(top3)

    def serialize_conditions(store: Dict[str, Dict[str, int]]) -> List[Dict[str, Any]]:
        return [
            {
                "label": label,
                "races": stats["races"],
                "top1_place_rate": round((stats["top1_place"] / stats["races"]) * 100, 1) if stats["races"] else 0.0,
                "top3_place_rate": round((stats["top3_place"] / stats["top3_total"]) * 100, 1) if stats["top3_total"] else 0.0,
            }
            for label, stats in sorted(store.items(), key=lambda item: item[1]["races"], reverse=True)
        ]

    result = {
        "start_date": start_date,
        "end_date": end_date,
        "race_count": race_count,
        "top1_win": _rate("AI偏差値1位の勝率", top1_win_hits, race_count, race_count),
        "top1_place": _rate("AI偏差値1位の複勝率", top1_place_hits, race_count, race_count),
        "top3_place": _rate("AI偏差値上位3頭の複勝内率", top3_place_hits, top3_total, race_count),
        "by_course_type": serialize_conditions(condition_stats),
        "by_distance": serialize_conditions(distance_stats),
        "by_venue": serialize_conditions(venue_stats),
        "by_score_band": serialize_conditions(score_band_stats),
        "recent_misses": misses[:6],
    }

    _accuracy_cache.set(cache_key, result, 3600)
    return result


def get_all_race_urls(db: Session) -> List[Dict[str, Any]]:
    cache_key = "sitemap_all_race_urls"
    cached = _sitemap_cache.get(cache_key)
    if cached is not None:
        return cached

    query = db.query(
        models.Race.race_date, models.Race.venue_name, models.Race.race_number
    ).filter(
        models.Race.predictions.any(),
        models.Race.venue_name.isnot(None),
        models.Race.race_number.isnot(None),
    ).order_by(models.Race.race_date.desc())

    result = [
        {"race_date": r.race_date.strftime('%Y-%m-%d'),
         "venue_name": r.venue_name, "race_number": r.race_number}
        for r in query.yield_per(200)
    ]

    # サイトマップは1日1回更新で十分（24時間キャッシュ）
    _sitemap_cache.set(cache_key, result, 86400)
    return result


def get_heavy_stakes_race_urls(db: Session) -> List[Dict[str, Any]]:
    cache_key = "sitemap_heavy_stakes_urls"
    cached = _sitemap_cache.get(cache_key)
    if cached is not None:
        return cached

    results = db.query(
        models.Race.race_date, models.Race.venue_name,
        models.Race.race_number, models.Race.race_name
    ).filter(
        models.Race.predictions.any(),
        models.Race.venue_name.isnot(None),
        models.Race.race_number.isnot(None),
        models.Race.race_name.isnot(None),
        or_(
            models.Race.race_name.like('%G1%'),
            models.Race.race_name.like('%G2%'),
            models.Race.race_name.like('%G3%'),
            models.Race.race_name.like('%GⅠ%'),
            models.Race.race_name.like('%GⅡ%'),
            models.Race.race_name.like('%GⅢ%'),
            models.Race.race_name.like('%Ｇ１%'),
            models.Race.race_name.like('%Ｇ２%'),
            models.Race.race_name.like('%Ｇ３%'),
            models.Race.race_name.like('%J・G%'),
        )
    ).order_by(models.Race.race_date.desc()).all()

    data = [
        {"race_date": r.race_date.strftime('%Y-%m-%d'),
         "venue_name": r.venue_name, "race_number": r.race_number}
        for r in results
    ]

    # 重賞サイトマップも1日1回更新で十分（24時間キャッシュ）
    _sitemap_cache.set(cache_key, data, 86400)
    return data


# ============================================================
# JRA中央競馬 重賞レース名辞書（2026年公式カレンダー準拠）
#
# 用途: グレード接尾辞のないレース名を G1/G2/G3 に分類する辞書。
#       2024-12 以降の中央のデータは「毎日王冠」のように接尾辞がなく、
#       _detect_grade() はこの辞書の完全一致で判定している。
#       完全一致だけで照合する（部分一致・前方一致はしない）。
#       「赤富士S」「初富士S」「中京日経賞」など、重賞名を含むだけの
#       条件戦を重賞にしてしまうため（2026-10-04）。
#       新しい表記が出たら、ここにキーを足す。
#
# 表記ゆれ対応:
#   - 正式名称 + 略称（S, C, T, H 等）の両方を登録
#   - 半角/全角数字の両方を登録（2歳/２歳 等）
#   - netkeiba 表示名も登録（弥生賞 ← 弥生賞ディープインパクト記念）
# ============================================================
_JRA_GRADE_RACES: Dict[str, str] = {
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G1 — 平地
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "フェブラリーS": "G1", "フェブラリーステークス": "G1",
    "高松宮記念": "G1",
    "大阪杯": "G1", "産経大阪杯": "G1",
    "桜花賞": "G1",
    "皐月賞": "G1",
    "天皇賞（春）": "G1", "天皇賞・春": "G1", "天皇賞(春)": "G1",
    "NHKマイルC": "G1", "NHKマイルカップ": "G1",
    "ヴィクトリアマイル": "G1", "ヴィクトリアM": "G1",
    "オークス": "G1", "優駿牝馬": "G1",
    "日本ダービー": "G1", "東京優駿": "G1",
    "安田記念": "G1",
    "宝塚記念": "G1",
    "スプリンターズS": "G1", "スプリンターズステークス": "G1",
    "秋華賞": "G1",
    "菊花賞": "G1",
    "天皇賞（秋）": "G1", "天皇賞・秋": "G1", "天皇賞(秋)": "G1",
    "エリザベス女王杯": "G1",
    "マイルCS": "G1", "マイルチャンピオンシップ": "G1",
    "ジャパンC": "G1", "ジャパンカップ": "G1",
    "チャンピオンズC": "G1", "チャンピオンズカップ": "G1",
    "阪神ジュベナイルフィリーズ": "G1", "阪神JF": "G1",
    "阪神ジュベナイルF": "G1",
    "朝日杯フューチュリティステークス": "G1", "朝日杯FS": "G1",
    "朝日杯フューチュリティS": "G1",
    "有馬記念": "G1",
    "ホープフルS": "G1", "ホープフルステークス": "G1",
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G1 — 障害 (JG1)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "中山グランドジャンプ": "G1",
    "中山大障害": "G1",
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G2 — 平地
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "日経新春杯": "G2",
    "アメリカJCC": "G2", "AJCC": "G2",
    "アメリカジョッキークラブカップ": "G2",
    "プロキオンS": "G2", "プロキオンステークス": "G2",
    "京都記念": "G2",
    "チューリップ賞": "G2",
    "フィリーズレビュー": "G2",
    "弥生賞ディープインパクト記念": "G2", "弥生賞": "G2",
    "スプリングS": "G2", "スプリングステークス": "G2",
    "金鯱賞": "G2",
    "阪神大賞典": "G2",
    "日経賞": "G2",
    "中山記念": "G2",
    "ニュージーランドトロフィー": "G2", "ニュージーランドT": "G2",
    "阪神牝馬S": "G2", "阪神牝馬ステークス": "G2",
    "青葉賞": "G2",
    "フローラS": "G2", "フローラステークス": "G2",
    "マイラーズC": "G2", "マイラーズカップ": "G2",
    "読売マイラーズC": "G2",
    "京王杯スプリングカップ": "G2", "京王杯スプリングC": "G2",
    "京王杯SC": "G2",
    "京都新聞杯": "G2",
    "目黒記念": "G2",
    "紫苑S": "G2", "紫苑ステークス": "G2",
    "セントウルS": "G2", "セントウルステークス": "G2",
    "セントライト記念": "G2",
    "ローズS": "G2", "ローズステークス": "G2",
    "オールカマー": "G2",
    "神戸新聞杯": "G2",
    "毎日王冠": "G2",
    "京都大賞典": "G2",
    "アイルランドトロフィー": "G2", "アイルランドT": "G2",
    "スワンS": "G2", "スワンステークス": "G2",
    "富士S": "G2", "富士ステークス": "G2",
    "京王杯2歳S": "G2", "京王杯2歳ステークス": "G2",
    "京王杯２歳S": "G2", "京王杯２歳ステークス": "G2",
    "アルゼンチン共和国杯": "G2",
    "デイリー杯2歳S": "G2", "デイリー杯2歳ステークス": "G2",
    "デイリー杯２歳S": "G2", "デイリー杯２歳ステークス": "G2",
    "東京スポーツ杯2歳ステークス": "G2", "東スポ杯2歳S": "G2",
    "東京スポーツ杯２歳ステークス": "G2", "東スポ杯２歳S": "G2",
    "ステイヤーズS": "G2", "ステイヤーズステークス": "G2",
    "阪神C": "G2", "阪神カップ": "G2",
    "札幌記念": "G2",
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G2 — 障害 (JG2)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "阪神スプリングジャンプ": "G2",
    "京都ハイジャンプ": "G2",
    "東京ハイジャンプ": "G2",
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G3 — 平地
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "中山金杯": "G3",
    "京都金杯": "G3",
    "フェアリーS": "G3", "フェアリーステークス": "G3",
    "シンザン記念": "G3",
    "京成杯": "G3",
    "小倉牝馬S": "G3", "小倉牝馬ステークス": "G3",
    "根岸S": "G3", "根岸ステークス": "G3",
    "シルクロードS": "G3", "シルクロードステークス": "G3",
    "東京新聞杯": "G3",
    "きさらぎ賞": "G3",
    "クイーンC": "G3", "クイーンカップ": "G3",
    "共同通信杯": "G3",
    "ダイヤモンドS": "G3", "ダイヤモンドステークス": "G3",
    "阪急杯": "G3",
    "小倉大賞典": "G3",
    "オーシャンS": "G3", "オーシャンステークス": "G3",
    "中山牝馬S": "G3", "中山牝馬ステークス": "G3",
    "毎日杯": "G3",
    "フラワーC": "G3", "フラワーカップ": "G3",
    "ファルコンS": "G3", "ファルコンステークス": "G3",
    "愛知杯": "G3",
    "マーチS": "G3", "マーチステークス": "G3",
    "ダービー卿CT": "G3", "ダービー卿チャレンジトロフィー": "G3",
    "ダービー卿チャレンジT": "G3",
    "チャーチルダウンズC": "G3", "チャーチルダウンズカップ": "G3",
    "アンタレスS": "G3", "アンタレスステークス": "G3",
    "福島牝馬S": "G3", "福島牝馬ステークス": "G3",
    "ユニコーンS": "G3", "ユニコーンステークス": "G3",
    "エプソムC": "G3", "エプソムカップ": "G3",
    "新潟大賞典": "G3",
    "平安S": "G3", "平安ステークス": "G3",
    "葵S": "G3", "葵ステークス": "G3",
    "函館スプリントS": "G3", "函館スプリントステークス": "G3",
    "府中牝馬S": "G3", "府中牝馬ステークス": "G3",
    "しらさぎS": "G3", "しらさぎステークス": "G3",
    "ラジオNIKKEI賞": "G3",
    "函館記念": "G3",
    "北九州記念": "G3",
    "七夕賞": "G3",
    "小倉記念": "G3",
    "函館2歳S": "G3", "函館2歳ステークス": "G3",
    "函館２歳S": "G3", "函館２歳ステークス": "G3",
    "関屋記念": "G3",
    "東海S": "G3", "東海ステークス": "G3",
    "アイビスSD": "G3", "アイビスサマーダッシュ": "G3",
    "クイーンS": "G3", "クイーンステークス": "G3",
    "エルムS": "G3", "エルムステークス": "G3",
    "レパードS": "G3", "レパードステークス": "G3",
    "CBC賞": "G3",
    "中京記念": "G3",
    "新潟2歳S": "G3", "新潟2歳ステークス": "G3",
    "新潟２歳S": "G3", "新潟２歳ステークス": "G3",
    "キーンランドC": "G3", "キーンランドカップ": "G3",
    "新潟記念": "G3",
    "中京2歳S": "G3", "中京2歳ステークス": "G3",
    "中京２歳S": "G3", "中京２歳ステークス": "G3",
    "京成杯オータムH": "G3", "京成杯オータムハンデ": "G3",
    "京成杯AH": "G3",
    "札幌2歳S": "G3", "札幌2歳ステークス": "G3",
    "札幌２歳S": "G3", "札幌２歳ステークス": "G3",
    "チャレンジC": "G3", "チャレンジカップ": "G3",
    "シリウスS": "G3", "シリウスステークス": "G3",
    "サウジアラビアRC": "G3", "サウジアラビアロイヤルカップ": "G3",
    "サウジアラビアロイヤルC": "G3",
    "アルテミスS": "G3", "アルテミスステークス": "G3",
    "ファンタジーS": "G3", "ファンタジーステークス": "G3",
    "みやこS": "G3", "みやこステークス": "G3",
    "武蔵野S": "G3", "武蔵野ステークス": "G3",
    "福島記念": "G3",
    "京都2歳S": "G3", "京都2歳ステークス": "G3",
    "京都２歳S": "G3", "京都２歳ステークス": "G3",
    "京阪杯": "G3",
    "鳴尾記念": "G3",
    "中日新聞杯": "G3",
    "カペラS": "G3", "カペラステークス": "G3",
    "ターコイズS": "G3", "ターコイズステークス": "G3",
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    # G3 — 障害 (JG3)
    # ━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
    "小倉ジャンプS": "G3", "小倉ジャンプステークス": "G3",
    "東京ジャンプS": "G3", "東京ジャンプステークス": "G3",
    "新潟ジャンプS": "G3", "新潟ジャンプステークス": "G3",
    "阪神ジャンプS": "G3", "阪神ジャンプステークス": "G3",
    "京都ジャンプS": "G3", "京都ジャンプステークス": "G3",
}


def _detect_grade(race_name: str, race_type: str = "") -> str:
    """
    レース名からグレードを判定する。

    Layer 1: race_name 内のグレード接尾辞を正規表現で検出
             → パーサー修正後の新データで機能（例: "高松宮記念（G1）"）
    Layer 2: 地方競馬のJpn表記・重賞表記を検出
             → 交流重賞、地方重賞で機能（例: "帝王賞Jpn1", "川崎マイラーズ重賞"）
    Layer 3: 辞書の完全一致
             → 接尾辞のない中央のデータで機能（例: "日経賞"）
             → 部分一致・前方一致はしない（"赤富士S" を "富士S" の G2 にしない）
    """
    if not race_name:
        return ""
    name = race_name.strip()

    # ── Layer 1: race_name にグレード接尾辞が含まれるか ──
    # 新しいデータ: "高松宮記念（G1）" / "日経賞(G2)" 等
    import re as _re
    grade_match = _re.search(r'[（(](G[1-3])[）)]', name)
    if grade_match:
        return grade_match.group(1)

    # 地方交流重賞の Jpn 表記に対応する。
    # DB上には "Jpn1" / "JpnI" / "(JpnIII)" など複数の表記が残る。
    jpn_match = _re.search(r'Jpn\s*([1-3]|I{1,3}|Ⅰ|Ⅱ|Ⅲ|１|２|３)', name, _re.IGNORECASE)
    if jpn_match:
        raw_grade = jpn_match.group(1).upper()
        jpn_grade_map = {
            "1": "Jpn1", "１": "Jpn1", "I": "Jpn1", "Ⅰ": "Jpn1",
            "2": "Jpn2", "２": "Jpn2", "II": "Jpn2", "Ⅱ": "Jpn2",
            "3": "Jpn3", "３": "Jpn3", "III": "Jpn3", "Ⅲ": "Jpn3",
        }
        return jpn_grade_map.get(raw_grade, "")

    # GI/GII/GIII 表記にも対応。GIII/GIIはGIを内包するため、長い表記から判定する。
    for kw, grade in [('GⅢ', 'G3'), ('GIII', 'G3'), ('Ｇ３', 'G3'),
                      ('GⅡ', 'G2'), ('GII', 'G2'), ('Ｇ２', 'G2'),
                      ('GⅠ', 'G1'), ('GI', 'G1'), ('Ｇ１', 'G1')]:
        if kw in name:
            return grade

    # 地方競馬ではグレードが「重賞」として保存されることがある。
    # 通常レース名に含まれる「重賞級」「重賞開催記念」などは拾わないよう、
    # レース名末尾の明示的な重賞表記だけを対象にする。
    if race_type == '地方' and _re.search(r'重賞\s*$', name):
        return "地方重賞"

    # 地方競馬は Jpn 表記または末尾の「重賞」表記だけを採用する。
    # JRA重賞辞書まで当てると「2歳」が「京王杯2歳S」に部分一致するなど、
    # 一般条件戦を重賞として拾ってしまう。
    if race_type == '地方':
        return ""

    # ── Layer 3: 辞書の完全一致 ──
    # 部分一致・前方一致にすると「赤富士S」「白富士S」「吾妻小富士S」が富士S（G2）に、
    # 「中京日経賞」「札幌日経賞」が日経賞（G2）に、「クリスマスローズS」が
    # ローズS（G2）になる。2014〜2026-01 の中央のレース名で照合が曖昧だった
    # 19種類のうち17種類がこの誤りだった（2026-10-04 に手元の keiba.db で確認）。
    name_without_grade = _re.sub(r'\s*[（(]G[1-3][）)]$', '', name)
    return _JRA_GRADE_RACES.get(name_without_grade, "")


def get_weekly_grade_races(db: Session) -> List[Dict[str, Any]]:
    """
    近日開催の重賞レース（中央競馬・地方競馬）を返す。

    「近日」の定義:
    - 今日から14日以内
      中央競馬は週末中心だが、地方競馬の重賞・交流重賞は平日開催も多いため、
      週末だけに絞らず直近期間を横断して見る。

    グレード判定:
      DB上の race_name にはグレード接尾辞がないため、
      全レースを取得してから _detect_grade() でフィルタリングする。
    """
    cache_key = "weekly_grade_races"
    cached = _weekly_grade_cache.get(cache_key)
    if cached is not None:
        return cached

    JST = timezone(timedelta(hours=9))
    today = datetime.now(JST).date()
    start_date = today
    end_date = today + timedelta(days=13)

    results = db.query(
        models.Race.id,
        models.Race.race_date,
        models.Race.venue_name,
        models.Race.race_number,
        models.Race.race_name,
        models.Race.race_type,
    ).filter(
        models.Race.race_date.between(start_date, end_date),
        models.Race.race_type.in_(['中央', '地方']),
        models.Race.predictions.any(),
        models.Race.venue_name.isnot(None),
        models.Race.race_number.isnot(None),
        models.Race.race_name.isnot(None),
    ).order_by(models.Race.race_date, models.Race.race_number).all()

    grade_priority = {
        "G1": 0,
        "Jpn1": 1,
        "G2": 2,
        "Jpn2": 3,
        "G3": 4,
        "Jpn3": 5,
        "地方重賞": 6,
    }
    race_type_priority = {"中央": 0, "地方": 1}
    races = []
    for r in results:
        grade = _detect_grade(r.race_name, r.race_type)
        if not grade:  # 辞書にマッチしない = 非重賞
            continue
        races.append({
            "race_id": r.id,
            "race_date": r.race_date,
            "venue_name": r.venue_name,
            "race_number": r.race_number,
            "race_name": display_race_name(r.race_name),
            "race_type": r.race_type,
            "grade": grade,
        })

    races.sort(key=lambda x: (
        x["race_date"],
        race_type_priority.get(x.get("race_type", ""), 9),
        grade_priority.get(x["grade"], 9),
        x["race_number"],
    ))

    # 重賞は週に数回しか変わらない（1時間キャッシュ）
    _weekly_grade_cache.set(cache_key, races, 3600)
    return races
