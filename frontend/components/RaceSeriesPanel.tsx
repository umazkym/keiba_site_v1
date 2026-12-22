import Link from 'next/link';
import { LineIcon } from '@/components/LineIcon';
import { HorseNumber } from '@/components/RaceParts';
import type { SeriesRace } from '@/lib/types';

const COURSE_PATTERN = /(芝|ダート|ダ|障害|障)?\s*(\d{3,4})/;

/** 会場やコースがいつもと違った年だけ、短く添える（例：阪神 芝1600m）。 */
function getDifferentCourse(race: SeriesRace, venue: string, course: string): string | null {
    const usual = course.match(COURSE_PATTERN)?.[2];
    const actual = race.course_label.match(COURSE_PATTERN)?.[2];
    if (race.venue_name === venue && (!usual || !actual || usual === actual)) return null;
    return `${race.venue_name} ${race.course_label}`.trim();
}

function WinnerRow({ race, differentCourse }: { race: SeriesRace; differentCourse: string | null }) {
    return (
        <>
            <span className="w-10 shrink-0 font-num text-[13px] max-[359px]:w-8 font-semibold tabular-nums text-slate-500">
                {race.race_date.slice(0, 4)}
            </span>
            {race.winner_number ? (
                <HorseNumber number={race.winner_number} waku={race.winner_waku} size={24} />
            ) : null}
            <span className="min-w-0 flex-1">
                <span className="block truncate text-[14.5px] font-bold leading-snug text-slate-900 max-[359px]:text-[13px]">{race.winner_name}</span>
                {differentCourse ? (
                    <span className="block text-[12px] leading-snug text-slate-500">{differentCourse}</span>
                ) : null}
            </span>
            {race.winner_jockey ? (
                <span className="max-w-[7em] shrink-0 truncate text-[13px] text-slate-600 max-[359px]:text-[12px]">{race.winner_jockey}</span>
            ) : null}
        </>
    );
}

const ROW_CLASS = 'flex min-h-11 items-center gap-2.5 py-1.5 max-[359px]:gap-1.5';

/** 重賞のまとめページの「これまでの勝ち馬」。1年1行で、横には動かさない。 */
export function RaceSeriesPanel({ winners, venue, course }: { winners: SeriesRace[]; venue: string; course: string }) {
    if (winners.length === 0) return null;
    const hasLink = winners.some((race) => race.url);
    return (
        <section className="mt-4 rounded-[14px] bg-white p-4 ring-1 ring-inset ring-slate-200 sm:p-6">
            <h2 className="font-display text-[19px] font-bold leading-snug text-slate-900 sm:text-[21px]">これまでの勝ち馬</h2>
            <ul className="mt-2 divide-y divide-slate-200">
                {winners.map((race) => {
                    const row = <WinnerRow race={race} differentCourse={getDifferentCourse(race, venue, course)} />;
                    return (
                        <li key={race.race_id}>
                            {race.url ? (
                                <Link prefetch={false} href={race.url} className={`${ROW_CLASS} transition-colors duration-150 hover:bg-slate-50`}>
                                    {row}
                                    <LineIcon name="chevR" size={16} className="block shrink-0 text-slate-500" />
                                </Link>
                            ) : (
                                /* レースページを出していない期間は、リンクにしない。 */
                                <div className={ROW_CLASS}>
                                    {row}
                                    {hasLink ? <span className="w-4 shrink-0" aria-hidden="true" /> : null}
                                </div>
                            )}
                        </li>
                    );
                })}
            </ul>
        </section>
    );
}
