// 記事の一覧の絵（lib/article-thumbs.ts で決める）。
//   コースの記事・重賞の記事 … 競馬場のコースの形（今回の芝／ダートだけ濃い）
//   騎手の記事 … 名前
//   どちらでもない記事 … 写真・記事ごとのアイキャッチ
// コースの形（CourseGlyph）が server-only なので、この部品もサーバーコンポーネントからだけ使う。
import type { CSSProperties } from 'react';
import { CourseGlyph } from '@/components/CourseGlyph';
import type { ArticleThumb as ArticleThumbData } from '@/lib/article-visual';

type ArticleThumbProps = {
    thumb: ArticleThumbData;
    // 画像の表示幅の目安（srcSet の sizes）
    sizes: string;
    className?: string;
};

export function ArticleThumb({ thumb, sizes, className = '' }: ArticleThumbProps) {
    if (thumb.kind === 'course') {
        // 障害と、会場だけが分かる記事は、芝もダートも同じ濃さで描いて中立の面に置く
        const surface = thumb.courseType === '芝' || thumb.courseType === 'ダート' ? thumb.courseType : null;
        const fill = surface === '芝' ? 'bg-turf-soft' : surface === 'ダート' ? 'bg-dirt-soft' : 'bg-slate-100';
        return (
            <span className={`relative block overflow-hidden ${fill} ${className}`} aria-hidden="true">
                <span className="absolute inset-x-[12%] inset-y-[13%]">
                    <CourseGlyph venue={thumb.venue} activeCourseType={surface} className="block h-full w-full" />
                </span>
            </span>
        );
    }
    if (thumb.kind === 'jockey') {
        return (
            <span
                className={`article-name-card overflow-hidden bg-[#DFE2F4] ${className}`}
                style={{ '--n': Math.max(thumb.name.length, 3) } as CSSProperties}
                aria-hidden="true"
            >
                <span>{thumb.name}</span>
            </span>
        );
    }
    return (
        <span className={`block overflow-hidden bg-slate-100 ${className}`}>
            {/* eslint-disable-next-line @next/next/no-img-element -- 事前に書き出した画像を直接配信し、サーバーの画像最適化を使わない */}
            <img
                src={thumb.src}
                srcSet={thumb.kind === 'photo' ? thumb.srcSet : undefined}
                sizes={thumb.kind === 'photo' ? sizes : undefined}
                alt=""
                loading="lazy"
                decoding="async"
                className="h-full w-full object-cover"
                style={thumb.kind === 'photo' && thumb.position ? { objectPosition: thumb.position } : undefined}
            />
        </span>
    );
}
