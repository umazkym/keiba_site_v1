#!/usr/bin/env python
# -*- coding: utf-8 -*-
"""
記事のグラフ（重賞・コース）を作るスクリプト
サイトと同じ見た目（brand_chart_style.py）で日本語グラフを生成する。数値はこのファイルに書いた集計値で、記事の本文と同じ値を使う

/images/ はブラウザと Cloudflare が1日まで取り置く（frontend/next.config.mjs）。
公開したグラフの見た目や数値を変えるときは、ファイル名を変えて記事の参照も直す。
"""

import matplotlib.pyplot as plt
import numpy as np
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brand_chart_style import (  # noqa: E402
    BRAND,
    INK,
    LINE,
    apply_brand_chart_style,
    finish_axes,
    highlight_colors,
    label_bars,
    percent_axis,
)

# ==============================================================================
# 設定
# ==============================================================================

OUTPUT_DIR = Path(__file__).resolve().parents[3] / "frontend" / "public" / "images" / "articles"
OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
# スマホの記事の幅（約358px）まで縮めても字が約11pxで読める大きさ。
# 寸法（インチ）を大きくすると字が相対的に小さくなるので、広げない。出力は 1856×1248px。
FIGSIZE = (5.8, 3.9)
DPI = 320


def setup_matplotlib():
    """サイトと同じ見た目（書体・色・%表記）にする。書体は backend/fonts の M PLUS Rounded 1c。"""
    apply_brand_chart_style()
    plt.rcParams.update({
        'axes.titlesize': 14.5,
        'axes.titlepad': 14,
        'axes.labelsize': 12.5,
        'xtick.labelsize': 13,
        'ytick.labelsize': 12,
        'legend.fontsize': 12,
        'legend.handlelength': 1.2,
        'legend.handletextpad': 0.5,
        'legend.columnspacing': 1.4,
        'legend.borderaxespad': 0,
    })


def _save(fig, name):
    # 縁に余白を残す（記事では角丸の枠に入るので、題名が角に寄ると窮屈に見える）
    fig.tight_layout(pad=1.3)
    fig.savefig(OUTPUT_DIR / name, dpi=DPI)
    plt.close(fig)
    print(f"[OK] {name} created")


def _waku_rate_chart(title, rates, name):
    """枠番別の複勝率：最も高い枠だけインディゴ"""
    waku_labels = [str(i) for i in range(1, len(rates) + 1)]
    fig, ax = plt.subplots(figsize=FIGSIZE)
    bars = ax.bar(waku_labels, rates, color=highlight_colors(rates), width=0.66)
    label_bars(ax, bars, [f'{rate:.1f}%' for rate in rates])
    ax.set_xlabel('枠番')
    ax.set_ylim(0, 45)
    percent_axis(ax, fraction=False)
    finish_axes(ax, title)
    _save(fig, name)


def _axis_top(value):
    """縦軸の上の端：いちばん高い棒の上に、数字と凡例が入る高さ（5%きざみ）"""
    return int(np.ceil(value * 1.25 / 5) * 5)


def _percent_text(value):
    """本文と同じ四捨五入（31.25 → 31.3%）。書式だけに任せると 31.2% になる"""
    return f'{np.floor(value * 10 + 0.5 + 1e-6) / 10:.1f}%'


def _set_percent_ticks(ax, top):
    """縦軸の目盛りを5%か10%きざみにそろえる（2.5%きざみだと、丸めて「2・5・8」と出る）"""
    ax.set_ylim(0, top)
    ax.set_yticks(range(0, top + 1, 5 if top <= 25 else 10))


def _leg_type_chart(title, leg_labels, win_rates, fukusho_diff, name):
    """脚質別の勝率（インディゴ）と複勝率（インディゴ＋淡い灰の合計）"""
    fig, ax = plt.subplots(figsize=FIGSIZE)
    x = np.arange(len(leg_labels))
    bars1 = ax.bar(x, win_rates, 0.56, label='勝率', color=BRAND)
    bars2 = ax.bar(x, fukusho_diff, 0.56, bottom=win_rates, label='複勝率（勝率を含む）', color=LINE)
    label_bars(ax, bars1, [f'{rate:.1f}%' if rate > 0 else '' for rate in win_rates], inside=True)
    totals = [win + rest for win, rest in zip(win_rates, fukusho_diff)]
    for bar, win, total in zip(bars2, win_rates, totals):
        center = bar.get_x() + bar.get_width() / 2
        ax.annotate(_percent_text(total), (center, total), xytext=(0, 5),
                    textcoords='offset points', ha='center', va='bottom', fontsize=12.5, fontweight='bold', color=INK)
        if win <= 0:
            # 勝率0%は棒が無いので、灰の棒の足もとに書く
            ax.annotate('勝率 0%', (center, 0), xytext=(0, 6), textcoords='offset points',
                        ha='center', va='bottom', fontsize=12, fontweight='bold', color=INK)
    ax.set_xticks(x)
    ax.set_xticklabels(leg_labels)
    _set_percent_ticks(ax, _axis_top(max(totals)))
    percent_axis(ax, fraction=False)
    # 凡例の後ろに目盛りの線が通ると字が読みにくいので、白い地を敷く
    ax.legend(loc='upper right', frameon=True, facecolor='white', edgecolor='none', framealpha=1, borderpad=0.3)
    finish_axes(ax, title)
    _save(fig, name)


def _leg_type_single_chart(title, leg_labels, rates, name):
    """脚質別の率を1種類だけ（勝率か複勝率）：最も高い脚質だけインディゴ"""
    fig, ax = plt.subplots(figsize=FIGSIZE)
    bars = ax.bar(leg_labels, rates, color=highlight_colors(rates), width=0.56 if len(rates) > 2 else 0.36)
    label_bars(ax, bars, [_percent_text(rate) for rate in rates])
    _set_percent_ticks(ax, _axis_top(max(rates)))
    percent_axis(ax, fraction=False)
    finish_axes(ax, title)
    _save(fig, name)


LEG_LABELS = ['逃げ', '先行', '差し', '追込']

# コース分析の記事のグラフ。どれも記事の本文に書いてある値。
# 脚質は、4つとも勝率と複勝率がそろう記事だけ両方を描く（fukusho が None なら勝率だけ）。
COURSE_CHARTS = [
    {'key': 'fukushima_turf_1800m', 'label': '福島 芝1800m',
     'waku': [24.0, 22.8, 32.3, 25.9, 31.1, 23.6, 30.3, 20.1],
     'win': [12.4, 10.0, 3.7, 0.0], 'fukusho': [27.6, 23.3, 16.0, 9.7]},
    {'key': 'hanshin_turf_1600m', 'label': '阪神 芝1600m',
     'waku': [29.7, 28.5, 30.9, 24.6, 23.6, 32.4, 23.1, 21.0],
     'win': [7.8, 8.9, 6.9, 7.6], 'fukusho': [25.2, 24.1, 23.5, 19.0]},
    {'key': 'kokura_turf_1200m', 'label': '小倉 芝1200m',
     'waku': [24.1, 20.1, 24.4, 24.6, 24.4, 25.3, 27.8, 24.2],
     'win': [7.2, 7.1, 7.4, 2.3], 'fukusho': [20.8, 20.5, 17.4, 11.5]},
    {'key': 'kyoto_turf_1800m', 'label': '京都 芝1800m',
     'waku': [30.0, 27.3, 39.4, 32.2, 30.9, 25.6, 28.4, 32.2],
     'win': [8.9, 11.1, 4.6, 10.0], 'fukusho': [31.25, 28.4, 20.5, 22.2]},
    {'key': 'nakayama_dirt_1200m', 'label': '中山 ダート1200m',
     'waku': [21.7, 21.0, 22.8, 23.5, 23.4, 26.6, 27.9, 28.6],
     'win': [10.2, 8.1, 6.2, 4.4], 'fukusho': None},
    {'key': 'niigata_turf_1000m', 'label': '新潟 芝1000m',
     'waku': [7.0, 12.4, 10.5, 8.4, 19.8, 26.2, 23.7, 41.2],
     'win': [11.1, 3.4, 6.1, 2.9], 'fukusho': [24.8, 18.8, 15.2, 7.3]},
    {'key': 'sapporo_turf_2000m', 'label': '札幌 芝2000m',
     'waku': [31.0, 26.8, 30.3, 22.9, 23.9, 21.4, 28.6, 18.2],
     'win': [12.5, 12.2, 9.1, 3.8], 'fukusho': None},
    {'key': 'tokyo_dirt_1600m', 'label': '東京 ダート1600m',
     'waku': [20.7, 23.4, 21.8, 21.8, 26.4, 29.1, 26.6, 30.1],
     'win': [12.6, 8.4, 6.4, 3.0], 'fukusho': None},
    # 東京芝2400mは、本文にあるのが逃げと追込の複勝率だけ
    {'key': 'tokyo_turf_2400m', 'label': '東京 芝2400m',
     'waku': [25.9, 22.9, 31.9, 25.6, 30.5, 26.4, 25.0, 32.6],
     'front_and_closer_fukusho': [18.2, 29.9]},
]


def create_course_charts():
    """コース分析の記事：枠番別の複勝率と、脚質別の勝率・複勝率"""
    for chart in COURSE_CHARTS:
        key, label = chart['key'], chart['label']
        _waku_rate_chart(f'{label} 枠番別の複勝率', chart['waku'], f'course_{key}_waku_place_rate.png')
        leg_name = f'course_{key}_leg_type_bar.png'
        if 'front_and_closer_fukusho' in chart:
            _leg_type_single_chart(f'{label} 逃げと追込の複勝率', ['逃げ', '追込'], chart['front_and_closer_fukusho'], leg_name)
        elif chart['fukusho'] is None:
            _leg_type_single_chart(f'{label} 脚質別の勝率', LEG_LABELS, chart['win'], leg_name)
        else:
            rest = [total - win for win, total in zip(chart['win'], chart['fukusho'])]
            _leg_type_chart(f'{label} 脚質別の勝率・複勝率', LEG_LABELS, chart['win'], rest, leg_name)


def create_artemis_waku_rate():
    """アルテミスS：枠番別複勝率"""
    _waku_rate_chart('東京 芝1600m 枠番別の複勝率', [29.7, 35.8, 28.3, 33.2, 31.4, 26.9, 32.5, 30.1],
                     'artemis_tokyo_turf_1600m_waku_rate_v2.png')


def create_artemis_leg_type():
    """アルテミスS：脚質別成績"""
    _leg_type_chart('東京 芝1600m 脚質別の勝率・複勝率', ['先行', '逃げ', '追込', '差し'],
                    [21.4, 16.8, 12.5, 8.7], [17.2, 18.4, 15.6, 15.6], 'artemis_tokyo_turf_1600m_leg_type_v2.png')


def create_chrysanthemum_waku_rate():
    """菊花賞：枠番別複勝率"""
    _waku_rate_chart('京都 芝3000m 枠番別の複勝率', [29.4, 31.8, 33.2, 35.7, 38.1, 39.3, 40.5, 42.1],
                     'chrysanthemum_kyoto_turf_3000m_waku_rate_v2.png')


def create_chrysanthemum_leg_type():
    """菊花賞：脚質別成績（稍重馬場時）"""
    _leg_type_chart('京都 芝3000m 脚質別の勝率・複勝率（稍重）', ['追込', '差し', '先行', '逃げ'],
                    [18.3, 15.7, 12.4, 8.9], [25.9, 24.4, 23.2, 19.4], 'chrysanthemum_kyoto_turf_3000m_leg_type_v2.png')


def create_chrysanthemum_comparison():
    """菊花賞：内枠・中枠・外枠の比較"""
    labels = ['内枠（1〜4）', '中枠（5）', '外枠（6〜8）']
    rates = [32.3, 38.1, 40.6]
    fig, ax = plt.subplots(figsize=FIGSIZE)
    bars = ax.bar(labels, rates, color=highlight_colors(rates), width=0.5)
    label_bars(ax, bars, [f'{rate:.1f}%' for rate in rates])
    ax.set_ylim(0, 45)
    percent_axis(ax, fraction=False)
    finish_axes(ax, '京都 芝3000m 内枠・中枠・外枠の複勝率')
    _save(fig, 'chrysanthemum_kyoto_turf_3000m_comparison_v2.png')


def main():
    """メイン処理"""
    print("=" * 80)
    print("記事のグラフ生成スクリプト")
    print("=" * 80)
    print(f"\n出力ディレクトリ: {OUTPUT_DIR}\n")

    # matplotlib設定
    setup_matplotlib()

    try:
        print("[アルテミスS] グラフ生成中...")
        create_artemis_waku_rate()
        create_artemis_leg_type()

        print("\n[菊花賞] グラフ生成中...")
        create_chrysanthemum_waku_rate()
        create_chrysanthemum_leg_type()
        create_chrysanthemum_comparison()

        print("\n[コース分析] グラフ生成中...")
        create_course_charts()

        print("\n" + "=" * 80)
        print("[SUCCESS] すべてのグラフを生成しました")
        print("=" * 80)

    except Exception as e:
        print(f"\n[ERROR] エラーが発生しました: {e}")
        import traceback
        traceback.print_exc()

if __name__ == '__main__':
    main()
