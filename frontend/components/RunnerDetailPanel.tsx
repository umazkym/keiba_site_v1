'use client';

// 出走表の行を開いた中身。通算・このコース・騎手・今回の相手との対戦を、同じ形の行で並べる。
// 数字は過去の結果だけを出す。AI の印の当たり外れは出さない（2026-12-20 利用者の決定）。
import Link from 'next/link';
import { useCallback, useEffect, useState, type ReactNode } from 'react';
import { scrollToRaceSection } from '@/hooks/useRaceSectionNavigation';
import { loadDefaultMatchups } from '@/lib/matchup-client';
import { loadRaceFeatures } from '@/lib/race-features-client';
import { getSurfaceLabel } from '@/lib/race-display';
import { getCourseDataPath } from '@/lib/race-url';
import type { HorsePrediction, MatchupData, RaceDataFeatures, RacePrediction, RateSummary } from '@/lib/types';

type LoadState<T> = { status: 'loading' } | { status: 'error' } | { status: 'ready'; data: T };

const useLoad = <T,>(load: (() => Promise<T>) | null) => {
    const [state, setState] = useState<LoadState<T>>({ status: 'loading' });
    const [attempt, setAttempt] = useState(0);

    useEffect(() => {
        if (!load) return undefined;
        let isActive = true;
        load().then(
            (data) => { if (isActive) setState({ status: 'ready', data }); },
            () => { if (isActive) setState({ status: 'error' }); },
        );
        return () => { isActive = false; };
    }, [load, attempt]);

    const retry = useCallback(() => {
        setState({ status: 'loading' });
        setAttempt((current) => current + 1);
    }, []);

    return [state, retry] as const;
};

const Num = ({ children }: { children: ReactNode }) => (
    <span className="font-num font-semibold tabular-nums">{children}</span>
);

const Placeholder = () => (
    <span className="block h-[7px] w-full rounded-full bg-slate-200 motion-safe:animate-pulse" role="status" aria-label="読み込み中" />
);

const RecordBar = ({ summary }: { summary: RateSummary | null | undefined }) => {
    if (!summary || summary.sample_size < 1) return <span className="text-[12px] text-slate-500">記録なし</span>;
    const { sample_size: starts, wins, places } = summary;
    const width = (count: number) => `${Math.min(100, Math.max(0, (count / starts) * 100))}%`;
    return (
        <span className="flex min-w-0 flex-col gap-[3px]">
            <span className="flex h-[7px] overflow-hidden rounded-full bg-white shadow-[inset_0_0_0_1px_#CDD2E2]" aria-hidden="true">
                <span className="h-full bg-navy" style={{ width: width(wins) }} />
                <span className="h-full bg-brand-300" style={{ width: width(places - wins) }} />
            </span>
            <span className="whitespace-nowrap text-[12px] leading-tight text-slate-700">
                <Num>{starts}</Num>走 <Num>{wins}</Num>勝・3着内<Num>{places}</Num>
            </span>
        </span>
    );
};

const ROW_CLASS = 'flex min-h-10 items-center gap-2.5 border-t border-slate-300 py-1 text-[13px] text-slate-900';

const DetailRow = ({
    label,
    note,
    href,
    onClick,
    children,
}: {
    label: string;
    note?: string;
    href?: string | null;
    onClick?: () => void;
    children: ReactNode;
}) => {
    const isLinked = Boolean(href || onClick);
    const content = (
        <>
            <span className={`w-[96px] shrink-0 break-words font-bold leading-[1.3] ${isLinked ? 'text-brand-700' : ''}`}>
                {label}
                {note && <small className="block text-[11px] font-normal leading-[1.3] text-slate-500">{note}</small>}
            </span>
            <span className="min-w-0 flex-1">{children}</span>
        </>
    );
    if (href) return <Link href={href} prefetch={false} className={ROW_CLASS}>{content}</Link>;
    if (onClick) return <button type="button" onClick={onClick} className={`${ROW_CLASS} w-full text-left`}>{content}</button>;
    return <div className={ROW_CLASS}>{content}</div>;
};

const RetryNote = ({ text, onRetry }: { text: string; onRetry: () => void }) => (
    <span className="flex flex-wrap items-center gap-x-2 text-[12px] text-slate-600">
        {text}
        <button type="button" onClick={onRetry} className="min-h-8 font-bold text-brand-700">もう一度</button>
    </span>
);

const getRecordAgainstField = (data: MatchupData, horseId: string, predictions: HorsePrediction[]) => {
    let wins = 0;
    let losses = 0;
    for (const rival of predictions) {
        if (rival.horse_id === horseId) continue;
        const record = data.matchup_data[`${horseId}_vs_${rival.horse_id}`];
        if (!record) continue;
        wins += record.win;
        losses += record.loss;
    }
    return { wins, losses };
};

// コースの記録が1件も無いレースでは、コースのページも無い（404）ことがあるためリンクにしない
const hasCourseRecord = (data: RaceDataFeatures) => data.runners.some(
    (runner) => runner.horse_condition.sample_size > 0 || runner.jockey_condition.sample_size > 0,
);

const MatchupRow = ({ race, horseId }: { race: RacePrediction; horseId: string }) => {
    const load = useCallback(() => loadDefaultMatchups(race.id, race.race_date), [race.id, race.race_date]);
    const [state, retry] = useLoad<MatchupData>(load);

    if (state.status === 'error') {
        return (
            <DetailRow label="今回の相手と">
                <RetryNote text="対戦を読み込めませんでした。" onRetry={retry} />
            </DetailRow>
        );
    }
    const record = state.status === 'ready' ? getRecordAgainstField(state.data, horseId, race.predictions) : null;
    return (
        <DetailRow
            label="今回の相手と"
            note={`${race.race_date.slice(0, 4)}年の対戦`}
            onClick={() => scrollToRaceSection(['race-matchup-section'])}
        >
            {!record ? <Placeholder /> : (
                <span className="text-[12px] text-slate-700">
                    {record.wins + record.losses > 0
                        ? <><Num>{record.wins}</Num>勝<Num>{record.losses}</Num>敗</>
                        : '対戦なし'}
                </span>
            )}
        </DetailRow>
    );
};

export const RunnerDetailPanel = ({
    race,
    prediction,
    showMatchup,
}: {
    race: RacePrediction;
    prediction: HorsePrediction;
    showMatchup: boolean;
}) => {
    const load = useCallback(() => loadRaceFeatures(race.id), [race.id]);
    const [state, retry] = useLoad<RaceDataFeatures>(load);

    const features = state.status === 'ready' ? state.data : null;
    const runner = features?.runners.find((item) => item.horse_id === prediction.horse_id) ?? null;
    const jockeyName = runner?.jockey_name || prediction.jockey_name || null;
    const jockeyHref = runner?.jockey_id && runner.jockey_detail_page_indexable
        ? `/jockeys/data/${encodeURIComponent(runner.jockey_id)}`
        : null;
    const courseLabel = race.course_type && race.distance
        ? `${race.venue_name} ${getSurfaceLabel(race.course_type)}${race.distance}m`
        : 'このコース';
    const courseHref = features && hasCourseRecord(features)
        ? getCourseDataPath(race.venue_name, race.course_type, race.distance)
        : null;
    const renderRecord = (summary: RateSummary | undefined) => (features ? <RecordBar summary={summary} /> : <Placeholder />);

    return (
        <div className="runner-detail px-3 pb-1.5 md:grid md:grid-cols-2 md:gap-x-8 md:px-5 md:pb-3">
            {state.status === 'error' ? (
                <div className={ROW_CLASS}>
                    <RetryNote text="成績を読み込めませんでした。" onRetry={retry} />
                </div>
            ) : (
                <>
                    <DetailRow label="この馬" note="通算">{renderRecord(runner?.horse_overall)}</DetailRow>
                    <DetailRow label={courseLabel} note="この馬" href={courseHref}>{renderRecord(runner?.horse_condition)}</DetailRow>
                    {(jockeyName || !features) && (
                        <DetailRow label={jockeyName ? `${jockeyName}騎手` : '騎手'} note="同じコース" href={jockeyHref}>
                            {renderRecord(runner?.jockey_condition)}
                        </DetailRow>
                    )}
                </>
            )}
            {showMatchup && <MatchupRow race={race} horseId={prediction.horse_id} />}
        </div>
    );
};
