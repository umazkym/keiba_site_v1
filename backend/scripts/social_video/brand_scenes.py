"""動画の場面を、サイト・SNS画像と同じ色・書体・部品で描く（デザイン改修 2026-09 段階6）。

ポートフォリオ「YouTube・縦動画」（sns.mjs の ytThumb・ytLong・short）を実装したもの。
- 長尺（1920×1080）：導入 → 競馬場の章 → レース（上位3頭・4位から下はサイトで・展開予測）→ 締め。サムネイルは 1280×720。
- Shorts（1080×1920）：1レースを 表紙（AI偏差値1位）→ 上位3頭 → 序盤の位置取り の順に見せ、
  最後のレースだけ締めを付ける。ロゴの右と締めに「umafree で検索」を出す（2026-10-18）。
  TikTok 用の版（branded=False）は、ロゴ・案内役の馬・サイトへの案内を焼き込まず、順位は上位5頭のまま。
- 部品（会場×Rの札・グレード・枠色の馬番・印・AI偏差値の行）は sns_images.py と同じ関数を使い、
  暗い面の版・コース図・4つの視点だけここで足す。
- 動く部分は要素ごとの透過PNGにし、motion.py が時間差で重ねる。どの画像も2倍で描いて縮小する。
"""

from __future__ import annotations

import json
import math
import re
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Callable, Optional, Sequence

from PIL import Image, ImageDraw, ImageFilter

from .. import brand_tokens as T
from ..sns_content import JRA_VENUES, WEEKDAYS, HorseRow, RaceCard, date_label, parse_date, race_card_from_api
from ..sns_images import SCALE, Canvas, _logo, center_lane_rows, grade_badge, horse_no, lockup, mark_glyph, plate, rank_row, score_bar, view_strip
from .data_loader import RaceVideoData, grade_priority, venue_name_to_slug
from .motion import MotionLayer, MotionScene
from .visual_assets import VideoAsset, VisualAsset

BACKEND_DIR = Path(__file__).resolve().parents[2]
VIDEO_ASSET_DIR = BACKEND_DIR / "assets" / "video"
# サイトのコース図（CourseGlyph）と同じデータを読む。GitHub Actions でもリポジトリ全体を取得している。
COURSE_SHAPES_PATH = BACKEND_DIR.parent / "frontend" / "lib" / "course-maps.ts"

LONG_SIZE = (1920, 1080)
SHORT_SIZE = (1080, 1920)
THUMBNAIL_SIZE = (1280, 720)

# Shorts：中身の列は画面の中央（左右90px）。YouTube の右の操作ボタン（いいね・コメント）の下に数字が入らないよう、
# 行や札の内側で右に余白を取り、数字の右端を SHORT_SAFE_RIGHT までにする（列そのものは左へ寄せない）。
SHORT_LEFT = 90
SHORT_RIGHT = 990
SHORT_WIDTH = SHORT_RIGHT - SHORT_LEFT
SHORT_SAFE_RIGHT = 948
SHORT_INNER_PAD = SHORT_RIGHT - SHORT_SAFE_RIGHT
SHORT_HEADER_TOP = 240
SHORT_CONTENT_BOTTOM = 1500
# 文字・数字・札を置いてよい範囲（下の題名・説明の上まで）
SHORT_SAFE_BOX = (SHORT_LEFT - 4, 230, SHORT_RIGHT + 4, 1540)

LANES = ("先行", "中団", "後方")
LONG_FOOTER_TEXT = "対戦成績・馬番の傾向も、概要欄のリンクから"

# サイトへの入り口（2026-10-18）。Shorts は説明欄・コメントのリンクが押せないので、検索する言葉を画面に出す。
# 動画で見せる順位は上位3頭までにし、4位から下はサイトで見られることを示す（動画の中で予想を出し切らない）。
# TikTok 用の版（branded=False）は、どちらも入れない（上位5頭のまま）。
SEARCH_WORD = "umafree"
SITE_DOMAIN = "uma-free.com"
VIDEO_TOP_COUNT = 3

Color = tuple  # (r, g, b) または (r, g, b, a)


def white(alpha: float) -> tuple[int, int, int, int]:
    return (255, 255, 255, round(255 * alpha))


def tint(color: Sequence[int], alpha: float) -> tuple[int, int, int, int]:
    return (int(color[0]), int(color[1]), int(color[2]), round(255 * alpha))


# ---------------------------------------------------------------------------
# 描く面
# ---------------------------------------------------------------------------
class VideoCanvas(Canvas):
    """sns_images.Canvas を動画用に広げたもの。transparent=True で透過のレイヤー（RGBA）を描く。

    Pillow は透過の面の上に描くと色を上書きし、文字の縁が黒ずむ。形と文字をいったんマスクに描き、
    その形で色を重ねる（半透明の色も下の絵に正しく重なる）。
    """

    def __init__(self, width: int, height: int, background: Color = T.NIGHT, *, transparent: bool = False) -> None:
        self.width = width
        self.height = height
        self.transparent = transparent
        if transparent:
            self.image = Image.new("RGBA", (width * SCALE, height * SCALE), (0, 0, 0, 0))
        else:
            self.image = Image.new("RGB", (width * SCALE, height * SCALE), tuple(background[:3]))
        self.draw = ImageDraw.Draw(self.image)

    # ---- 重ね方 ----
    def _apply_mask(self, left: int, top: int, mask: Image.Image, color: Color) -> None:
        alpha = color[3] if len(color) > 3 else 255
        if alpha < 255:
            mask = mask.point(lambda value, a=alpha: value * a // 255)
        rgb = tuple(int(v) for v in color[:3])
        if self.transparent:
            patch = Image.new("RGBA", mask.size, (*rgb, 255))
            patch.putalpha(mask)
            self.image.alpha_composite(patch, (left, top))
        else:
            self.image.paste(rgb, (left, top, left + mask.width, top + mask.height), mask)

    def _paint(self, box: Sequence[float], color: Optional[Color], shape: Callable[[ImageDraw.ImageDraw, int, int], None]) -> None:
        if color is None:
            return
        left = max(0, math.floor(box[0]) - 3)
        top = max(0, math.floor(box[1]) - 3)
        right = min(self.image.width, math.ceil(box[2]) + 3)
        bottom = min(self.image.height, math.ceil(box[3]) + 3)
        if right <= left or bottom <= top:
            return
        mask = Image.new("L", (right - left, bottom - top), 0)
        shape(ImageDraw.Draw(mask), left, top)
        self._apply_mask(left, top, mask, color)

    # ---- 形 ----
    def rect(
        self,
        box: Sequence[float],
        *,
        radius: float = 0,
        fill: Optional[Color] = None,
        outline: Optional[Color] = None,
        width: float = 0,
    ) -> None:
        scaled = [self._s(v) for v in box]
        corner = self._s(radius)

        def shape(**kwargs):
            def paint(draw: ImageDraw.ImageDraw, ox: int, oy: int) -> None:
                local = (scaled[0] - ox, scaled[1] - oy, scaled[2] - ox, scaled[3] - oy)
                if corner:
                    draw.rounded_rectangle(local, radius=corner, **kwargs)
                else:
                    draw.rectangle(local, **kwargs)
            return paint

        self._paint(scaled, fill, shape(fill=255))
        if outline is not None and width:
            self._paint(scaled, outline, shape(outline=255, width=max(1, self._s(width))))

    def circle(
        self,
        cx: float,
        cy: float,
        radius: float,
        *,
        fill: Optional[Color] = None,
        outline: Optional[Color] = None,
        width: float = 0,
    ) -> None:
        box = [self._s(cx - radius), self._s(cy - radius), self._s(cx + radius), self._s(cy + radius)]

        def shape(**kwargs):
            return lambda draw, ox, oy: draw.ellipse((box[0] - ox, box[1] - oy, box[2] - ox, box[3] - oy), **kwargs)

        self._paint(box, fill, shape(fill=255))
        if outline is not None and width:
            self._paint(box, outline, shape(outline=255, width=max(1, self._s(width))))

    def line(self, points: Sequence[float], fill: Color, width: float = 1) -> None:
        scaled = [self._s(v) for v in points]
        stroke = max(1, self._s(width))
        xs, ys = scaled[0::2], scaled[1::2]
        box = (min(xs) - stroke, min(ys) - stroke, max(xs) + stroke, max(ys) + stroke)
        self._paint(
            box,
            fill,
            lambda draw, ox, oy: draw.line([(x - ox, y - oy) for x, y in zip(xs, ys)], fill=255, width=stroke),
        )

    # ---- 文字 ----
    def text(self, x: float, y: float, text: str, kind: str, size: float, fill: Color, anchor: str = "lm") -> float:
        font = self.font(kind, size)
        position = (self._s(x), self._s(y))
        box = self.draw.textbbox(position, text, font=font, anchor=anchor)
        self._paint(
            box,
            fill,
            lambda draw, ox, oy: draw.text((position[0] - ox, position[1] - oy), text, font=font, fill=255, anchor=anchor),
        )
        return self.text_width(text, kind, size)

    def text_center(self, cx: float, cy: float, text: str, kind: str, size: float, fill: Color) -> None:
        font = self.font(kind, size)
        left, top, right, bottom = self.draw.textbbox((0, 0), text, font=font, anchor="ls")
        position = (self._s(cx) - (left + right) / 2, self._s(cy) - (top + bottom) / 2)
        box = self.draw.textbbox(position, text, font=font, anchor="ls")
        self._paint(
            box,
            fill,
            lambda draw, ox, oy: draw.text((position[0] - ox, position[1] - oy), text, font=font, fill=255, anchor="ls"),
        )

    # ---- 画像 ----
    def paste_image(self, image: Image.Image, x: float, y: float, size: Optional[tuple[float, float]] = None) -> None:
        picture = image.convert("RGBA")
        if size is not None:
            picture = picture.resize((max(1, self._s(size[0])), max(1, self._s(size[1]))), Image.Resampling.LANCZOS)
        left, top = self._s(x), self._s(y)
        if left < 0 or top < 0:
            picture = picture.crop((max(0, -left), max(0, -top), picture.width, picture.height))
            left, top = max(0, left), max(0, top)
        if self.transparent:
            self.image.alpha_composite(picture, (left, top))
        else:
            self.image.paste(picture, (left, top), picture)

    def paste_logo(self, x: float, y: float, size: float) -> None:
        self.paste_image(_logo(self._s(size)), x, y)

    def shadow(self, box: Sequence[float], *, radius: float, offset: float = 12, blur: float = 20, alpha: float = 0.3) -> None:
        """白い札の下の影（写真の上のサムネイル用）。"""
        spread = self._s(blur * 2)
        left, top, right, bottom = (self._s(v) for v in box)
        mask = Image.new("L", (right - left + spread * 2, bottom - top + spread * 2), 0)
        ImageDraw.Draw(mask).rounded_rectangle(
            (spread, spread, spread + right - left, spread + bottom - top), radius=self._s(radius), fill=255
        )
        mask = mask.filter(ImageFilter.GaussianBlur(self._s(blur) / 2))
        self._apply_mask(left - spread, top - spread + self._s(offset), mask, (0, 0, 0, round(255 * alpha)))

    def save(self, path: Path | str, *, fmt: str = "PNG") -> Path:
        output = self.image.resize((self.width, self.height), Image.Resampling.LANCZOS)
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        if fmt.upper() == "JPEG":
            output.convert("RGB").save(path, "JPEG", quality=90, optimize=True, progressive=True)
        else:
            output.save(path, "PNG", compress_level=4)
        return path


def element(path: Path, size: tuple[float, float], draw: Callable[[VideoCanvas], None]) -> Path:
    """1つの要素を、その大きさの透過PNGに描く（重ねる位置は MotionLayer の x・y）。"""
    canvas = VideoCanvas(max(1, math.ceil(size[0])), max(1, math.ceil(size[1])), transparent=True)
    draw(canvas)
    return canvas.save(path)


# ---------------------------------------------------------------------------
# 素材
# ---------------------------------------------------------------------------
@lru_cache(maxsize=16)
def video_asset(name: str) -> Image.Image:
    return Image.open(VIDEO_ASSET_DIR / f"{name}.png").convert("RGBA")


@lru_cache(maxsize=1)
def course_shapes() -> dict[str, dict]:
    """frontend/lib/course-maps.ts の COURSE_GLYPHS（24場の小さいコース図）。座標は横100・高さ h。"""
    text = COURSE_SHAPES_PATH.read_text(encoding="utf-8")
    body = text.split("export const COURSE_GLYPHS", 1)[1]
    return {
        name: json.loads(value)
        for name, value in re.findall(r'^  "([^"]+)": (\{.*\}),?$', body, flags=re.MULTILINE)
    }


def _track_points(path_data: str, steps: int = 8) -> list[tuple[float, float]]:
    """「M… Q… Z」の1周を点の並びにする（Q は2次の曲線）。"""
    points: list[tuple[float, float]] = []
    for command, body in re.findall(r"([MQZ])([^MQZ]*)", path_data):
        numbers = [float(value) for value in re.findall(r"-?\d+(?:\.\d+)?", body)]
        pairs = list(zip(numbers[0::2], numbers[1::2]))
        if command == "M":
            points.extend(pairs)
        elif command == "Q":
            for (cx, cy), (ex, ey) in zip(pairs[0::2], pairs[1::2]):
                sx, sy = points[-1]
                for index in range(1, steps + 1):
                    t = index / steps
                    u = 1 - t
                    points.append((u * u * sx + 2 * u * t * cx + t * t * ex, u * u * sy + 2 * u * t * cy + t * t * ey))
        else:
            points.append(points[0])
    return points


# サイトの CourseGlyph と同じ太さと余白（横100の座標）
GLYPH_STROKE = 7
GLYPH_PAD = 5


def course_glyph_size(venue: str, max_width: float, max_height: float) -> Optional[tuple[float, float]]:
    shape = course_shapes().get(venue)
    if not shape:
        return None
    view_w, view_h = 100 + GLYPH_PAD * 2, shape["h"] + GLYPH_PAD * 2
    scale = min(max_width / view_w, max_height / view_h)
    return view_w * scale, view_h * scale


def course_glyph(c: VideoCanvas, venue: str, x: float, y: float, width: float, *, active: Optional[str] = None) -> float:
    """サイトの CourseGlyph と同じ1本の線（芝＝緑、ダート＝茶、今回走らない方は灰、赤い点＝決勝線）。夜の面に置く。高さを返す。"""
    shape = course_shapes().get(venue)
    if not shape:
        return 0
    view_w, view_h = 100 + GLYPH_PAD * 2, shape["h"] + GLYPH_PAD * 2
    scale = c._s(width) / view_w
    height = width * view_h / view_w
    origin_x, origin_y = c._s(x), c._s(y)
    size = (max(1, math.ceil(c._s(width))), max(1, math.ceil(c._s(height))))

    def dot(draw: ImageDraw.ImageDraw, px: float, py: float, radius: float) -> None:
        cx, cy, r = (px + GLYPH_PAD) * scale, (py + GLYPH_PAD) * scale, radius * scale
        draw.ellipse((cx - r, cy - r, cx + r, cy + r), fill=255)

    colors = {"turf": T.TURF, "dirt": T.DIRT}
    tracks = [key for key in ("turf", "dirt") if shape.get(key)]
    # 走らない方を先に灰で、走る方をその上に色で描く
    for key in sorted(tracks, key=lambda item: item == active):
        color = colors[key] if not active or active == key else T.ON_NIGHT_LINE
        mask = Image.new("L", size, 0)
        draw = ImageDraw.Draw(mask)
        points = _track_points(shape[key]["d"])
        draw.line(
            [((px + GLYPH_PAD) * scale, (py + GLYPH_PAD) * scale) for px, py in points],
            fill=255,
            width=max(1, round(GLYPH_STROKE * scale)),
        )
        for px, py in points:
            dot(draw, px, py, GLYPH_STROKE / 2)
        c._apply_mask(origin_x, origin_y, mask, color)

    goal_track = shape.get("dirt") if active == "dirt" else shape.get("turf") or shape.get("dirt")
    if goal_track:
        goal_x, goal_y = goal_track["goal"]
        for radius, color in ((GLYPH_STROKE * 0.86 + 1, T.NIGHT), (GLYPH_STROKE * 0.86 - 1, T.GOAL)):
            mask = Image.new("L", size, 0)
            dot(ImageDraw.Draw(mask), goal_x, goal_y, radius)
            c._apply_mask(origin_x, origin_y, mask, color)
    return height


def surface_key(course_type: Optional[str]) -> str:
    text = str(course_type or "")
    return "dirt" if "ダ" in text else "turf"


# ---------------------------------------------------------------------------
# 部品（暗い面の版など）
# ---------------------------------------------------------------------------
def race_card(race: RaceVideoData) -> RaceCard:
    """動画用のレースを、SNS画像と同じ並び（AI偏差値の高い順・位置取り・印）のカードにする。"""
    predictions = [
        {
            "horse_number": horse.horse_number,
            "waku_number": horse.waku_number,
            "horse_name": horse.horse_name,
            "deviation_score": horse.deviation_score,
            "mark": horse.mark,
            "start_1c_indicator": horse.start_1c_indicator,
        }
        for horse in race.predictions
        if horse.horse_number > 0
    ]
    return race_card_from_api(
        {
            "id": race.id,
            "race_date": race.race_date,
            "venue_name": race.venue_name,
            "race_number": race.race_number,
            "race_name": race.race_name,
            "grade": race.grade,
            "course_type": race.course_type,
            "distance": race.distance,
            "total_horses": len(predictions),
            "predictions": predictions,
            "horse_number_advantages": race.horse_number_advantages,
        }
    )


def meta_line(card: RaceCard, date_text: str) -> str:
    parts = [date_text]
    if card.course:
        parts.append(card.course)
    if card.runners:
        parts.append(f"{card.runners}頭")
    return " · ".join(parts)


def short_date(value: str) -> str:
    """「9/20(日)」"""
    day = parse_date(value)
    return f"{day.month}/{day.day}({WEEKDAYS[day.weekday()]})"


def long_date(value: str) -> str:
    """「2026年9月20日(日)」"""
    return f"{str(value)[:4]}年{date_label(value)}"


def r_box(c: VideoCanvas, x: float, y: float, size: float, number: int, *, light: bool = False) -> None:
    """R番号の札（ポートフォリオの rBox）。"""
    background, foreground = (T.WHITE, T.NIGHT) if light else (T.NIGHT, T.WHITE)
    c.rect((x, y, x + size, y + size), radius=size * 0.24, fill=background)
    number_text = str(number)
    number_size, r_size = size * 0.5, size * 0.28
    total = c.text_width(number_text, "num", number_size) + 1 + c.text_width("R", "num", r_size)
    left = x + (size - total) / 2
    baseline = y + size * 0.7
    c.text(left, baseline, number_text, "num", number_size, foreground, anchor="ls")
    c.text(left + c.text_width(number_text, "num", number_size) + 1, baseline, "R", "num", r_size, foreground, anchor="ls")


def score_bar_dark(c: VideoCanvas, x: float, cy: float, width: float, height: float, score: Optional[float], *, highlight: bool = False) -> None:
    c.rect((x, cy - height / 2, x + width, cy + height / 2), radius=height / 2, fill=white(0.16))
    if score is None:
        return
    ratio = max(0.04, min(1.0, (score - 30) / 50))
    c.rect((x, cy - height / 2, x + width * ratio, cy + height / 2), radius=height / 2, fill=T.BRAND if highlight else T.MUTED)


def rank_row_dark(
    c: VideoCanvas,
    x: float,
    y: float,
    width: float,
    row: HorseRow,
    index: int,
    *,
    s: float = 1.0,
    bar_width: float = 260,
    right_pad: float = 0,
) -> float:
    """夜の紺の上の AI偏差値の順位の行（sns_images.rank_row の暗い面の版）。高さを返す。

    right_pad：行の面は幅いっぱいに描き、数字と棒だけ右に余白を取る（Shorts の操作ボタンの下を避ける）。
    """
    height = 80 * s
    highlight = index == 0
    c.rect(
        (x, y, x + width, y + height),
        radius=16 * s,
        fill=white(0.12) if highlight else white(0.07),
        outline=T.BRAND if highlight else white(0.14),
        width=2 if highlight else 1,
    )
    cy = y + height / 2
    cursor = x + 18 * s
    c.text(cursor, cy, str(index + 1), "num", 30 * s, T.WHITE if highlight else T.ON_NIGHT_SUB)
    cursor += 52 * s
    mark_glyph(c, cursor + 14 * s, cy, row.mark, 28 * s, dark=True)
    cursor += 46 * s
    horse_no(c, cursor + 20 * s, cy, 40 * s, row.number, row.waku)
    cursor += 58 * s
    right = x + width - 18 * s - right_pad
    bar = bar_width * s * 0.5
    name, name_size = c.fit(row.name, "disp", 32 * s, right - bar - 18 * s - cursor, 22 * s)
    c.text(cursor, cy, name, "disp", name_size, T.WHITE)
    score_text = f"{row.score:.1f}" if row.score is not None else "--"
    c.text(right, cy - 6 * s, score_text, "num", 40 * s, T.WHITE, anchor="rm")
    score_bar_dark(c, right - bar, cy + 22 * s, bar, 7 * s, row.score, highlight=highlight)
    return height


@dataclass
class LanePlan:
    """位置取りの図の並べ方。lanes は (段の名前, [(馬, 左からの位置, 行)], 段の高さ, 段の行数)。"""

    lanes: list[tuple[str, list[tuple[HorseRow, float, int]], float, int]]
    height: float
    unknown: int
    size: float
    label_width: float
    right_pad: float


def plan_lanes(
    card: RaceCard,
    width: float,
    *,
    size: float,
    label_width: float,
    right_pad: float = 0,
) -> Optional[LanePlan]:
    """序盤の位置取りの並べ方。段ごとに馬番の小さい順に左から並べ、段の中で横の中央にそろえる（入らなければ折り返す）。
    サイトの展開予測と同じ（2026-09-26。以前は右ほど前で、重なる馬を下の行へずらしていた）。"""
    rows_by_lane = {lane: [row for row in card.rows if row.position == lane] for lane in LANES}
    if not any(rows_by_lane.values()):
        return None
    # 左の段の名前と同じ幅を右にも空け、馬の並びを図の真ん中にそろえる
    usable = width - 2 * label_width - right_pad
    lanes: list[tuple[str, list[tuple[HorseRow, float, int]], float, int]] = []
    total = 6.0
    for lane in LANES:
        placed, rows = center_lane_rows(rows_by_lane[lane], label_width, usable, size)
        lane_height = rows * (size + 8) + 16
        lanes.append((lane, placed, lane_height, rows))
        total += lane_height
    total += lanes_footer_height(size)
    unknown = sum(1 for row in card.rows if row.number and not row.position)
    return LanePlan(lanes=lanes, height=total, unknown=unknown, size=size, label_width=label_width, right_pad=right_pad)


def lanes_footer_height(size: float) -> float:
    # 以前は凡例（輪は…）と進行方向の行だった。説明書きを置かないため、下の余白だけ（2026-09-26）
    return 6.0


def stretch_lanes(plan: LanePlan, height: float) -> LanePlan:
    """図の高さを height にそろえる。余りは段の行数に比例して足し（馬のいない段だけが広がらない）、馬は段の中で上下の中央に置く。"""
    extra = height - plan.height
    if extra <= 0:
        return plan
    weights = [rows if placed else 0.5 for _, placed, _, rows in plan.lanes]
    total = sum(weights)
    lanes = [
        (lane, placed, lane_height + extra * weight / total, rows)
        for (lane, placed, lane_height, rows), weight in zip(plan.lanes, weights)
    ]
    return LanePlan(lanes=lanes, height=height, unknown=plan.unknown, size=plan.size, label_width=plan.label_width, right_pad=plan.right_pad)


def draw_lanes(c: VideoCanvas, x: float, y: float, width: float, plan: LanePlan, *, dark: bool = False) -> float:
    """位置取りの図。AI偏差値の上位3頭にインディゴの輪。凡例・進行方向などの説明書きは置かない（2026-09-26）。高さを返す。"""
    size = plan.size
    background = white(0.06) if dark else T.BG
    label_color = T.ON_NIGHT_SUB if dark else T.TURF
    separator = white(0.10) if dark else T.LINE
    c.rect((x, y, x + width, y + plan.height), radius=size * 0.5, fill=background)
    cursor = y + 6
    for index, (lane, placed, lane_height, rows) in enumerate(plan.lanes):
        c.text(x + size * 0.5, cursor + lane_height / 2, lane, "bold", size * 0.6, label_color)
        top = cursor + (lane_height - (rows * (size + 8) - 8)) / 2
        for row, px, slot in placed:
            cx = x + px + size / 2
            cy = top + slot * (size + 8) + size / 2
            if row.ai_rank and row.ai_rank <= 3:
                c.circle(cx, cy, size / 2 + 5, outline=T.BRAND, width=size * 0.1)
            horse_no(c, cx, cy, size, row.number, row.waku)
        cursor += lane_height
        if index < len(plan.lanes) - 1:
            c.line((x, cursor, x + width, cursor), separator, 1.5)
    return plan.height


def lockup_width(c: VideoCanvas, size: float) -> float:
    return size + size * 0.28 + c.text_width("UMA-FREE", "brand", size * 0.56)


def magnifier(c: VideoCanvas, cx: float, cy: float, size: float, color: Color) -> None:
    """虫めがねの印（円と柄）。size は印の外の大きさ。"""
    radius = size * 0.3
    ox, oy = cx - size * 0.1, cy - size * 0.1
    c.circle(ox, oy, radius, outline=color, width=size * 0.12)
    edge = radius * 0.78
    c.line((ox + edge, oy + edge, cx + size * 0.42, cy + size * 0.42), color, size * 0.14)


def _search_parts(c: VideoCanvas, height: float) -> tuple[float, float, float, float]:
    """検索の窓の各部の大きさ：言葉の大きさ・窓の幅・「で検索」の大きさ・全体の幅。"""
    word_size = height * 0.48
    box_width = height * 0.36 + height * 0.5 + height * 0.2 + c.text_width(SEARCH_WORD, "num", word_size) + height * 0.46
    tail_size = height * 0.44
    return word_size, box_width, tail_size, box_width + height * 0.22 + c.text_width("で検索", "bold", tail_size)


def search_bar_width(c: VideoCanvas, height: float) -> float:
    return _search_parts(c, height)[3]


def search_bar(c: VideoCanvas, x: float, cy: float, height: float, *, dark: bool) -> float:
    """白い検索の窓に SEARCH_WORD、その右に「で検索」。サイトへの入り口を、動画の中の言葉で示す。幅を返す。"""
    word_size, box_width, tail_size, total = _search_parts(c, height)
    top = cy - height / 2
    c.rect((x, top, x + box_width, top + height), radius=height / 2, fill=T.WHITE, outline=None if dark else T.LINE, width=0 if dark else 2)
    icon = height * 0.5
    magnifier(c, x + height * 0.36 + icon / 2, cy, icon, T.BRAND)
    c.text(x + height * 0.36 + icon + height * 0.2, cy, SEARCH_WORD, "num", word_size, T.NIGHT)
    c.text(x + box_width + height * 0.22, cy, "で検索", "bold", tail_size, T.WHITE if dark else T.NIGHT)
    return total


def rest_layout(count: int, width: float, size: float) -> tuple[int, int, float]:
    """順位を見せない馬の馬番の並べ方：1行の数・行の数・行の間。幅に入らなければ、行をそろえて2行以上にする。"""
    gap = size * 0.18
    per_row = max(1, int((width + gap) // (size + gap)))
    lines = max(1, math.ceil(count / per_row))
    return math.ceil(count / lines), lines, gap


def rest_height(count: int, width: float, size: float) -> float:
    _, lines, gap = rest_layout(count, width, size)
    return lines * size + (lines - 1) * gap


def rest_chips(c: VideoCanvas, x: float, y: float, width: float, rows: Sequence[HorseRow], *, size: float) -> float:
    """順位を見せない馬の馬番を、馬番の順に並べる（並びから順位が分からない）。高さを返す。"""
    numbers = sorted((row for row in rows if row.number), key=lambda row: row.number)
    per_row, _, gap = rest_layout(len(numbers), width, size)
    for index, row in enumerate(numbers):
        line, column = divmod(index, per_row)
        horse_no(c, x + column * (size + gap) + size / 2, y + line * (size + gap) + size / 2, size, row.number, row.waku)
    return rest_height(len(numbers), width, size)


def rest_rows(card: RaceCard, shown: int) -> list[HorseRow]:
    """動画で順位を見せない馬（上位 shown 頭より下。AI偏差値の無い馬も含む）。"""
    return [row for row in card.rows[shown:] if row.number]


def rest_text(first_hidden: int, count: int) -> str:
    """順位を見せない馬の札の文。1頭だけのときは「4位の1頭は」（「4位から下の1頭」は不自然）。"""
    head = f"{first_hidden}位の1頭は" if count == 1 else f"{first_hidden}位から下の{count}頭は"
    return f"{head}、サイトで見られます"


# ---------------------------------------------------------------------------
# 背景
# ---------------------------------------------------------------------------
def cover_crop(source: Image.Image, size: tuple[int, int], focus: tuple[float, float]) -> Image.Image:
    target_w, target_h = size
    scale = max(target_w / source.width, target_h / source.height)
    resized = source.resize(
        (max(target_w, round(source.width * scale)), max(target_h, round(source.height * scale))),
        Image.Resampling.LANCZOS,
    )
    left = max(0, min(resized.width - target_w, round(focus[0] * resized.width - target_w / 2)))
    top = max(0, min(resized.height - target_h, round(focus[1] * resized.height - target_h / 2)))
    return resized.crop((left, top, left + target_w, top + target_h))


def photo(size: tuple[int, int], asset: Optional[VisualAsset]) -> Optional[Image.Image]:
    if asset is None:
        return None
    try:
        with Image.open(asset.path) as source:
            return cover_crop(source.convert("RGB"), size, asset.focus)
    except OSError as exc:
        raise RuntimeError(f"動画用写真を読み込めません: {asset.path} ({exc})") from exc


def gradient_mask(size: tuple[int, int], stops: Sequence[tuple[float, float]], *, horizontal: bool = True) -> Image.Image:
    """夜の紺の幕の濃さ（stops は (位置0〜1, 不透明度0〜1)）。"""
    length = size[0] if horizontal else size[1]
    values = []
    for i in range(length):
        position = i / max(1, length - 1)
        value = stops[-1][1]
        for (p0, a0), (p1, a1) in zip(stops, stops[1:]):
            if p0 <= position <= p1:
                value = a0 + (a1 - a0) * (0 if p1 == p0 else (position - p0) / (p1 - p0))
                break
        values.append(round(255 * value))
    if horizontal:
        line = Image.new("L", (length, 1))
        line.putdata(values)
        return line.resize(size)
    line = Image.new("L", (1, length))
    line.putdata(values)
    return line.resize(size)


# ポートフォリオの幕：linear-gradient(90deg, .95 0%, .72 55%, .15 100%)
INTRO_SCRIM = ((0.0, 0.95), (0.55, 0.72), (1.0, 0.15))
# サムネイルはレース名が幅いっぱいに出るので、右側も文字が読める濃さにする
THUMBNAIL_SCRIM = ((0.0, 0.96), (0.55, 0.76), (1.0, 0.36))


def photo_with_scrim(
    size: tuple[int, int],
    asset: Optional[VisualAsset],
    stops: Sequence[tuple[float, float]],
    *,
    horizontal: bool = True,
) -> Image.Image:
    picture = photo(size, asset)
    night = Image.new("RGB", size, T.NIGHT)
    if picture is None:
        return night
    return Image.composite(night, picture, gradient_mask(size, stops, horizontal=horizontal))


def scrim_layer(path: Path, size: tuple[int, int], stops: Sequence[tuple[float, float]], *, horizontal: bool = True) -> Path:
    """背景が動画のときに重ねる幕（透過PNG）。写真の背景と同じ濃さにする。"""
    layer = Image.new("RGBA", size, (*T.NIGHT, 0))
    layer.putalpha(gradient_mask(size, stops, horizontal=horizontal))
    path.parent.mkdir(parents=True, exist_ok=True)
    layer.save(path, "PNG", compress_level=4)
    return path


def short_photo_base(asset: Optional[VisualAsset]) -> Image.Image:
    """縦動画の背景：上と中央（見出しと中身）は夜の紺で静かにし、写真の馬群（下の3割）を下の方だけ見せる。"""
    night = Image.new("RGB", SHORT_SIZE, T.NIGHT)
    picture = photo(SHORT_SIZE, asset)
    if picture is None:
        return night
    return Image.composite(night, picture, gradient_mask(SHORT_SIZE, SHORT_SCRIM, horizontal=False))


# 縦の幕の濃さ（上から下へ）。写真の指定書：上18%と中央50%は暗く静かな面、被写体は下35%。
SHORT_SCRIM = ((0.0, 0.88), (0.64, 0.92), (0.84, 0.62), (1.0, 0.38))




def compose_preview(base: Path, layers: Sequence[tuple[Path, int, int]], destination: Path) -> Path:
    with Image.open(base) as source:
        preview = source.convert("RGBA")
    for layer_path, x, y in layers:
        with Image.open(layer_path) as source:
            preview.alpha_composite(source.convert("RGBA"), (max(0, x), max(0, y)))
    destination.parent.mkdir(parents=True, exist_ok=True)
    preview.convert("RGB").save(destination)
    return destination


# ---------------------------------------------------------------------------
# レイヤーの並べ方
# ---------------------------------------------------------------------------
@dataclass
class Placed:
    path: Path
    x: int
    y: int
    start: float
    end: float
    enter: float = 0.28
    exit: float = 0.0
    dx: int = 0
    dy: int = 0
    z: int = 10
    reveal: float = 0.0

    def layer(self) -> MotionLayer:
        return MotionLayer(
            self.path,
            x=self.x,
            y=self.y,
            start_seconds=self.start,
            end_seconds=self.end,
            enter_duration=self.enter,
            exit_duration=self.exit,
            start_x=self.x + self.dx if self.dx else None,
            end_x=self.x if self.dx else None,
            start_y=self.y + self.dy if self.dy else None,
            end_y=self.y if self.dy else None,
            z_index=self.z,
            reveal_duration=self.reveal,
        )


def _scene(background: Path, render_background: Path, duration: float, placed: Sequence[Placed], preview: Path, scene_id: str, *, extra_layers: Sequence[MotionLayer] = ()) -> MotionScene:
    compose_preview(background, [(item.path, item.x, item.y) for item in placed if item.reveal == 0.0], preview)
    return MotionScene(
        background_path=render_background,
        duration_seconds=duration,
        preview_path=preview,
        layers=[*extra_layers, *(item.layer() for item in placed)],
        scene_id=scene_id,
    )


def _progress_bar(path: Path, width: float, height: float, color: Color) -> Path:
    return element(path, (width, height), lambda c: c.rect((0, 0, width, height), radius=height / 2, fill=color))


# ---------------------------------------------------------------------------
# 長尺（1920×1080）
# ---------------------------------------------------------------------------
def build_long_intro(
    directory: Path,
    *,
    target_date: str,
    race_count: int,
    venue_names: Sequence[str],
    asset: Optional[VisualAsset],
    video: Optional[VideoAsset],
    duration: float,
    prefix: str = "000_intro",
) -> MotionScene:
    """導入：写真＋左の幕、日付と「全Nレース AI分析」、収録の順。"""
    base_canvas = VideoCanvas(*LONG_SIZE)
    base_canvas.paste_image(photo_with_scrim(LONG_SIZE, asset, INTRO_SCRIM), 0, 0, LONG_SIZE)
    base_canvas.rect((110, 990, 1810, 1000), radius=5, fill=white(0.14))
    base = base_canvas.save(directory / f"{prefix}_base.png")

    brand = element(directory / f"{prefix}_brand.png", (640, 90), lambda c: lockup(c, 0, 45, 72, dark=True))

    def title(c: VideoCanvas) -> None:
        c.text(0, 30, long_date(target_date), "bold", 44, T.ON_NIGHT_SUB)
        c.text(0, 160, f"全{race_count}レース", "brand", 150, T.WHITE)
        c.text(0, 318, "AI分析", "brand", 150, T.WHITE)

    title_path = element(directory / f"{prefix}_title.png", (1700, 420), title)
    scope_text = "・".join(venue_names) + "の順に収録"

    def scope(c: VideoCanvas) -> None:
        fitted, size = c.fit(scope_text, "bold", 44, 1700, 30)
        c.text(0, 32, fitted, "bold", size, T.ON_NIGHT_SUB)

    scope_path = element(directory / f"{prefix}_scope.png", (1700, 64), scope)
    bar = _progress_bar(directory / f"{prefix}_progress.png", 1700, 10, T.BRAND)
    placed = [
        Placed(brand, 110, 81, 0.0, duration, enter=0.3),
        Placed(title_path, 110, 330, 0.08, duration, enter=0.36, dx=-60),
        Placed(scope_path, 110, 760, 0.42, duration, enter=0.3, dy=20),
        Placed(bar, 110, 990, 0.0, duration, enter=0.0, reveal=duration, z=20),
    ]
    extra: list[MotionLayer] = []
    render_background = base
    if video is not None:
        render_background = video.path
        scrim = scrim_layer(directory / f"{prefix}_video_scrim.png", LONG_SIZE, INTRO_SCRIM)
        track = element(directory / f"{prefix}_track.png", (1700, 10), lambda c: c.rect((0, 0, 1700, 10), radius=5, fill=white(0.14)))
        extra = [
            MotionLayer(scrim, 0, 0, 0.0, duration, enter_duration=0.0, z_index=1),
            MotionLayer(track, 110, 990, 0.0, duration, enter_duration=0.0, z_index=2),
        ]
    return _scene(base, render_background, duration, placed, directory / f"{prefix}.png", prefix, extra_layers=extra)


def build_long_chapter(
    directory: Path,
    *,
    venue_name: str,
    race_type: str,
    chapter_index: int,
    scope_text: str,
    featured: RaceVideoData,
    race_numbers: Sequence[tuple[int, bool]],
    duration: float,
    prefix: str,
) -> MotionScene:
    """競馬場の章：夜の紺。左に会場名・収録の範囲・レースの並び・注目のレース、右にコース図（上下の中央をそろえる）。"""
    base = VideoCanvas(*LONG_SIZE).save(directory / f"{prefix}_base.png")
    brand = element(directory / f"{prefix}_brand.png", (560, 76), lambda c: lockup(c, 0, 38, 60, dark=True))

    # 左の固まり：見出し(64) + 会場名(220) + 範囲(64) + 間(34) + レースの並び(64) + 間(34) + 注目のレース(118)
    block_height = 64 + 220 + 64 + 34 + 64 + 34 + 118
    area_top, area_bottom = 180, 1020
    top = round(area_top + (area_bottom - area_top - block_height) / 2)

    def heading(c: VideoCanvas) -> None:
        c.text(0, 32, f"{chapter_index}場目 · {race_type}競馬", "bold", 44, T.ON_NIGHT_SUB)
        name, size = c.fit(venue_name, "disp", 200, 860, 120)
        c.text(0, 64 + 110, name, "disp", size, T.WHITE)
        fitted, scope_size = c.fit(scope_text, "bold", 48, 860, 32)
        c.text(0, 64 + 220 + 32, fitted, "bold", scope_size, T.ON_NIGHT_SUB)

    heading_path = element(directory / f"{prefix}_heading.png", (860, 64 + 220 + 64), heading)

    count = max(1, len(race_numbers))
    box = min(64.0, (860 - 10 * (count - 1)) / count)

    def strip(c: VideoCanvas) -> None:
        for index, (number, included) in enumerate(race_numbers):
            left = index * (box + 10)
            if number == featured.race_number:
                r_box(c, left, 0, box, number, light=True)
                continue
            if included:
                c.rect((left, 0, left + box, box), radius=box * 0.24, fill=white(0.08))
            color = tint(T.WHITE, 0.86) if included else tint(T.WHITE, 0.32)
            number_text = str(number)
            number_size, r_size = box * 0.46, box * 0.26
            total = c.text_width(number_text, "num_semi", number_size) + 1 + c.text_width("R", "num_semi", r_size)
            start = left + (box - total) / 2
            c.text(start, box * 0.68, number_text, "num_semi", number_size, color, anchor="ls")
            c.text(start + c.text_width(number_text, "num_semi", number_size) + 1, box * 0.68, "R", "num_semi", r_size, tint(T.WHITE, 0.6) if included else tint(T.WHITE, 0.25), anchor="ls")

    strip_width = count * box + (count - 1) * 10
    strip_path = element(directory / f"{prefix}_races.png", (strip_width, box), strip)

    card = race_card(featured)
    probe = VideoCanvas(1, 1, transparent=True)
    badge_width = (probe.text_width(card.grade, "num" if card.grade.isascii() else "bold", 34) + 34 * 1.2 + 18) if card.grade else 0
    label = "注目の重賞" if card.grade else "メインレース"
    label_width = probe.text_width(label, "bold", 30) + 24
    name, name_size = probe.fit(card.race_name, "disp", 60, 860 - 30 - label_width - 70 - 22 - badge_width - 30, 38)
    card_width = 30 + label_width + 70 + 22 + probe.text_width(name, "disp", name_size) + badge_width + 30

    def featured_card(c: VideoCanvas) -> None:
        c.rect((0, 0, card_width, 118), radius=24, fill=white(0.08), outline=white(0.14), width=2)
        c.text(30, 59, label, "bold", 30, T.ON_NIGHT_SUB)
        r_box(c, 30 + label_width, 24, 70, card.race_number, light=True)
        text_x = 30 + label_width + 70 + 22
        c.text(text_x, 59, name, "disp", name_size, T.WHITE)
        if card.grade:
            grade_badge(c, text_x + c.text_width(name, "disp", name_size) + 18, 59, card.grade, 34)

    card_path = element(directory / f"{prefix}_card.png", (card_width, 118), featured_card)
    strip_top = top + 64 + 220 + 64 + 34
    placed = [
        Placed(brand, 110, 90, 0.0, duration, enter=0.24),
        Placed(heading_path, 110, top, 0.06, duration, enter=0.34, dx=-60),
        Placed(strip_path, 110, strip_top, 0.24, duration, enter=0.3, dx=-40),
        Placed(card_path, 110, strip_top + 64 + 34, 0.4, duration, enter=0.3, dy=24),
    ]
    glyph_box = (1060, top, 1810, top + block_height)
    glyph_size = course_glyph_size(venue_name, glyph_box[2] - glyph_box[0], glyph_box[3] - glyph_box[1])
    if glyph_size is not None:
        glyph_w, glyph_h = glyph_size
        glyph = element(directory / f"{prefix}_course.png", glyph_size, lambda c: course_glyph(c, venue_name, 0, 0, glyph_w))
        placed.append(
            Placed(
                glyph,
                round(glyph_box[0] + (glyph_box[2] - glyph_box[0] - glyph_w) / 2),
                round(glyph_box[1] + (glyph_box[3] - glyph_box[1] - glyph_h) / 2),
                0.12,
                duration,
                enter=0.5,
                dx=40,
            )
        )
    return _scene(base, base, duration, placed, directory / f"{prefix}.png", prefix)


def build_long_race(
    directory: Path,
    race: RaceVideoData,
    *,
    target_date: str,
    progress_index: int,
    progress_total: int,
    duration: float,
    prefix: str,
) -> MotionScene:
    """レース：上に会場×Rの札とレース名、左に AI偏差値の上位3頭と「4位から下はサイトで」の札、右に展開予測（左右の上下の端をそろえる）。

    prefix は動画の中で場面ごとに一意にする（会場をまたいで同じ名前にすると、後の会場の絵で上書きされる）。
    """
    card = race_card(race)
    base_canvas = VideoCanvas(*LONG_SIZE, background=T.BG)
    base_canvas.rect((0, 0, 1920, 150), fill=T.NIGHT)
    base_canvas.rect((0, 984, 1920, 1080), fill=T.BG)
    base_canvas.line((0, 985, 1920, 985), T.LINE, 2)
    base_canvas.text(90, 1032, LONG_FOOTER_TEXT, "bold", 32, T.NIGHT)
    base_canvas.paste_logo(1920 - 90 - 54, 1032 - 27, 54)
    pill_height = 56
    search_bar(base_canvas, 1920 - 90 - 54 - 36 - search_bar_width(base_canvas, pill_height), 1032, pill_height, dark=False)
    base = base_canvas.save(directory / f"{prefix}_base.png")

    counter = f"{progress_index} / {progress_total}"

    def header(c: VideoCanvas) -> None:
        plate(c, 0, 33, 84, card.venue, card.race_number, tone="white")
        counter_width = c.text(1740, 75, counter, "num", 40, T.ON_NIGHT_SUB, anchor="rm")
        c.text(114, 52, meta_line(card, date_label(card.date)), "bold", 28, T.ON_NIGHT_SUB)
        badge_width = (c.text_width(card.grade, "num" if card.grade.isascii() else "bold", 28) + 28 * 1.2 + 18) if card.grade else 0
        name, size = c.fit(card.race_name, "disp", 62, 1740 - 114 - counter_width - 60 - badge_width, 40)
        c.text(114, 106, name, "disp", size, T.WHITE)
        if card.grade:
            grade_badge(c, 114 + c.text_width(name, "disp", size) + 18, 106, card.grade, 28)

    header_path = element(directory / f"{prefix}_header.png", (1740, 150), header)
    bar = _progress_bar(directory / f"{prefix}_progress.png", 1920, 6, T.BRAND)
    top = card.scored_rows[:VIDEO_TOP_COUNT]
    left_title = element(
        directory / f"{prefix}_top_title.png",
        (860, 40),
        lambda c: c.text(0, 20, f"AI偏差値 上位{len(top)}頭", "bold", 32, T.BRAND),
    )
    placed = [
        # 見出しは切り替えの瞬間から出す（レースごとに白い面が一瞬空になると、44回のくり返しでちらつく）
        Placed(header_path, 90, 0, 0.0, duration, enter=0.0),
        Placed(bar, 0, 144, 0.0, duration, enter=0.0, reveal=duration, z=30),
        Placed(left_title, 90, LONG_TITLE_TOP, 0.0, duration, enter=0.0),
    ]
    row_height = (LONG_BODY_HEIGHT - LONG_ROW_GAP * 4) / 5
    s = row_height / 80
    for index, row in enumerate(top):
        row_path = element(
            directory / f"{prefix}_rank_{index + 1}.png",
            (860, row_height),
            lambda c, row=row, index=index: rank_row(c, 0, 0, 860, row, index, s=s, bar_width=220),
        )
        placed.append(
            Placed(row_path, 90, round(LONG_BODY_TOP + index * (row_height + LONG_ROW_GAP)), 0.04 + index * 0.06, duration, enter=0.22, dx=-40, z=12 + index)
        )
    # 4位から下は、5行の枠の残り（4・5行目の場所）に「サイトで見られます」の札。下の端は右の位置取りとそろう。
    rest = rest_rows(card, len(top))
    if rest:
        rest_top = round(LONG_BODY_TOP + len(top) * (row_height + LONG_ROW_GAP))
        rest_path = _long_rest_card(directory / f"{prefix}_rest.png", rest, len(top) + 1, LONG_BODY_TOP + LONG_BODY_HEIGHT - rest_top)
        placed.append(Placed(rest_path, 90, rest_top, 0.04 + len(top) * 0.06, duration, enter=0.22, dx=-40, z=12 + len(top)))

    plan = plan_lanes(card, 830, size=50, label_width=110)
    right_title = element(
        directory / f"{prefix}_lanes_title.png",
        (830, 40),
        lambda c: c.text(0, 20, "展開予測（序盤の位置取り）", "bold", 32, T.TURF),
    )
    placed.append(Placed(right_title, 1000, LONG_TITLE_TOP, 0.0, duration, enter=0.0))
    placed.append(_long_lanes(directory / f"{prefix}_lanes.png", plan, 0.34, duration))
    return _scene(base, base, duration, placed, directory / f"{prefix}_race.png", f"race-{race.race_number}")


# レースの場面の縦の割り付け（見出しの帯 0〜150、下の案内 984〜1080）。左の5行分の枠と右の位置取りを同じ高さにする。
LONG_TITLE_TOP = 192
LONG_BODY_TOP = 246
LONG_BODY_HEIGHT = 704
LONG_ROW_GAP = 18
LONG_REST_PAD = 28
LONG_REST_CHIP = 54


def _long_rest_card(path: Path, rest: Sequence[HorseRow], first_hidden: int, height: float) -> Path:
    """長尺の「4位から下の15頭は、サイトで見られます」と、その馬番（馬番の順）。中身は札の上下の中央に置く。"""
    width = 860
    inner = width - LONG_REST_PAD * 2
    chip = LONG_REST_CHIP
    while chip > 36 and 48 + 16 + rest_height(len(rest), inner, chip) > height - LONG_REST_PAD * 2:
        chip -= 2
    block = 48 + 16 + rest_height(len(rest), inner, chip)
    text = rest_text(first_hidden, len(rest))

    def draw(c: VideoCanvas) -> None:
        c.rect((0, 0, width, height), radius=20, fill=T.BG, outline=T.LINE, width=2)
        top = (height - block) / 2
        line, size = c.fit(text, "bold", 34, inner, 26)
        c.text(LONG_REST_PAD, top + 24, line, "bold", size, T.NIGHT)
        rest_chips(c, LONG_REST_PAD, top + 48 + 16, inner, rest, size=chip)

    return element(path, (width, height), draw)


def _long_lanes(path: Path, plan: Optional[LanePlan], start: float, duration: float) -> Placed:
    if plan is None:
        def empty(c: VideoCanvas) -> None:
            c.rect((0, 0, 830, LONG_BODY_HEIGHT), radius=25, fill=T.BG)
            c.text_center(415, LONG_BODY_HEIGHT / 2, "このレースは位置取りの予測がありません", "bold", 30, T.TURF)

        return Placed(element(path, (830, LONG_BODY_HEIGHT), empty), 1000, LONG_BODY_TOP, start, duration, enter=0.3, dx=50)

    stretched = stretch_lanes(plan, LONG_BODY_HEIGHT)
    return Placed(
        element(path, (830, stretched.height), lambda c: draw_lanes(c, 0, 0, 830, stretched)),
        1000,
        LONG_BODY_TOP,
        start,
        duration,
        enter=0.3,
        dx=50,
    )


def build_long_outro(directory: Path, *, duration: float, prefix: str = "999_outro") -> MotionScene:
    """締め：案内役の馬、「全頭のデータはサイトで」、4つの視点、検索の窓、住所と注記（画面の中央にそろえる）。"""
    base = VideoCanvas(*LONG_SIZE).save(directory / f"{prefix}_base.png")
    probe = VideoCanvas(1, 1, transparent=True)
    chips_width = 1120
    search_height = 96
    site_width = math.ceil(search_bar_width(probe, search_height)) + 2
    # 馬(230) + 48 + 見出し(116) + 48 + 4つの視点(116) + 48 + 検索の窓(96) + 36 + 注記(52)
    heights = (230, 48, 116, 48, 116, 48, search_height, 36, 52)
    top = round((1080 - sum(heights)) / 2)
    y_horse = top
    y_title = y_horse + 230 + 48
    y_views = y_title + 116 + 48
    y_site = y_views + 116 + 48
    y_note = y_site + search_height + 36

    horse = element(directory / f"{prefix}_horse.png", (230, 230), lambda c: c.paste_image(video_asset("guide-horse"), 0, 0, (230, 230)))
    title = element(directory / f"{prefix}_title.png", (1920, 116), lambda c: c.text_center(960, 58, "全頭のデータはサイトで", "disp", 94, T.WHITE))

    def chips(c: VideoCanvas) -> None:
        view_strip(c, 0, 4, chips_width, visual=150, label_size=38, gap=14, dark=True)

    chips_path = element(directory / f"{prefix}_views.png", (chips_width, 116), chips)

    site_path = element(
        directory / f"{prefix}_site.png",
        (site_width, search_height),
        lambda c: search_bar(c, 0, search_height / 2, search_height, dark=True),
    )
    note = element(
        directory / f"{prefix}_note.png",
        (1920, 52),
        lambda c: c.text_center(960, 26, f"{SITE_DOMAIN} · 登録不要 · 概要欄のリンクから", "bold", 34, T.ON_NIGHT_SUB),
    )
    placed = [
        Placed(horse, 845, y_horse, 0.0, duration, enter=0.3, dy=24),
        Placed(title, 0, y_title, 0.12, duration, enter=0.3, dy=20),
        Placed(chips_path, round((1920 - chips_width) / 2), y_views, 0.3, duration, enter=0.3, dy=20),
        Placed(site_path, round((1920 - site_width) / 2), y_site, 0.5, duration, enter=0.3),
        Placed(note, 0, y_note, 0.66, duration, enter=0.3),
    ]
    return _scene(base, base, duration, placed, directory / f"{prefix}.png", prefix)


# サムネイルは YouTube の一覧で 246×138 ほどに縮む。主役のレース名は、原寸で 56px（縮小で約11px）以上を保つ。
THUMBNAIL_LEFT = 56
THUMBNAIL_TEXT_WIDTH = THUMBNAIL_SIZE[0] - THUMBNAIL_LEFT * 2
THUMBNAIL_BLOCK = (124, 584)  # ロゴの下から、下の行（日付）の上まで。主役の固まりを、この中で縦の中央に置く
THUMBNAIL_ASIDE_RIGHT = 1040  # 右下は YouTube が再生時間を重ねるので、下の行はここまで
THUMBNAIL_NAME_MAX = 150
THUMBNAIL_NAME_ONE_LINE_MIN = 80  # 1行でこれより小さくなる長い名前は、自然な切れ目で2行にする
THUMBNAIL_NAME_TWO_LINE_MAX = 104
THUMBNAIL_NAME_MIN = 56
THUMBNAIL_NAME_PITCH = 1.14
THUMBNAIL_NOTE_RATIO = 0.5
THUMBNAIL_OTHERS_MAX = 72
THUMBNAIL_OTHERS_MIN = 60

# 地方の格は「サンライズカップ〔H1〕」のように名前に入っている。
LOCAL_GRADE_MARK = re.compile(r"〔([A-Za-z]{1,3}[1-3])〕")
# 名前の末尾の括弧（「(3上)」「（秋）」「[指定交流]」など）。
TRAILING_NOTE = re.compile(r"(?:\s*(?:\([^()]*\)|（[^（）]*）|\[[^\[\]]*\]|【[^【】]*】|〔[^〔〕]*〕))+$")
NAME_BREAK_AFTER = "・!！?？ 　"
NAME_BREAK_BEFORE = "(（[【〔"
NAME_KEEP_WITH_PREVIOUS = "杯賞盃記典特"  # 「〜杯」「〜賞」「〜記念」「〜特別」は前の語と離さない


LOCAL_GRADE_UNMARKED = 4  # 名前に格のしるしが無い地方重賞は、〔H3〕などのあと


def grade_race_order(race: RaceVideoData) -> tuple[int, int, int, int, str, str]:
    """重賞の序列（小さいほど上）。サムネイル・題名・Shorts の1本目（縦の表紙）が、この1つの並びを使う。

    G1 → Jpn1 → G2 → Jpn2 → G3 → Jpn3 → そのほかの重賞。
    同じ格のとき：地方重賞は名前の中のしるし（〔H1〕→〔H2〕→〔H3〕→ しるし無し）→ 中央が先 →
    R番号の大きい順（メインに近い方）→ 会場の並び → id。
    """
    rank = grade_priority(race.grade)
    local = LOCAL_GRADE_MARK.search(race.race_name or "") if rank == grade_priority("地方重賞") else None
    return (
        rank,
        int(local.group(1)[-1]) if local else LOCAL_GRADE_UNMARKED,
        0 if race.venue_name in JRA_VENUES else 1,
        -race.race_number,
        venue_name_to_slug(race.venue_name),
        race.id,
    )


def graded_for_thumbnail(races: Sequence[RaceVideoData]) -> list[RaceVideoData]:
    """サムネイルと題名に出す重賞の並び（grade_race_order）。1つ目が主役。"""
    return sorted((race for race in races if race.grade), key=grade_race_order)


def featured_for_thumbnail(races: Sequence[RaceVideoData], fallback: Optional[RaceVideoData]) -> Optional[RaceVideoData]:
    """サムネイルの主役のレース：序列でいちばん上の重賞。重賞が無ければ代表レース。"""
    graded = graded_for_thumbnail(races)
    return graded[0] if graded else fallback


def short_race_order(races: Sequence[RaceVideoData]) -> list[RaceVideoData]:
    """Shorts に収める順。重賞を序列の順で先に置く（1本目が縦の表紙で、横のサムネイルの主役と同じレース）。

    重賞でないレース（各場のメイン）は、渡された順のまま後ろに続ける。
    """
    return graded_for_thumbnail(races) + [race for race in races if not race.grade]


def thumbnail_name_parts(name: Optional[str], grade: Optional[str]) -> tuple[str, str, str]:
    """サムネイル用に、レース名を（主の名前・末尾の括弧・格のしるし）に分ける。

    地方の格（〔H1〕など）は格のしるしに回し、名前を大きく出す。
    「(3上)」「（秋）」など末尾の括弧は消さず、名前の後ろに小さく出す。
    """
    text = str(name or "").strip()
    badge = str(grade or "").strip()
    local = LOCAL_GRADE_MARK.search(text)
    if local:
        without = (text[: local.start()] + text[local.end():]).strip()
        if without:
            text = without
            if badge in ("", "重賞"):
                badge = local.group(1).upper()
    note = TRAILING_NOTE.search(text)
    if note and text[: note.start()].strip():
        return text[: note.start()].strip(), note.group(0).strip(), badge
    return text, "", badge


def _script(char: str) -> str:
    if "ァ" <= char <= "ヿ" or char == "ー":
        return "katakana"
    if "一" <= char <= "鿿" or char in "々〆":
        return "kanji"
    return "other"


def thumbnail_name_breaks(text: str) -> list[int]:
    """長いレース名を2行に分けるときの自然な切れ目（その位置の前で改行する）。

    記号のあと・括弧の前・カタカナと漢字の境目だけ。1文字ずつの折り返しはしない。
    """
    points: list[int] = []
    for index in range(1, len(text)):
        before, after = text[index - 1], text[index]
        if before in NAME_BREAK_AFTER or after in NAME_BREAK_BEFORE:
            points.append(index)
        elif {_script(before), _script(after)} == {"katakana", "kanji"} and after not in NAME_KEEP_WITH_PREVIOUS:
            points.append(index)
    return points


def thumbnail_name_layout(
    c: VideoCanvas,
    main: str,
    note: str,
    max_width: float,
    *,
    one_line_max: float = THUMBNAIL_NAME_MAX,
    one_line_min: float = THUMBNAIL_NAME_ONE_LINE_MIN,
    two_line_max: float = THUMBNAIL_NAME_TWO_LINE_MAX,
    smallest: float = THUMBNAIL_NAME_MIN,
) -> tuple[list[str], float]:
    """主役のレース名の行と大きさ。末尾の括弧（note）は最後の行の後ろに小さく付く。

    1行で one_line_min 以上なら1行。それより小さくなる名前は、自然な切れ目で2行にして大きく出す。
    切れ目が無ければ1行のまま縮め、最小でも入らなければ末尾を「…」にする。
    大きさの上限と下限は、横のサムネイルの値が既定。Shorts の見出しは縦の画面の値を渡す。
    """
    def note_width(size: float) -> float:
        return (size * 0.1 + c.text_width(note, "bold", size * THUMBNAIL_NOTE_RATIO)) if note else 0.0

    def widest(lines: Sequence[str], size: float) -> float:
        return max(c.text_width(line, "brand", size) + (note_width(size) if index == len(lines) - 1 else 0.0) for index, line in enumerate(lines))

    def largest(lines: Sequence[str], limit: float) -> float:
        size = min(limit, math.floor(limit * max_width / max(1.0, widest(lines, limit))))
        while size > 1 and widest(lines, size) > max_width:
            size -= 1
        return size

    one_line = largest([main], one_line_max)
    if one_line >= one_line_min:
        return [main], one_line
    best: Optional[tuple[float, float, list[str]]] = None
    for point in thumbnail_name_breaks(main):
        lines = [main[:point].rstrip(), main[point:].lstrip()]
        if not all(lines):
            continue
        size = largest(lines, two_line_max)
        balance = -abs(c.text_width(lines[0], "brand", size) - c.text_width(lines[1], "brand", size) - note_width(size))
        if best is None or (size, balance) > (best[0], best[1]):
            best = (size, balance, lines)
    if best is not None and best[0] > one_line:
        return best[2], best[0]
    if one_line >= smallest:
        return [main], one_line
    fitted, _ = c.fit(main, "brand", smallest, max_width - note_width(smallest), smallest)
    return [fitted], smallest


def thumbnail_others_line(
    c: VideoCanvas,
    others: Sequence[RaceVideoData],
    max_width: float,
    *,
    largest: float = THUMBNAIL_OTHERS_MAX,
    smallest: float = THUMBNAIL_OTHERS_MIN,
) -> tuple[str, float]:
    """同じ日のほかの重賞の行（名前を「・」でつなぐ）。読める大きさで入る数だけ出し、残りは「ほか」。"""
    names = [thumbnail_name_parts(race_card(race).race_name, None)[0] for race in others]
    names = [name for name in names if name]
    for count in range(len(names), 0, -1):
        text = "・".join(names[:count]) + (" ほか" if count < len(names) else "")
        size = largest
        while size > smallest and c.text_width(text, "brand", size) > max_width:
            size -= 1
        if c.text_width(text, "brand", size) <= max_width:
            return text, size
    if not names:
        return "", 0.0
    suffix = " ほか" if len(names) > 1 else ""
    fitted, size = c.fit(names[0], "brand", smallest, max_width - c.text_width(suffix, "brand", smallest), smallest)
    return fitted + suffix, size


def thumbnail_badge(c: VideoCanvas, x: float, cy: float, label: str, size: float) -> float:
    """格のしるし。G1〜G3・Jpn1〜3 は共通のバッジ。地方の格（H1 など）と「重賞」は地方重賞の色。幅を返す。"""
    if not label:
        return 0.0
    if label.upper().startswith(("G", "J")):
        return grade_badge(c, x, cy, label, size)
    kind = "num" if label.isascii() else "bold"
    width = c.text_width(label, kind, size) + size * 1.2
    height = size * 1.55
    c.rect((x, cy - height / 2, x + width, cy + height / 2), radius=size * 0.33, fill=T.GRADE["LOCAL"])
    c.text_center(x + width / 2, cy, label, kind, size, T.WHITE)
    return width


def draw_thumbnail(
    path: Path,
    *,
    target_date: str,
    headline: str,
    accent: str,
    featured: Optional[RaceVideoData],
    asset: Optional[VisualAsset],
    others: Sequence[RaceVideoData] = (),
) -> Path:
    """サムネイル（1280×720）：写真＋幕。主役は格のしるしとレース名（一覧の小さな表示でも読める大きさ）。

    日付・「全Nレース」・「AI分析」は下の行に小さく置く。others は同じ日のほかの重賞（名前だけを1行で足す）。
    右下は YouTube が再生時間を重ねるので、文字を置かない。
    """
    c = VideoCanvas(*THUMBNAIL_SIZE)
    c.paste_image(photo_with_scrim(THUMBNAIL_SIZE, asset, THUMBNAIL_SCRIM), 0, 0, THUMBNAIL_SIZE)
    left, width = THUMBNAIL_LEFT, THUMBNAIL_TEXT_WIDTH
    lockup(c, left, 74, 52, dark=True)

    if featured is not None:
        card = race_card(featured)
        main, note, badge = thumbnail_name_parts(card.race_name, card.grade)
        meta = f"{card.venue}{card.race_number}R"
        aside = [(headline, T.WHITE), (accent, T.WHITE)]
        if not main:
            main, meta = meta, ""
    else:
        main, note, badge, meta = headline, "", "", ""
        aside = [(accent, T.WHITE)]

    # 下の行：日付 ＋「全Nレース」＋「AI分析」
    number, weekday = short_date(target_date).split("(", 1)
    cursor = left + c.text(left, 640, number, "num", 68, T.WHITE) + 6
    cursor += c.text(cursor, 645, f"({weekday}", "bold", 38, T.WHITE) + 26
    aside_size = 46.0
    while aside_size > 30 and sum(c.text_width(text, "brand", aside_size) for text, _ in aside) + 14 * (len(aside) - 1) > THUMBNAIL_ASIDE_RIGHT - cursor:
        aside_size -= 1
    for text, color in aside:
        cursor += c.text(cursor, 642, text, "brand", aside_size, color) + 14

    # 主役の固まり：格のしるし＋会場とR → レース名 → ほかの重賞
    lines, name_size = thumbnail_name_layout(c, main, note, width)
    others_text, others_size = thumbnail_others_line(c, others, width)
    meta_height = 72 if (badge or meta) else 0
    name_height = name_size * THUMBNAIL_NAME_PITCH * len(lines)
    others_height = others_size * 1.3 if others_text else 0
    total = meta_height + (14 if meta_height else 0) + name_height + (12 if others_text else 0) + others_height
    y = THUMBNAIL_BLOCK[0] + (THUMBNAIL_BLOCK[1] - THUMBNAIL_BLOCK[0] - total) / 2
    if meta_height:
        x = left
        if badge:
            x += thumbnail_badge(c, x, y + meta_height / 2, badge, 46) + 18
        if meta:
            c.text(x, y + meta_height / 2, meta, "bold", 48, T.ON_NIGHT_SUB)
        y += meta_height + 14
    for index, line in enumerate(lines):
        cy = y + name_size * THUMBNAIL_NAME_PITCH * (index + 0.5)
        line_width = c.text(left, cy, line, "brand", name_size, T.WHITE)
        if note and index == len(lines) - 1:
            c.text(left + line_width + name_size * 0.1, cy + name_size * 0.18, note, "bold", name_size * THUMBNAIL_NOTE_RATIO, T.ON_NIGHT_SUB)
    y += name_height
    if others_text:
        c.text(left, y + 12 + others_height / 2, others_text, "brand", others_size, T.ON_NIGHT_SUB)
    return c.save(path, fmt="JPEG")


# Shorts のサムネイル（1080×1920）。一覧では 9:16 の縦のまま、ほかの面では中央を 3:2 ほどに切って出ることがある。
# 日付〜見出しの固まりは、切られても残る中央の帯（SHORT_THUMBNAIL_BAND）の縦の中央に置く。下の2割は題名が重なる。
SHORT_THUMBNAIL_LEFT = 80
SHORT_THUMBNAIL_TEXT_WIDTH = SHORT_SIZE[0] - SHORT_THUMBNAIL_LEFT * 2
SHORT_THUMBNAIL_BAND = (600, 1320)
SHORT_THUMBNAIL_NAME_MAX = 220
SHORT_THUMBNAIL_NAME_ONE_LINE_MIN = 120
SHORT_THUMBNAIL_NAME_TWO_LINE_MAX = 160
SHORT_THUMBNAIL_NAME_MIN = 72
SHORT_THUMBNAIL_OTHERS_MAX = 68
SHORT_THUMBNAIL_OTHERS_MIN = 52
SHORT_THUMBNAIL_OTHERS_RATIO = 0.8  # ほかの重賞は、主役の名前より小さくする
# 上と中央（文字の面）は暗く、写真の馬群（下）は見せる。
SHORT_THUMBNAIL_SCRIM = ((0.0, 0.84), (0.7, 0.92), (0.86, 0.55), (1.0, 0.3))


def draw_short_thumbnail(
    path: Path,
    *,
    target_date: str,
    headline: str,
    accent: str,
    featured: Optional[RaceVideoData],
    asset: Optional[VisualAsset],
    others: Sequence[RaceVideoData] = (),
) -> Path:
    """Shorts のサムネイル（1080×1920）：横のサムネイルと同じ中身を縦に積む。

    上から ロゴ → 日付 → 格のしるし＋会場とR → レース名 → ほかの重賞 →「重賞Nレース」「AI分析」。
    ロゴ以外の固まりを中央の帯の縦の中央に置き、帯に入らないときはレース名を小さくする。
    others は同じ日のほかの重賞（1行・入らない分は「ほか」）。
    """
    c = VideoCanvas(*SHORT_SIZE)
    c.paste_image(photo_with_scrim(SHORT_SIZE, asset, SHORT_THUMBNAIL_SCRIM, horizontal=False), 0, 0, SHORT_SIZE)
    left, width = SHORT_THUMBNAIL_LEFT, SHORT_THUMBNAIL_TEXT_WIDTH

    if featured is not None:
        card = race_card(featured)
        main, note, badge = thumbnail_name_parts(card.race_name, card.grade)
        meta = f"{card.venue}{card.race_number}R"
        aside = [(headline, T.WHITE), (accent, T.WHITE)]
        if not main:
            main, meta = meta, ""
    else:
        main, note, badge, meta = headline, "", "", ""
        aside = [(accent, T.WHITE)]

    lines, name_size = thumbnail_name_layout(
        c,
        main,
        note,
        width,
        one_line_max=SHORT_THUMBNAIL_NAME_MAX,
        one_line_min=SHORT_THUMBNAIL_NAME_ONE_LINE_MIN,
        two_line_max=SHORT_THUMBNAIL_NAME_TWO_LINE_MAX,
        smallest=SHORT_THUMBNAIL_NAME_MIN,
    )
    others_text, others_size = thumbnail_others_line(
        c,
        others,
        width,
        largest=max(SHORT_THUMBNAIL_OTHERS_MIN, min(SHORT_THUMBNAIL_OTHERS_MAX, math.floor(name_size * SHORT_THUMBNAIL_OTHERS_RATIO))),
        smallest=SHORT_THUMBNAIL_OTHERS_MIN,
    )
    aside_size = 80.0
    while aside_size > 56 and sum(c.text_width(text, "brand", aside_size) for text, _ in aside) + 24 * (len(aside) - 1) > width:
        aside_size -= 1

    date_height = 120
    meta_height = 92 if (badge or meta) else 0
    others_height = others_size * 1.3 if others_text else 0
    aside_height = aside_size * 1.3
    rest = date_height + (8 + meta_height if meta_height else 0) + 8 + (12 + others_height if others_text else 0) + 32 + aside_height
    band_height = SHORT_THUMBNAIL_BAND[1] - SHORT_THUMBNAIL_BAND[0]
    # 帯に入らない分は、レース名を小さくして収める（行の分け方は変えない）
    name_size = max(SHORT_THUMBNAIL_NAME_MIN, min(name_size, (band_height - rest) / (THUMBNAIL_NAME_PITCH * len(lines))))
    name_height = name_size * THUMBNAIL_NAME_PITCH * len(lines)
    total = rest + name_height
    y = SHORT_THUMBNAIL_BAND[0] + (band_height - total) / 2

    # ロゴ（帯の外）→ 日付
    lockup(c, left, y - 84, 72, dark=True)
    number, weekday = short_date(target_date).split("(", 1)
    cursor = left + c.text(left, y + date_height / 2, number, "num", 104, T.WHITE) + 10
    c.text(cursor, y + date_height / 2 + 10, f"({weekday}", "bold", 56, T.WHITE)
    y += date_height

    # 主役：格のしるし＋会場とR → レース名 → ほかの重賞
    if meta_height:
        y += 8
        x = left
        if badge:
            x += thumbnail_badge(c, x, y + meta_height / 2, badge, 56) + 24
        if meta:
            c.text(x, y + meta_height / 2, meta, "bold", 60, T.ON_NIGHT_SUB)
        y += meta_height
    y += 8
    for index, line in enumerate(lines):
        cy = y + name_size * THUMBNAIL_NAME_PITCH * (index + 0.5)
        line_width = c.text(left, cy, line, "brand", name_size, T.WHITE)
        if note and index == len(lines) - 1:
            c.text(left + line_width + name_size * 0.1, cy + name_size * 0.18, note, "bold", name_size * THUMBNAIL_NOTE_RATIO, T.ON_NIGHT_SUB)
    y += name_height
    if others_text:
        y += 12
        c.text(left, y + others_height / 2, others_text, "brand", others_size, T.ON_NIGHT_SUB)
        y += others_height

    # 見出し：「重賞Nレース」＋「AI分析」
    y += 32
    cursor = left
    for text, color in aside:
        cursor += c.text(cursor, y + aside_height / 2, text, "brand", aside_size, color) + 24
    return c.save(path, fmt="JPEG")


# ---------------------------------------------------------------------------
# Shorts（1080×1920）
# ---------------------------------------------------------------------------
SHORT_PHASES = (("cover", 0.0, 1.2), ("top5", 1.2, 5.0), ("lanes", 5.0, 12.0))
SHORT_CLOSING = ("closing", 12.0, 15.5)


def short_phase_windows(duration: float, *, include_closing: bool, has_lanes: bool) -> list[tuple[str, float, float]]:
    """場面の時間。締めの無いレースは 12 秒の型を duration に合わせて縮める。"""
    if include_closing:
        scale = 1.0
        body_end = SHORT_CLOSING[1]
    else:
        scale = duration / SHORT_PHASES[-1][2]
        body_end = duration
    windows = [(name, start * scale, end * scale) for name, start, end in SHORT_PHASES]
    if not has_lanes:
        windows = [windows[0], ("top5", windows[1][1], windows[2][2])]
    windows[-1] = (windows[-1][0], windows[-1][1], body_end)
    if include_closing:
        windows.append((SHORT_CLOSING[0], SHORT_CLOSING[1], duration))
    return windows


def build_short_race(
    directory: Path,
    race: RaceVideoData,
    *,
    target_date: str,
    race_index: int,
    race_total: int,
    asset: Optional[VisualAsset],
    video: Optional[VideoAsset],
    branded: bool,
    include_closing: bool,
    duration: float,
) -> MotionScene:
    """Shorts の1レース。上に見出しと伸びる棒、その下の場所に各場面の中身を上下の中央にそろえて置く。"""
    card = race_card(race)
    plan = plan_lanes(card, SHORT_WIDTH, size=64, label_width=130, right_pad=SHORT_INNER_PAD)
    windows = short_phase_windows(duration, include_closing=include_closing, has_lanes=plan is not None)

    base_canvas = VideoCanvas(*SHORT_SIZE)
    base_canvas.paste_image(short_photo_base(asset), 0, 0, SHORT_SIZE)
    if branded:
        lockup(base_canvas, SHORT_LEFT, 138, 56, dark=True)
    base = base_canvas.save(directory / "000_short_base.png")

    header_path, header_height = _short_header(directory / "000_header.png", card, race_index, race_total)
    progress_y = round(SHORT_HEADER_TOP + header_height + 22)
    area = (progress_y + 8 + 40, SHORT_CONTENT_BOTTOM)
    track = element(directory / "000_track.png", (SHORT_WIDTH, 8), lambda c: c.rect((0, 0, SHORT_WIDTH, 8), radius=4, fill=white(0.14)))
    placed: list[Placed] = [
        Placed(header_path, SHORT_LEFT, SHORT_HEADER_TOP, 0.0, duration, enter=0.0, z=40),
        Placed(track, SHORT_LEFT, progress_y, 0.0, duration, enter=0.0, z=41),
        Placed(_progress_bar(directory / "000_progress.png", SHORT_WIDTH, 8, T.BRAND), SHORT_LEFT, progress_y, 0.0, duration, enter=0.0, reveal=duration, z=42),
    ]
    previews: dict[str, list[Placed]] = {}
    for order, (name, start, end) in enumerate(windows):
        exit_fade = 0.12 if end < duration - 0.01 else 0.0
        enter = 0.0 if start == 0.0 else 0.18
        items = {
            "cover": lambda: _short_cover(directory, card),
            "top5": lambda: _short_top5(directory, card, branded=branded),
            "lanes": lambda: _short_lanes(directory, plan),
            "closing": lambda: _short_closing(directory, branded=branded),
        }[name]()
        phase_items = []
        for offset, (path, x, y) in enumerate(_center_block(items, area)):
            stagger = 0.0 if start == 0.0 else min(0.25, offset * 0.05)
            phase_items.append(
                Placed(path, x, y, start + stagger, end, enter=enter, exit=exit_fade, dy=24 if enter else 0, z=10 + order * 10 + offset)
            )
        placed.extend(phase_items)
        previews[name] = phase_items

    fixed = placed[:2]
    # ロゴの右の検索の窓。締めの場面では大きな検索の窓を出すので、そこで消す（同じ物を2つ出さない）。
    pill = _short_search_pill(directory / "000_search.png") if branded else None
    preview_names = {"cover": "000_intro.png", "top5": "001_top5.png", "lanes": "002_lanes.png", "closing": "999_outro.png"}
    for name, items in previews.items():
        layers = [(item.path, item.x, item.y) for item in [*fixed, *items]]
        if pill is not None and name != "closing":
            layers.append(pill)
        compose_preview(base, layers, directory / preview_names[name])
    final_name = "closing" if include_closing else windows[-1][0]

    validate_short_layers(placed)
    extra: list[MotionLayer] = []
    render_background = base
    if video is not None:
        render_background = video.path
        extra.append(MotionLayer(scrim_layer(directory / "000_video_scrim.png", SHORT_SIZE, SHORT_SCRIM, horizontal=False), 0, 0, 0.0, duration, enter_duration=0.0, z_index=1))
        if branded:
            brand = element(directory / "000_brand.png", (400, 60), lambda c: lockup(c, 0, 30, 56, dark=True))
            extra.append(MotionLayer(brand, SHORT_LEFT, 108, 0.0, duration, enter_duration=0.0, z_index=2))
    if pill is not None:
        pill_end = next((start for name, start, _ in windows if name == "closing"), duration)
        extra.append(MotionLayer(
            pill[0], pill[1], pill[2], 0.0, pill_end,
            enter_duration=0.0, exit_duration=0.12 if pill_end < duration - 0.01 else 0.0, z_index=3,
        ))
    return MotionScene(
        background_path=render_background,
        duration_seconds=duration,
        preview_path=directory / preview_names[final_name],
        layers=[*extra, *(item.layer() for item in placed)],
        scene_id=f"short-{race.id}",
    )


def _center_block(items: Sequence[tuple[Path, int, float]], area: tuple[float, float]) -> list[tuple[Path, int, int]]:
    """場面の中身（上からの相対位置で並べた要素）を、場所の上下の中央に置く。"""
    if not items:
        return []
    bottoms = []
    for path, _, y in items:
        with Image.open(path) as image:
            bottoms.append(y + image.height)
    height = max(bottoms)
    offset = area[0] + max(0.0, (area[1] - area[0] - height) / 2)
    return [(path, x, round(offset + y)) for path, x, y in items]


# Shorts の見出し：1段目に会場×Rの札・格のしるし・日付とコース、2段目にレース名を幅いっぱいに出す（横のサムネイルと同じ組み方）。
# 見出しは全場面を通して出るので、YouTube がどのコマを表紙に選んでも、レース名が大きく読める。
# 下の場面の中身は 872px まで（TikTok 用の上位5頭がいちばん高い）。それが入るのは、見出しの高さが 318px まで。2行のときも、それを超えない大きさにする。
SHORT_HEADER_ROW = 88
SHORT_NAME_TOP = SHORT_HEADER_ROW + 12
SHORT_NAME_WIDTH = SHORT_SAFE_RIGHT - SHORT_LEFT
SHORT_NAME_MAX = 136
SHORT_NAME_ONE_LINE_MIN = 76  # 1行でこれより小さくなる長い名前は、自然な切れ目で2行にする
SHORT_NAME_TWO_LINE_MAX = 90
SHORT_NAME_MIN = 56
SHORT_NAME_WRAP_SIZES = (72, 68, 64, 60, 56, 52, 48, 44)


def short_header_name(c: VideoCanvas, card: RaceCard) -> tuple[list[str], float, str, str]:
    """Shorts の見出しのレース名：行・大きさ・末尾の括弧・格のしるし。

    横のサムネイルと同じ決め方（1行で大きく。長い名前は自然な切れ目で2行）。
    自然な切れ目が無く、最小の大きさでも1行に入らない名前だけは、「…」で切らずに2行へ折り返す。
    """
    main, note, badge = thumbnail_name_parts(card.race_name, card.grade)
    if not main:
        main = f"{card.venue}{card.race_number}R"
    lines, size = thumbnail_name_layout(
        c,
        main,
        note,
        SHORT_NAME_WIDTH,
        one_line_max=SHORT_NAME_MAX,
        one_line_min=SHORT_NAME_ONE_LINE_MIN,
        two_line_max=SHORT_NAME_TWO_LINE_MAX,
        smallest=SHORT_NAME_MIN,
    )
    if lines[-1].endswith("…") and not main.endswith("…"):
        lines, size = c.wrap(main + note, "brand", SHORT_NAME_WRAP_SIZES, SHORT_NAME_WIDTH, max_lines=2)
        note = ""
    return lines, size, note, badge


def _short_header(path: Path, card: RaceCard, race_index: int, race_total: int) -> tuple[Path, float]:
    """1段目：会場×Rの札・格のしるし・日付とコースと頭数。2段目：レース名（幅いっぱい。長い名前は2行）。高さも返す。"""
    probe = VideoCanvas(1, 1, transparent=True)
    counter = f"{race_index} / {race_total}" if race_total > 1 else ""
    counter_width = probe.text_width(counter, "num", 34) + 20 if counter else 0
    lines, size, note, badge = short_header_name(probe, card)
    line_height = size * THUMBNAIL_NAME_PITCH
    height = SHORT_NAME_TOP + line_height * len(lines) + 6

    def draw(c: VideoCanvas) -> None:
        row_center = 2 + 84 / 2
        plate(c, 0, 2, 84, card.venue, card.race_number, tone="white")
        x = 106.0
        if badge:
            x += thumbnail_badge(c, x, row_center, badge, 30) + 16
        meta, meta_size = c.fit(meta_line(card, short_date(card.date)), "bold", 32, SHORT_NAME_WIDTH - x - counter_width, 24)
        c.text(x, row_center, meta, "bold", meta_size, T.ON_NIGHT_SUB)
        if counter:
            c.text(SHORT_NAME_WIDTH, row_center, counter, "num", 34, T.ON_NIGHT_SUB, anchor="rm")
        for index, line in enumerate(lines):
            cy = SHORT_NAME_TOP + line_height * (index + 0.5)
            line_width = c.text(0, cy, line, "brand", size, T.WHITE)
            if note and index == len(lines) - 1:
                c.text(line_width + size * 0.1, cy + size * 0.18, note, "bold", size * THUMBNAIL_NOTE_RATIO, T.ON_NIGHT_SUB)

    return element(path, (SHORT_WIDTH, height), draw), height


def _short_label(path: Path, text: str, color: Color) -> Path:
    return element(path, (SHORT_WIDTH, 56), lambda c: c.text(0, 28, text, "bold", 42, color))


def position_dots(c: VideoCanvas, x: float, cy: float, position: Optional[str], *, size: float = 36) -> float:
    """位置取りの3つの点（左から後方・中団・先行。今回の位置を紺で）と名前。サイトの位置取りの表示と同じ形。幅を返す。"""
    radius = size * 0.24
    active = {"後方": 0, "中団": 1, "先行": 2}.get(position or "")
    for index in range(3):
        c.circle(x + radius + index * radius * 2.8, cy, radius, fill=T.NIGHT if index == active else T.LINE)
    text_x = x + radius * 2 + 2 * radius * 2.8 + size * 0.36
    width = c.text(text_x, cy, position or "予測なし", "bold", size, T.NIGHT)
    return text_x - x + width


def _short_cover(directory: Path, card: RaceCard) -> list[tuple[Path, int, float]]:
    """表紙：最初の1.2秒でレース名と AI偏差値1位が分かる。2位との差と序盤の位置取りも添える。"""
    leader = card.scored_rows[0] if card.scored_rows else None
    items: list[tuple[Path, int, float]] = [
        (_short_label(directory / "010_cover_label.png", "AI偏差値 1位", T.WHITE), SHORT_LEFT, 0)
    ]
    if leader is None:
        return items
    runner_up = card.scored_rows[1] if len(card.scored_rows) > 1 else None
    # 数字は左と中ほどに置き、右の操作ボタンの下に入らない。区切り線と棒は左右対称に伸ばす。
    inner_right = SHORT_WIDTH - 48
    card_height = 700

    def leader_card(c: VideoCanvas) -> None:
        c.rect((0, 0, SHORT_WIDTH, card_height), radius=36, fill=T.WHITE)
        c.rect((0, 0, SHORT_WIDTH, card_height), radius=36, outline=T.BRAND, width=4)
        horse_no(c, 48 + 60, 48 + 60, 120, leader.number, leader.waku)
        name, size = c.fit(leader.name, "disp", 96, inner_right - (48 + 120 + 28), 52)
        c.text(48 + 120 + 28, 108, name, "disp", size, T.NIGHT)
        c.line((48, 220, inner_right, 220), T.LINE, 2)
        c.text(48, 290, "AI偏差値", "bold", 40, T.BRAND)
        c.text(40, 440, f"{leader.score:.1f}", "num", 210, T.BRAND)
        column = 520
        if runner_up is not None:
            c.text(column, 290, "2位との差", "bold", 38, T.MUTED)
            c.text(column, 368, f"+{leader.score - runner_up.score:.1f}", "num", 84, T.NIGHT)
        c.text(column, 466, "序盤の位置取り", "bold", 38, T.MUTED)
        position_dots(c, column, 536, leader.position, size=46)
        score_bar(c, 48, 628, inner_right - 48, 20, leader.score, highlight=True)

    items.append((element(directory / "011_cover_card.png", (SHORT_WIDTH, card_height), leader_card), SHORT_LEFT, 76))
    return items


def _short_top5(directory: Path, card: RaceCard, *, branded: bool) -> list[tuple[Path, int, float]]:
    """順位の場面。サイトへ案内する版は上位3頭と「4位から下はサイトで」の札、TikTok 用の版は上位5頭。"""
    rows = card.scored_rows[: VIDEO_TOP_COUNT if branded else 5]
    s = 1.8
    row_height = 80 * s
    items: list[tuple[Path, int, float]] = [
        (_short_label(directory / "020_top5_label.png", f"AI偏差値 上位{len(rows)}頭", T.ON_NIGHT_SUB), SHORT_LEFT, 0)
    ]
    cursor = 72.0
    for index, row in enumerate(rows):
        path = element(
            directory / f"02{index + 1}_top5_row.png",
            (SHORT_WIDTH, row_height),
            lambda c, row=row, index=index: rank_row_dark(c, 0, 0, SHORT_WIDTH, row, index, s=s, bar_width=130, right_pad=SHORT_INNER_PAD),
        )
        items.append((path, SHORT_LEFT, cursor))
        cursor += row_height + 20
    rest = rest_rows(card, len(rows)) if branded else []
    if rest:
        items.append((_short_rest_card(directory / "029_top5_rest.png", rest, len(rows) + 1), SHORT_LEFT, cursor + 16))
    return items


SHORT_REST_PAD = 32
SHORT_REST_CHIP = 60


def _short_rest_card(path: Path, rest: Sequence[HorseRow], first_hidden: int) -> Path:
    """「4位から下の15頭は、サイトで見られます」と、その馬番（馬番の順）。順位を見せない馬が何頭いるかを形で示す。"""
    inner = SHORT_WIDTH - SHORT_REST_PAD * 2 - SHORT_INNER_PAD
    chips_height = rest_height(len(rest), inner, SHORT_REST_CHIP)
    height = SHORT_REST_PAD + 56 + 18 + chips_height + SHORT_REST_PAD
    text = rest_text(first_hidden, len(rest))

    def draw(c: VideoCanvas) -> None:
        c.rect((0, 0, SHORT_WIDTH, height), radius=28, fill=white(0.07), outline=white(0.14), width=1)
        line, size = c.fit(text, "bold", 40, inner, 30)
        c.text(SHORT_REST_PAD, SHORT_REST_PAD + 28, line, "bold", size, T.WHITE)
        rest_chips(c, SHORT_REST_PAD, SHORT_REST_PAD + 56 + 18, inner, rest, size=SHORT_REST_CHIP)

    return element(path, (SHORT_WIDTH, height), draw)


def _short_lanes(directory: Path, plan: Optional[LanePlan]) -> list[tuple[Path, int, float]]:
    if plan is None:
        return []
    stretched = stretch_lanes(plan, SHORT_LANES_MIN_HEIGHT)
    label = _short_label(directory / "030_lanes_label.png", "序盤の位置取り", T.ON_NIGHT_SUB)
    lanes_path = element(directory / "031_lanes.png", (SHORT_WIDTH, stretched.height), lambda c: draw_lanes(c, 0, 0, SHORT_WIDTH, stretched, dark=True))
    return [(label, SHORT_LEFT, 0), (lanes_path, SHORT_LEFT, 72)]


# 位置取りの図の最小の高さ（頭数が少なくても、順位の場面と同じくらいの固まりにする）
SHORT_LANES_MIN_HEIGHT = 780


def text_center_ink(c: VideoCanvas, cx: float, cy: float, text: str, kind: str, size: float, color: Color, width: float) -> None:
    """文字の実際に描かれる範囲（字の左右の余白を除いた形）で、横の中央にそろえる。
    書体によっては字の送り幅と形の幅が違い、text_center だけでは数px左右にずれる（ゴシックの書体にしたときに出た。2026-09-26）。"""
    probe = VideoCanvas(round(width), round(size * 2), transparent=True)
    probe.text_center(width / 2, size, text, kind, size, color)
    box = probe.image.getchannel("A").getbbox()
    offset = ((box[0] + box[2]) / 2 / SCALE - width / 2) if box else 0.0
    c.text_center(cx - offset, cy, text, kind, size, color)


SHORT_PILL_HEIGHT = 64


def _short_search_pill(path: Path) -> tuple[Path, int, int]:
    """上の段、ロゴの右に置く小さな検索の窓（締め以外の場面で出す）。"""
    probe = VideoCanvas(1, 1, transparent=True)
    height = SHORT_PILL_HEIGHT
    box = (math.ceil(search_bar_width(probe, height)) + 2, height + 4)
    image = element(path, box, lambda c: search_bar(c, 0, box[1] / 2, height, dark=True))
    return image, round(SHORT_LEFT + lockup_width(probe, 56) + 32), round(138 - box[1] / 2)


def _short_closing(directory: Path, *, branded: bool) -> list[tuple[Path, int, float]]:
    """締め。サイトへ案内する版は、検索する言葉を大きく出す。TikTok 用の版は案内役の馬とサイトへの案内を入れない。画面の中央にそろえる。"""
    items: list[tuple[Path, int, float]] = []
    cursor = 0.0
    if branded:
        horse = element(directory / "040_closing_horse.png", (200, 200), lambda c: c.paste_image(video_asset("guide-horse"), 0, 0, (200, 200)))
        items.append((horse, round((1080 - 200) / 2), cursor))
        cursor += 200 + 36
    lines = ("全頭のデータは", "サイトで無料公開") if branded else ("対戦成績と馬番の傾向も", "同じ基準で整理")

    def title(c: VideoCanvas) -> None:
        for index, line in enumerate(lines):
            text_center_ink(c, SHORT_WIDTH / 2, 52 + index * 104, line, "disp", 80, T.WHITE, SHORT_WIDTH)

    items.append((element(directory / "041_closing_title.png", (SHORT_WIDTH, 208), title), SHORT_LEFT, cursor))
    cursor += 208 + (36 if branded else 44)
    strip_h = 120

    def chips(c: VideoCanvas) -> None:
        view_strip(c, 0, 4, SHORT_WIDTH, visual=150, label_size=38, gap=14, dark=True)

    items.append((element(directory / "042_closing_views.png", (SHORT_WIDTH, strip_h), chips), SHORT_LEFT, cursor))
    cursor += strip_h + 44
    if not branded:
        note = "過去データをもとにした参考情報です"
        items.append((
            element(directory / "043_closing_note.png", (SHORT_WIDTH, 60), lambda c: c.text_center(SHORT_WIDTH / 2, 30, note, "bold", 40, T.ON_NIGHT_SUB)),
            SHORT_LEFT,
            cursor,
        ))
        return items
    # 検索の窓と、その下に住所と「登録不要」。1つの固まりとして中央にそろえる。
    bar_height = 104
    search_height = bar_height + 24 + 52

    def search(c: VideoCanvas) -> None:
        width = search_bar_width(c, bar_height)
        search_bar(c, (SHORT_WIDTH - width) / 2, bar_height / 2, bar_height, dark=True)
        c.text_center(SHORT_WIDTH / 2, bar_height + 24 + 26, f"{SITE_DOMAIN} · 登録不要", "bold", 38, T.ON_NIGHT_SUB)

    items.append((element(directory / "043_closing_search.png", (SHORT_WIDTH, search_height), search), SHORT_LEFT, cursor))
    return items


def validate_short_layers(placed: Sequence[Placed]) -> None:
    """文字・数字・札が、Shorts の上の見出しから下の題名・説明の上までに収まることを確かめる。場面が時間の上で重ならないことも。"""
    left_limit, top_limit, right_limit, bottom_limit = SHORT_SAFE_BOX
    for item in placed:
        if item.reveal:
            continue
        with Image.open(item.path) as source:
            bounds = source.getchannel("A").getbbox()
        if bounds is None:
            continue
        for dx, dy in {(0, 0), (item.dx, item.dy)}:
            left = item.x + dx + bounds[0]
            top = item.y + dy + bounds[1]
            right = item.x + dx + bounds[2]
            bottom = item.y + dy + bounds[3]
            if left < left_limit or top < top_limit or right > right_limit or bottom > bottom_limit:
                raise ValueError(
                    "Shortsの文字・数字が安全な範囲の外にあります: "
                    f"{item.path.name} bounds=({left},{top},{right},{bottom})"
                )
    windows: dict[str, tuple[float, float]] = {}
    for item in placed:
        phase = item.path.name[:2]
        if phase in {"01", "02", "03", "04"}:
            start, end = windows.get(phase, (item.start, item.end))
            windows[phase] = (min(start, item.start), max(end, item.end))
    ordered = sorted(windows.values())
    for (_, previous_end), (next_start, _) in zip(ordered, ordered[1:]):
        if next_start < previous_end - 1e-6:
            raise ValueError("Shortsの場面が時間の上で重なっています")
