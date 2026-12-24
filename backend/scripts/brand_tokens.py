"""UMA-FREE のブランド色（SNS画像・動画用）。

ロゴ（インディゴの円と紺の線の馬）から決めた値で、
frontend/tailwind.config.ts・frontend/app/globals.css・frontend/lib/brand.ts と同じ値にそろえる。
値を変えるときは4か所を同時に変える（frontend の `npm run design:audit` が一致を確かめる）。
"""

from __future__ import annotations


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    value = value.lstrip("#")
    return (int(value[0:2], 16), int(value[2:4], 16), int(value[4:6], 16))


# 基本の9色（2026-12-24 に36色から減らした。サイトと同じ）
NIGHT_HEX = "#0E1440"  # 紺：文字・夜の面
MUTED_HEX = "#5A6183"  # 灰：補足の文字・ふつうの棒
LINE_HEX = "#E2E5EF"  # 線
BG_HEX = "#F3F5FA"  # 淡い面
BRAND_HEX = "#4C4EFF"  # インディゴ：強調・AIの数字・G1（夜の紺の上の文字には使わず、白にする）
GOAL_HEX = "#D42A35"  # 赤：ゴール・G2
TURF_HEX = "#1F7F49"  # 緑：芝・G3
DIRT_HEX = "#9A6126"  # 茶：ダート・地方
# 夜の紺の上の薄い字と線（白を 72%・16% 重ねた色）
ON_NIGHT_SUB_HEX = "#BBBDC9"
ON_NIGHT_LINE_HEX = "#353A5F"
GRADE_HEX = {"G1": BRAND_HEX, "G2": GOAL_HEX, "G3": TURF_HEX, "LOCAL": DIRT_HEX}
# 前のロゴの線の紺。ロゴの絵の中だけで使う（字や面には使わない）
LOGO_LINE_HEX = "#1C2787"

# Pillow 用（RGB）
NIGHT = hex_to_rgb(NIGHT_HEX)
MUTED = hex_to_rgb(MUTED_HEX)
LINE = hex_to_rgb(LINE_HEX)
BG = hex_to_rgb(BG_HEX)
BRAND = hex_to_rgb(BRAND_HEX)
GOAL = hex_to_rgb(GOAL_HEX)
TURF = hex_to_rgb(TURF_HEX)
DIRT = hex_to_rgb(DIRT_HEX)
ON_NIGHT_SUB = hex_to_rgb(ON_NIGHT_SUB_HEX)
ON_NIGHT_LINE = hex_to_rgb(ON_NIGHT_LINE_HEX)
GRADE = {key: hex_to_rgb(value) for key, value in GRADE_HEX.items()}
WHITE = (255, 255, 255)

# JRAの枠の色（背景, 文字, 縁）。意味を変えないため、ブランドの色とは別に持つ。
WAKU = {
    1: (WHITE, NIGHT, MUTED),
    2: (NIGHT, WHITE, NIGHT),
    3: (GOAL, WHITE, GOAL),
    4: (hex_to_rgb("#1F5FD1"), WHITE, hex_to_rgb("#1F5FD1")),
    5: (hex_to_rgb("#F5C518"), NIGHT, hex_to_rgb("#F5C518")),
    6: (TURF, WHITE, TURF),
    7: (hex_to_rgb("#EE7D1F"), WHITE, hex_to_rgb("#EE7D1F")),
    8: (hex_to_rgb("#EC5A96"), WHITE, hex_to_rgb("#EC5A96")),
}

# 書体（backend/fonts に置くファイル名）。サイトと同じく、見出しも本文も Noto Sans JP のゴシック（Bold 700・Regular 400）、
# 数字は Barlow Semi Condensed。丸ゴシック（M PLUS Rounded 1c ExtraBold）は、ロゴ文字と写真の上の大きな見出しだけ
# （FONT_BRAND。2026-09-26 利用者の選択「ゴシックでそろえる」をサイト以外にも当てた）。
FONT_BRAND = "MPLUSRounded1c-ExtraBold.ttf"
FONT_DISPLAY = "NotoSansJP-Bold.ttf"
FONT_DISPLAY_BOLD = "NotoSansJP-Bold.ttf"
FONT_DISPLAY_BLACK = "NotoSansJP-Bold.ttf"
FONT_BODY = "NotoSansJP-Bold.ttf"
FONT_BODY_REGULAR = "NotoSansJP-Regular.ttf"
FONT_NUM = "BarlowSemiCondensed-Bold.ttf"
FONT_NUM_SEMI = "BarlowSemiCondensed-SemiBold.ttf"
