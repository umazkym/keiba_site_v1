// 大きいコース図（2026-12-24）。夜の紺のカードに、走る所を1色で描き、赤はゴールだけに使う。
// 真ん中に最後の直線の長さ、下に一周・高低差・幅の数字を置く。順位の言葉と200mごとの線は付けない（利用者の指定）。
// データは server-only（lib/course-maps.ts）。クライアント側の画面には、サーバーで描いた要素を props で渡す。
import type { CSSProperties, ReactNode } from 'react';
import {
    COURSE_MAP_BOX,
    COURSE_MAPS,
    type CourseFacts,
    type CourseLoopData,
    type CourseLoopKey,
    type CourseRouteData,
} from '@/lib/course-maps';
import { getSurfaceKey } from '@/lib/race-display';

type CourseMapProps = {
    venue: string;
    courseType: string | null | undefined;
    distance: number | null | undefined;
    headingAs?: 'h1' | 'h2' | 'p';
    // 見出しの中の2行目（コースのページの「枠順・脚質・騎手の傾向」）
    headingNote?: string;
    // 見出しの下（集計期間など）
    subline?: ReactNode;
    // split＝PC で左に見出しと数字、右に図
    layout?: 'stack' | 'split';
    // 図が無い条件（障害など）でも、見出しだけのカードを出す
    keepWithoutMap?: boolean;
    className?: string;
};

const TRACK_COLOR = { turf: '#1F7F49', dirt: '#9A6126' } as const;
const NIGHT = '#0E1440';
const TRACK_REST = '#353A5F';
const GOAL = '#D42A35';
const { width: BOX_W, height: BOX_H, stroke: TRACK_W } = COURSE_MAP_BOX;

type ResolvedCourse = {
    direction: string;
    color: string;
    loopKey: CourseLoopKey;
    loop: CourseLoopData;
    route: CourseRouteData | undefined;
    facts: { label: string | null; value: CourseFacts }[];
};

const resolveCourse = (
    venue: string,
    courseType: string | null | undefined,
    distance: number | null | undefined,
): ResolvedCourse | null => {
    const surface = getSurfaceKey(courseType);
    if (surface !== 'turf' && surface !== 'dirt') return null;
    const map = COURSE_MAPS[venue];
    const track = map?.[surface];
    if (!map || !track) return null;
    const route = distance ? track.routes[String(distance)] : undefined;
    const loopKey = route?.loop ?? (track.loops.both ? 'both' : 'only');
    const loop = track.loops[loopKey];
    if (!loop) return null;
    const single = track.facts[loopKey];
    const facts = single
        ? [{ label: null, value: single }]
        : [
              { label: '内', value: track.facts.inner },
              { label: '外', value: track.facts.outer },
          ].filter((item): item is { label: string; value: CourseFacts } => Boolean(item.value));
    if (facts.length === 0) return null;
    return { direction: map.direction, color: TRACK_COLOR[surface], loopKey, loop, route, facts };
};

export const hasCourseMap = (
    venue: string,
    courseType: string | null | undefined,
    distance: number | null | undefined,
) => resolveCourse(venue, courseType, distance) !== null;

const at = ([x, y]: readonly [number, number]): CSSProperties => ({
    left: `${(x / BOX_W) * 100}%`,
    top: `${(y / BOX_H) * 100}%`,
});

// 内と外で同じ値なら1つにまとめる
const collapse = (items: { label: string | null; text: string | null }[]) => {
    const present = items.filter((item): item is { label: string | null; text: string } => item.text !== null);
    if (present.length < 2) return present.map((item) => ({ ...item, label: null }));
    return new Set(present.map((item) => item.text)).size === 1 ? [{ label: null, text: present[0].text }] : present;
};

function DirectionIcon({ direction }: { direction: string }) {
    return (
        <svg viewBox="0 0 24 24" width={16} height={16} fill="none" stroke="currentColor" strokeWidth={2} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" className="shrink-0">
            <g transform={direction === '左' ? 'matrix(-1 0 0 1 24 0)' : undefined}>
                <path d="M21 12a9 9 0 1 1-9-9c2.52 0 4.93 1 6.74 2.74L21 8" />
                <path d="M21 3v5h-5" />
            </g>
        </svg>
    );
}

function CourseFigure({ course, label }: { course: ResolvedCourse; label: string }) {
    const { loop, route, color, facts } = course;
    // 新潟の芝1000mのような直線だけの条件は、輪を薄くして直線だけに色を付ける
    const straightOnly = route?.straight !== undefined;
    const partial = straightOnly || (route?.arc !== undefined && route.arc < 1);
    const arrow = route?.arrow ?? (straightOnly ? undefined : loop.arrow);
    const heroItems = straightOnly
        ? [{ label: null, text: String(route?.straight) }]
        : collapse(facts.map((item) => ({ label: item.label, text: String(item.value.straight) })));
    const tag = 'absolute -translate-x-1/2 -translate-y-1/2 whitespace-nowrap rounded px-1.5 text-[12px] font-bold leading-[20px]';

    return (
        <div className="relative w-full" style={{ containerType: 'inline-size' }}>
            <svg viewBox={`0 0 ${BOX_W} ${BOX_H}`} fill="none" strokeLinejoin="round" className="block h-auto w-full" role="img" aria-label={label}>
                {loop.ring.map((d) => (
                    <path key={d} d={d} stroke={partial ? TRACK_REST : color} strokeWidth={TRACK_W} />
                ))}
                {partial && !straightOnly && route?.arc !== undefined && (
                    <path
                        d={loop.ring[0]}
                        pathLength={1000}
                        strokeDasharray={`${route.arc * 1000} 1000`}
                        strokeDashoffset={route.arc * 1000 - 1000}
                        stroke={color}
                        strokeWidth={TRACK_W}
                    />
                )}
                {route?.chute && <path d={route.chute} stroke={color} strokeWidth={TRACK_W} />}
                {arrow && <path d={arrow} stroke="#FFFFFF" strokeWidth={1.6} strokeLinecap="round" />}
                <path d={loop.goal} stroke={NIGHT} strokeWidth={5.5} />
                <path d={loop.goal} stroke={GOAL} strokeWidth={3} />
                {route?.start && (
                    <>
                        <path d={route.start} stroke={NIGHT} strokeWidth={5.5} />
                        <path d={route.start} stroke="#FFFFFF" strokeWidth={3} />
                    </>
                )}
            </svg>
            <div className="absolute -translate-x-1/2 -translate-y-1/2 whitespace-nowrap text-center" style={at([loop.hero[0], loop.hero[1]])}>
                <p className="text-[12px] leading-[1.1] text-night-sub">{straightOnly ? '直線' : '最後の直線'}</p>
                {heroItems.map((item) => (
                    <p key={item.text} className="font-num font-bold leading-[0.95] text-white" style={{ fontSize: `${((loop.hero[2] / BOX_W) * 100).toFixed(2)}cqw`, marginTop: '0.12em' }}>
                        {item.label && <span className="mr-1 align-[0.12em] font-sans text-[12px] font-normal text-night-sub">{item.label}</span>}
                        {item.text}
                        <span className="ml-[0.06em] text-[0.5em]">m</span>
                    </p>
                ))}
            </div>
            <span className={`${tag} bg-goal text-white`} style={at(loop.goalAt)}>ゴール</span>
            {route?.startAt && <span className={`${tag} bg-white text-night`} style={at(route.startAt)}>スタート</span>}
        </div>
    );
}

export function CourseMap({
    venue,
    courseType,
    distance,
    headingAs: Heading = 'h2',
    headingNote,
    subline,
    layout = 'stack',
    keepWithoutMap = false,
    className = '',
}: CourseMapProps) {
    const course = resolveCourse(venue, courseType, distance);
    if (!course && !keepWithoutMap) return null;

    const surface = getSurfaceKey(courseType);
    const surfaceName = surface === 'turf' ? '芝' : surface === 'dirt' ? 'ダート' : surface === 'jump' ? '障害' : courseType ?? '';
    const loopName = course?.loopKey === 'inner' ? '・内回り' : course?.loopKey === 'outer' ? '・外回り' : '';
    const split = layout === 'split' && course !== null;

    const factItems = course
        ? [
              { label: '一周', values: collapse(course.facts.map((item) => ({ label: item.label, text: String(item.value.lap) }))) },
              { label: '高低差', values: collapse(course.facts.map((item) => ({ label: item.label, text: item.value.rise === null ? null : String(item.value.rise) }))) },
              { label: '幅', values: collapse(course.facts.map((item) => ({ label: item.label, text: item.value.width === null ? null : String(item.value.width) }))) },
          ].filter((item) => item.values.length > 0)
        : [];

    return (
        <section
            className={`bg-night text-white ${split ? 'md:grid md:grid-cols-[minmax(0,1fr)_minmax(0,520px)] md:grid-rows-[1fr_auto] md:gap-x-8' : ''} ${className}`}
        >
            <div className={`flex items-start justify-between gap-3 ${split ? 'md:flex-col md:justify-start' : ''}`}>
                <div className="min-w-0">
                    <Heading className="font-display font-bold leading-tight text-white">
                        <span className={`block text-[14px] ${split ? 'md:text-[16px]' : ''}`}>{venue}競馬場</span>
                        <span className="block whitespace-nowrap">
                            <span className={`text-[20px] ${split ? 'md:text-[24px]' : ''}`}>{surfaceName}</span>
                            {distance ? (
                                <>
                                    <span className={`ml-1 font-num text-[32px] leading-none ${split ? 'md:text-[56px]' : ''}`}>{distance}</span>
                                    <span className={`ml-0.5 text-[16px] ${split ? 'md:text-[24px]' : ''}`}>m</span>
                                </>
                            ) : null}
                        </span>
                        {headingNote && <span className={`mt-1 block text-[14px] ${split ? 'md:text-[18px]' : ''}`}>{headingNote}</span>}
                    </Heading>
                    {subline && <div className="mt-1 text-[12px] leading-snug text-night-sub">{subline}</div>}
                </div>
                {course && (
                    <p className="flex shrink-0 items-center gap-1 whitespace-nowrap pt-0.5 text-[14px]">
                        <DirectionIcon direction={course.direction} />
                        {course.direction}回り{loopName}
                    </p>
                )}
            </div>
            {course && (
                <div className={`mx-auto mt-2 w-full max-w-[520px] ${split ? 'md:col-start-2 md:row-span-2 md:row-start-1 md:mt-0 md:self-center' : ''}`}>
                    <CourseFigure course={course} label={`${venue}競馬場 ${surfaceName}${distance ? `${distance}m` : ''}のコース図`} />
                </div>
            )}
            {factItems.length > 0 && (
                <dl className={`mt-2 flex gap-x-6 border-t border-night-line pt-3 ${split ? 'md:col-start-1 md:row-start-2 md:mt-6 md:gap-x-8' : ''}`}>
                    {factItems.map((item) => (
                        <div key={item.label} className="min-w-0">
                            <dt className="text-[12px] leading-tight text-night-sub">{item.label}</dt>
                            {item.values.map((value) => (
                                <dd key={value.text} className="whitespace-nowrap font-num text-[16px] font-bold leading-tight">
                                    {value.label && <span className="mr-1 font-sans text-[12px] font-normal text-night-sub">{value.label}</span>}
                                    {value.text}
                                    <span className="ml-0.5 text-[12px]">m</span>
                                </dd>
                            ))}
                        </div>
                    ))}
                </dl>
            )}
        </section>
    );
}
