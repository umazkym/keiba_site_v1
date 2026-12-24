import Link from 'next/link';
import { DataPageHead } from '@/components/DataPageHead';
import { CourseGlyph } from '@/components/CourseGlyph';
import { LineIcon } from '@/components/LineIcon';
import { COURSE_MAPS } from '@/lib/course-maps';
import {
    getVenueSortIndex,
    isCentralVenue,
    normalizeCourseItem,
    type CourseSurface,
    type NormalizedCourseItem,
} from '@/lib/data-directory';
import type { DataEntityDirectory } from '@/lib/types';

const SURFACE_ORDER: CourseSurface[] = ['turf', 'dirt', 'obstacle', 'other'];

const SURFACE_STYLES: Record<CourseSurface, { label: string; text: string; link: string }> = {
    turf: { label: '芝', text: 'text-turf', link: 'hover:border-turf' },
    dirt: { label: 'ダート', text: 'text-dirt', link: 'hover:border-dirt' },
    obstacle: { label: '障害', text: 'text-slate-500', link: 'hover:border-slate-500' },
    other: { label: 'その他', text: 'text-slate-700', link: 'hover:border-slate-500' },
};

// 直線の棒の目盛りは24場で同じ（0〜700m）。場どうしの長さをそのまま見比べられるようにする
const STRAIGHT_SCALE = 700;

interface VenueCourseGroup {
    venueName: string;
    venueSlug: string;
    isCentral: boolean;
    itemsBySurface: Map<CourseSurface, NormalizedCourseItem[]>;
}

function buildVenueGroups(directory: DataEntityDirectory): VenueCourseGroup[] {
    const venueMap = new Map<string, VenueCourseGroup>();
    directory.items.map(normalizeCourseItem).forEach((item) => {
        const existing = venueMap.get(item.venueSlug);
        const group = existing ?? {
            venueName: item.venueName,
            venueSlug: item.venueSlug,
            isCentral: isCentralVenue(item.venueSlug),
            itemsBySurface: new Map<CourseSurface, NormalizedCourseItem[]>(),
        };
        const surfaceItems = group.itemsBySurface.get(item.surface) ?? [];
        if (!surfaceItems.some((course) => course.url === item.url)) {
            surfaceItems.push(item);
        }
        group.itemsBySurface.set(item.surface, surfaceItems);
        venueMap.set(item.venueSlug, group);
    });

    return Array.from(venueMap.values())
        .map((group) => {
            group.itemsBySurface.forEach((items) => {
                items.sort((a, b) => (
                    (a.distance ?? Number.MAX_SAFE_INTEGER)
                    - (b.distance ?? Number.MAX_SAFE_INTEGER)
                ));
            });
            return group;
        })
        .sort((a, b) => (
            getVenueSortIndex(a.venueSlug) - getVenueSortIndex(b.venueSlug)
            || a.venueName.localeCompare(b.venueName, 'ja')
        ));
}

interface StraightRow {
    key: string;
    label: string;
    meters: number;
    surface: 'turf' | 'dirt';
}

/** 最後の直線の長さ（m）。内回りと外回りで長さが違う場は2行に分ける */
function getStraightRows(venueName: string): StraightRow[] {
    const map = COURSE_MAPS[venueName];
    if (!map) return [];
    return (['turf', 'dirt'] as const).flatMap((surface) => {
        const facts = map[surface]?.facts;
        if (!facts) return [];
        const label = SURFACE_STYLES[surface].label;
        const { only, inner, outer } = facts;
        if (inner && outer && inner.straight !== outer.straight) {
            return [
                { key: `${surface}-inner`, label: `${label} 内`, meters: inner.straight, surface },
                { key: `${surface}-outer`, label: `${label} 外`, meters: outer.straight, surface },
            ];
        }
        const single = only ?? inner ?? outer;
        return single ? [{ key: surface, label, meters: single.straight, surface }] : [];
    });
}

function VenueRow({ group }: { group: VenueCourseGroup }) {
    const direction = COURSE_MAPS[group.venueName]?.direction;
    const straights = getStraightRows(group.venueName);
    return (
        <details id={`venue-${group.venueSlug}`} className="group scroll-mt-24 border-b border-slate-200 last:border-b-0">
            <summary className="flex min-h-[72px] cursor-pointer list-none items-center gap-3 px-3 py-2 transition-colors duration-150 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-600 sm:gap-4 sm:px-4 [&::-webkit-details-marker]:hidden">
                <CourseGlyph venue={group.venueName} width={64} />
                <span className="w-14 shrink-0">
                    <h3 className="whitespace-nowrap font-display text-[16px] font-bold leading-snug text-slate-900">{group.venueName}</h3>
                    {direction && <span className="block whitespace-nowrap text-[12px] leading-snug text-slate-500">{direction}回り</span>}
                </span>
                <span className="min-w-0 flex-1 space-y-1">
                    {straights.map((row) => (
                        <span key={row.key} className="flex items-center gap-2 text-[12px] leading-none">
                            <span className={`w-12 shrink-0 whitespace-nowrap font-bold ${SURFACE_STYLES[row.surface].text}`}>{row.label}</span>
                            <span className="h-2 min-w-0 flex-1 overflow-hidden rounded-sm bg-slate-100" aria-hidden="true">
                                <span
                                    className={`block h-full rounded-sm ${row.surface === 'turf' ? 'bg-turf' : 'bg-dirt'}`}
                                    style={{ width: `${Math.min(100, (row.meters / STRAIGHT_SCALE) * 100).toFixed(1)}%` }}
                                />
                            </span>
                            <span className="w-9 shrink-0 text-right font-num text-[14px] font-semibold tabular-nums text-slate-900">{row.meters}</span>
                        </span>
                    ))}
                </span>
                <LineIcon name="chevD" size={16} className="shrink-0 text-slate-500 transition-transform duration-150 group-open:rotate-180" />
            </summary>
            <div className="space-y-3 px-3 pb-4 pt-1 sm:px-4">
                {SURFACE_ORDER.map((surface) => {
                    const items = group.itemsBySurface.get(surface) ?? [];
                    if (items.length === 0) return null;
                    const style = SURFACE_STYLES[surface];
                    return (
                        <div key={surface}>
                            <h4 className={`text-[14px] font-bold leading-snug ${style.text}`}>{style.label}</h4>
                            <div className="mt-1 grid grid-cols-3 gap-2 sm:grid-cols-5">
                                {items.map((course) => (
                                    <Link
                                        key={course.url}
                                        href={course.url}
                                        prefetch={false}
                                        className={`flex min-h-10 flex-col items-center justify-center rounded-lg border border-slate-200 bg-white px-2 py-1 transition-colors duration-150 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-600 ${style.link}`}
                                    >
                                        <span className="whitespace-nowrap font-num text-[14px] font-semibold leading-snug tabular-nums text-slate-900">
                                            {course.distance == null ? course.name : `${course.distance}m`}
                                        </span>
                                        {course.sampleSize > 0 && (
                                            <span className="whitespace-nowrap font-num text-[12px] leading-snug tabular-nums text-slate-500">
                                                {course.sampleSize.toLocaleString('ja-JP')}走
                                            </span>
                                        )}
                                    </Link>
                                ))}
                            </div>
                        </div>
                    );
                })}
            </div>
        </details>
    );
}

function VenueColumn({ title, groups, className }: { title: string; groups: VenueCourseGroup[]; className: string }) {
    if (groups.length === 0) return null;
    return (
        <section className={className}>
            {/* スマホは上の切り替えが見出しの代わりになる */}
            <h2 className="sr-only font-display text-[20px] font-bold leading-snug text-slate-900 lg:not-sr-only lg:mb-3">{title}</h2>
            <div className="overflow-hidden rounded-xl border border-slate-200 bg-white">
                {groups.map((group) => (
                    <VenueRow key={group.venueSlug} group={group} />
                ))}
            </div>
        </section>
    );
}

export function CourseDirectoryView({ directory }: { directory: DataEntityDirectory }) {
    const groups = buildVenueGroups(directory);
    const centralGroups = groups.filter((group) => group.isCentral);
    const localGroups = groups.filter((group) => !group.isCentral);

    return (
        <main id="top" className="site-shell-wide pb-12 pt-3">
            <DataPageHead
                icon="pin"
                title="競馬場とコース"
                description="競馬場を選ぶと、距離ごとの成績を見られます。数字は最後の直線の長さ（m）です。"
            />

            {groups.length === 0 ? (
                <section className="mt-4 rounded-xl border border-slate-200 bg-white p-3 sm:p-6">
                    <h2 className="font-bold text-slate-900">コースデータを取得できませんでした</h2>
                    <p className="mt-2 text-sm leading-relaxed text-slate-600">
                        時間を置いて再度お試しください。
                    </p>
                </section>
            ) : (
                // スマホは中央と地方を切り替え、PC は左右に並べる。スクリプトなしで動く（選んだ方だけ出す）
                <div className="relative mt-4 lg:grid lg:grid-cols-2 lg:items-start lg:gap-8">
                    <input type="radio" name="venue-area" id="venue-area-central" defaultChecked className="peer/central sr-only lg:hidden" />
                    <input type="radio" name="venue-area" id="venue-area-local" className="peer/local sr-only lg:hidden" />
                    <div className="mb-3 flex rounded-md bg-slate-100 p-1 ring-1 ring-inset ring-slate-200 text-[12px] font-bold text-slate-500 peer-checked/central:[&>label:first-child]:bg-white peer-checked/central:[&>label:first-child]:text-navy peer-checked/local:[&>label:last-child]:bg-white peer-checked/local:[&>label:last-child]:text-navy peer-focus-visible/central:[&>label:first-child]:ring-2 peer-focus-visible/local:[&>label:last-child]:ring-2 lg:hidden">
                        <label htmlFor="venue-area-central" className="flex h-6 flex-1 cursor-pointer items-center justify-center rounded-md ring-brand-600">
                            中央{centralGroups.length}場
                        </label>
                        <label htmlFor="venue-area-local" className="flex h-6 flex-1 cursor-pointer items-center justify-center rounded-md ring-brand-600">
                            地方{localGroups.length}場
                        </label>
                    </div>
                    <VenueColumn title="中央競馬" groups={centralGroups} className="hidden peer-checked/central:block lg:block" />
                    <VenueColumn title="地方競馬" groups={localGroups} className="hidden peer-checked/local:block lg:block" />
                </div>
            )}
        </main>
    );
}
