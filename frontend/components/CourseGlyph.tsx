// 小さいコース図（走路を1本の線で描く。芝＝緑、ダート＝茶、赤い点はゴール）。
// コースのデータは server-only のため、サーバーコンポーネントからだけ使う。
// クライアント側で表示したいときは、サーバーで描いた要素を props（ReactNode）で渡す。
// 大きい図（最後の直線・スタートとゴールの札つき）は CourseMap を使う。
import { COURSE_GLYPHS, type CourseGlyphRing } from '@/lib/course-maps';
import { getSurfaceKey } from '@/lib/race-display';

type CourseGlyphProps = {
    venue: string;
    width?: number;
    // 今回のレースのコース（芝／ダート）だけに色を付ける。null なら両方に付ける
    activeCourseType?: string | null;
    // 選ばれていない会場など、全体を灰色で描く
    muted?: boolean;
    // 夜の紺の面に置くとき。走らない方の線とゴールの縁を、夜の面の色にする
    night?: boolean;
    className?: string;
    title?: string;
};

const TURF = '#1F7F49';
const DIRT = '#9A6126';
const LINE = '#E2E5EF';
const NIGHT = '#0E1440';
const NIGHT_LINE = '#353A5F';
const GOAL = '#D42A35';
const STROKE = 7;
const PAD = 5;

export function CourseGlyph({ venue, width = 120, activeCourseType = null, muted = false, night = false, className, title }: CourseGlyphProps) {
    const shape = COURSE_GLYPHS[venue];
    if (!shape) return null;
    const active = getSurfaceKey(activeCourseType);
    const surfaces: { ring: CourseGlyphRing | undefined; on: boolean; color: string }[] = [
        { ring: shape.turf, on: active !== 'dirt', color: TURF },
        { ring: shape.dirt, on: active !== 'turf' && active !== 'jump', color: DIRT },
    ];
    // 今回走らない方を先に描き、走る方の線とゴールを上に重ねる
    const rings = surfaces.filter((item) => item.ring).sort((a, b) => Number(a.on) - Number(b.on));
    const goalOwner = [...rings].reverse().find((item) => item.on)?.ring;
    const goal = (active === 'dirt' ? shape.dirt : shape.turf ?? shape.dirt)?.goal ?? goalOwner?.goal;
    const boxWidth = 100 + PAD * 2;
    const boxHeight = shape.h + PAD * 2;
    return (
        <svg
            width={width}
            height={Math.round((width * boxHeight) / boxWidth)}
            viewBox={`${-PAD} ${-PAD} ${boxWidth} ${Number(boxHeight.toFixed(1))}`}
            className={className ?? 'block shrink-0'}
            role={title ? 'img' : undefined}
            aria-hidden={title ? undefined : true}
            aria-label={title}
            focusable="false"
        >
            {rings.map(({ ring, on, color }) => ring && (
                <path key={color} d={ring.d} fill="none" stroke={muted || !on ? (night ? NIGHT_LINE : LINE) : color} strokeWidth={STROKE} strokeLinejoin="round" />
            ))}
            {goal && !muted && <circle cx={goal[0]} cy={goal[1]} r={STROKE * 0.86} fill={GOAL} stroke={night ? NIGHT : '#FFFFFF'} strokeWidth={2} />}
        </svg>
    );
}
