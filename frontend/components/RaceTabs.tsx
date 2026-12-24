'use client';
import { useState, useEffect, useCallback, useMemo, memo, useRef, type CSSProperties, type ReactNode } from 'react';
import { useParams } from 'next/navigation';
import dynamic from 'next/dynamic';
import Link from 'next/link';
import { PredictionTable } from '@/components/PredictionTable';
import { VenueRaces, RaceDayPrediction, type RacePrediction } from '@/lib/types';
import { RaceSelector, type RaceSelectorLink } from './RaceSelector';
import { RacePageJumpNav } from './RacePageJumpNav';
import { LineIcon, type LineIconName } from './LineIcon';
import { HorseNumber } from './RaceParts';
import { AffiliateSlot } from './AffiliateSlot';
import { RaceEngagedAd } from './RaceEngagedAd';
import { useRewardedAd, type RewardedAdContext } from '@/hooks/useRewardedAd';
import { useStickyStuck } from '@/hooks/useStickyStuck';
import {
    sendRaceNavigationEvent,
    sendRaceViewEvent,
    sendRewardGateEvent,
    replaceRaceHistoryPathWithoutPageView,
    suppressNextPageViewPath,
    type RaceNavigationMethod,
} from '@/lib/analytics';
import { LAST_RACE_STORAGE_KEY, StoredRaceView } from '@/lib/race-memory';
import { getRaceDetailPath } from '@/lib/race-url';
import { formatDate } from '@/lib/utils';
import { RACE_BREADCRUMB_CHANGE_EVENT } from '@/lib/race-breadcrumb-event';
import { getRaceTopObstructionHeight } from '@/hooks/useRaceSectionNavigation';
import { resolveWaku } from '@/lib/race-display';
import { StartPositionChart } from './StartPositionChart';

const MatchupTable = dynamic(
    () => import('./MatchupTable').then((module) => module.MatchupTable),
    {
        ssr: false,
        loading: () => <div className="race-panel min-h-[260px] bg-slate-50" aria-busy="true" aria-label="対戦成績を読み込み中" />,
    },
);

const StableMatchupTable = ({ race }: { race: RacePrediction }) => {
    const runnerCount = race.predictions.length;
    // スマホは全頭×全頭の表（MatchupTable の MobileMatrixView）で、画面の幅に合わせたほぼ正方形。見出し約40px ＋ 表。
    // 実際の高さより大きく予約すると、表の下に空きが残るため、少し小さめに取る（2026-09-26）
    const desktopClassName = runnerCount >= 16
        ? 'md:min-h-[760px]'
        : runnerCount >= 10
            ? 'md:min-h-[560px]'
            : 'md:min-h-[420px]';

    return (
        <div
            className={`min-h-[var(--matchup-boundary-mobile)] ${desktopClassName}`}
            style={{ '--matchup-boundary-mobile': 'calc(100vw - 30px)' } as CSSProperties}
        >
            <MatchupTable race={race} />
        </div>
    );
};
// 展開予測は3段（先行・中団・後方）の高さが馬の並びで変わるため、読み込み後に高さが変わらないようサーバーでも描く
const HorseNumberAdvantageChart = dynamic(
    () => import('./HorseNumberAdvantageChart').then((module) => module.HorseNumberAdvantageChart),
    {
        ssr: false,
        loading: () => <div className="min-h-32 rounded-lg bg-slate-50 md:min-h-[196px]" aria-busy="true" aria-label="馬番の傾向を読み込み中" />,
    },
);

const PremiumDetailPlaceholder = memo(({ showAd }: { showAd: boolean }) => (
    <>
        <div className="race-panel mb-2 min-h-[220px] p-2 sm:p-3" aria-hidden="true">
            <div className="flex items-center p-2 sm:p-3">
                <div className="h-5 w-5 rounded bg-slate-100" />
                <div className="ml-2 h-4 w-28 rounded bg-slate-100" />
            </div>
            <div className="px-2 pb-2 sm:px-3 sm:pb-3">
                <div className="h-[140px] rounded-lg border bg-slate-50" />
            </div>
        </div>
        {showAd && (
            <div className="mb-2 min-h-[180px] rounded-xl border border-slate-200 bg-slate-50" aria-hidden="true" />
        )}
        <div className="grid gap-2 sm:gap-3 xl:grid-cols-2 xl:items-stretch" aria-hidden="true">
            {[0, 1].map((index) => (
                <div key={index} className="race-panel min-h-[250px] p-2 sm:p-3">
                    <div className="flex items-center p-2 sm:p-3">
                        <div className="h-5 w-5 rounded bg-slate-100" />
                        <div className="ml-2 h-4 w-32 rounded bg-slate-100" />
                    </div>
                    <div className="px-2 pb-2 sm:px-3 sm:pb-3">
                        <div className="h-[180px] rounded-lg border bg-slate-50" />
                    </div>
                </div>
            ))}
        </div>
        <div className="race-panel mb-2 min-h-[220px] p-2 sm:p-3" aria-hidden="true">
            <div className="flex items-center p-2 sm:p-3">
                <div className="h-5 w-5 rounded bg-slate-100" />
                <div className="ml-2 h-4 w-36 rounded bg-slate-100" />
            </div>
            <div className="px-2 pb-2 sm:px-3 sm:pb-3">
                <div className="h-[140px] rounded-lg border bg-slate-50" />
            </div>
        </div>
    </>
));

PremiumDetailPlaceholder.displayName = 'PremiumDetailPlaceholder';

// 表示を解除すると見られる4つの視点（レース画面の見出しと同じ名前）。
// もう出していない「AIレース展望」を案内していたため、実際の4つに直し、説明の文はやめた（2026-09-26）
const REWARD_PREVIEW_ITEMS: Array<{ icon: LineIconName; title: string }> = [
    { icon: 'gauge', title: 'AI偏差値' },
    { icon: 'swords', title: '対戦成績' },
    { icon: 'lanes', title: '展開予測' },
    { icon: 'bars', title: '馬番の傾向' },
];

const isIntentionalRewardedDisableReason = (reason: string | null) => {
    return reason === 'rewarded_temporarily_disabled' || reason === 'rewarded_fullscreen_disabled';
};

const VenuePanel = memo(({ venue, raceType, relatedArticles, courseMap, initialRaceNumber, raceLinks, venueActivationKey = 0, engagedAdSlot, isRaceUnlocked, isReady, isLoading, isSupported, unavailableReason, showAd, unlock }: { venue: VenueRaces, raceType: 'jra' | 'nar', relatedArticles?: ReactNode, courseMap?: ReactNode, initialRaceNumber?: number | null, raceLinks?: RaceSelectorLink[], venueActivationKey?: number, engagedAdSlot?: string, isRaceUnlocked: (raceId: string) => boolean, isReady: boolean, isLoading: boolean, isSupported: boolean, unavailableReason: string | null, showAd: (context?: RewardedAdContext | string) => boolean, unlock: (raceId?: string) => void }) => {
    const params = useParams();
    const currentDate = params.date as string;
    const gateViewKeysRef = useRef<Set<string>>(new Set());
    const adAvailabilityKeysRef = useRef<Set<string>>(new Set());
    const premiumViewKeysRef = useRef<Set<string>>(new Set());
    const fallbackKeysRef = useRef<Set<string>>(new Set());

    const initialIndex = useMemo(() => {
        if (!initialRaceNumber) return 0;
        const index = venue.races.findIndex(r => r.race_number === initialRaceNumber);
        return index >= 0 ? index : 0;
    }, [venue.races, initialRaceNumber]);

    const [activeRaceIndex, setActiveRaceIndex] = useState(initialIndex);
    const activeRace = venue.races[activeRaceIndex];
    const visibleCourseMap = activeRace && activeRace.race_number === initialRaceNumber ? courseMap : null;
    const isActiveRaceUnlocked = activeRace ? isRaceUnlocked(activeRace.id) : false;
    const rewardAdStatus = isLoading ? 'loading' : isSupported ? 'ready' : 'unavailable';
    const canUseRewardedAd = isSupported && isReady && !isLoading;
    const isPremiumDetailVisible = isActiveRaceUnlocked || !canUseRewardedAd;
    const shouldShowRewardGate = Boolean(activeRace && !isPremiumDetailVisible);
    const isWaitingForRewardDecision = isLoading
        && !isActiveRaceUnlocked
        && !isIntentionalRewardedDisableReason(unavailableReason);
    const previousInitialRaceNumberRef = useRef(initialRaceNumber);
    const selectorSentinelRef = useRef<HTMLDivElement>(null);
    const isSelectorStuck = useStickyStuck(selectorSentinelRef);

    // ブラウザ「戻る」対応
    useEffect(() => {
        if (previousInitialRaceNumberRef.current === initialRaceNumber) return;
        previousInitialRaceNumberRef.current = initialRaceNumber;

        if (initialRaceNumber) {
            const newIndex = venue.races.findIndex(r => r.race_number === initialRaceNumber);
            if (newIndex >= 0) {
                setActiveRaceIndex(prev => prev === newIndex ? prev : newIndex);
            }
        }
    }, [initialRaceNumber, venue.races]);

    const scrollVenueIntoView = useCallback(() => {
        if (typeof window === 'undefined') return;

        window.requestAnimationFrame(() => {
            const raceContent = document.getElementById(`venue-${venue.venue_name}`);
            if (!raceContent) return;

            const top = window.scrollY + raceContent.getBoundingClientRect().top - getRaceTopObstructionHeight();
            window.scrollTo({ top: Math.max(0, top), behavior: 'auto' });
        });
    }, [venue.venue_name]);

    const handleRaceSelect = useCallback((index: number, navigationMethod: RaceNavigationMethod = 'race_selector') => {
        if (!activeRace || index === activeRaceIndex) return;

        const selectedRace = venue.races[index];
        if (selectedRace) {
            sendRaceNavigationEvent({
                race_date: currentDate,
                venue_name: venue.venue_name,
                race_type: raceType,
                from_race_number: activeRace.race_number,
                to_race_number: selectedRace.race_number,
                navigation_method: navigationMethod,
            });
            setActiveRaceIndex(index);
            const newUrl = getRaceDetailPath(currentDate, venue.venue_name, selectedRace.race_number);
            if (typeof window !== 'undefined') {
                replaceRaceHistoryPathWithoutPageView(newUrl);
            }
            scrollVenueIntoView();
        }
    }, [activeRace, activeRaceIndex, venue.races, venue.venue_name, currentDate, raceType, scrollVenueIntoView]);

    const handleRaceLinkSelect = useCallback((raceNumber: number, href: string, suppressPageView: boolean) => {
        if (!activeRace || raceNumber === activeRace.race_number) return;
        if (suppressPageView) {
            suppressNextPageViewPath(href);
        }
        sendRaceNavigationEvent({
            race_date: currentDate,
            venue_name: venue.venue_name,
            race_type: raceType,
            from_race_number: activeRace.race_number,
            to_race_number: raceNumber,
            navigation_method: 'race_selector',
        });
    }, [activeRace, currentDate, raceType, venue.venue_name]);

    // ★ ビューアビリティ改善: 条件を5→3頭に緩和し、ほぼ全レースで広告表示
    const shouldShowAd = useMemo(() => {
        return activeRace && activeRace.predictions.length >= 3;
    }, [activeRace]);

    const adRefreshKey = useMemo(() => {
        return activeRace ? `${venue.venue_name}-${activeRace.race_number}-v${venueActivationKey}` : '';
    }, [venue.venue_name, activeRace, venueActivationKey]);

    const buildRewardContext = useCallback((gatePlacement = 'race_detail_overlay'): RewardedAdContext | null => {
        if (!activeRace) return null;

        return {
            race_id: activeRace.id,
            race_date: currentDate || activeRace.race_date,
            venue_name: venue.venue_name,
            race_number: activeRace.race_number,
            race_name: activeRace.race_name,
            gate_placement: gatePlacement,
            reward_type: 'race_detail_data',
            ad_status: rewardAdStatus,
            reason: unavailableReason ?? undefined,
        };
    }, [activeRace, currentDate, venue.venue_name, rewardAdStatus, unavailableReason]);

    const handleRewardGateClick = useCallback((gatePlacement = 'race_detail_overlay') => {
        if (!activeRace) return;
        const context = buildRewardContext(gatePlacement);
        if (!context) return;

        sendRewardGateEvent('reward_gate_click', context);

        if (canUseRewardedAd) {
            const started = showAd(context);
            if (started) return;

            sendRewardGateEvent('reward_ad_unavailable', {
                ...context,
                reason: 'rewarded_start_failed',
            });
            return;
        }

        sendRewardGateEvent('reward_ad_unavailable', {
            ...context,
            reason: isLoading ? 'rewarded_loading' : unavailableReason ?? 'rewarded_unavailable',
        });

        sendRewardGateEvent('reward_fallback_used', {
            ...context,
            reason: isLoading ? 'rewarded_loading' : unavailableReason ?? 'rewarded_unavailable',
        });
        unlock(activeRace.id);
    }, [activeRace, buildRewardContext, canUseRewardedAd, isLoading, showAd, unavailableReason, unlock]);

    useEffect(() => {
        if (!activeRace || typeof window === 'undefined') return;

        const href = getRaceDetailPath(currentDate, venue.venue_name, activeRace.race_number);
        const viewedRace: StoredRaceView = {
            href,
            date: currentDate,
            venueName: venue.venue_name,
            raceNumber: activeRace.race_number,
            raceName: activeRace.race_name,
            courseLabel: `${activeRace.course_type} ${activeRace.distance}m`,
            viewedAt: Date.now(),
        };

        try {
            window.localStorage.setItem(LAST_RACE_STORAGE_KEY, JSON.stringify(viewedRace));
        } catch {
            // localStorageが使えない環境では導線保存のみスキップする。
        }

        if (window.location.pathname.replace(/\/+$/, '') === href.replace(/\/+$/, '')) {
            window.dispatchEvent(new CustomEvent(RACE_BREADCRUMB_CHANGE_EVENT, {
                detail: {
                    items: [
                        { label: 'ホーム', href: '/' },
                        { label: 'レース分析', href: '/races/today' },
                        { label: `${formatDate(currentDate)}のレース分析`, href: `/races/${currentDate}` },
                        { label: `${venue.venue_name}${activeRace.race_number}R ${activeRace.race_name}`, href: '' },
                    ],
                },
            }));
        }

        sendRaceViewEvent({
            race_id: activeRace.id,
            race_date: currentDate,
            venue_name: venue.venue_name,
            race_number: activeRace.race_number,
            race_name: activeRace.race_name,
            race_type: raceType,
        });
    }, [
        activeRace?.id,
        activeRace?.race_number,
        activeRace?.race_name,
        activeRace?.course_type,
        activeRace?.distance,
        currentDate,
        raceType,
        venue.venue_name,
    ]);

    useEffect(() => {
        if (!activeRace || !shouldShowRewardGate) return;
        const context = buildRewardContext();
        if (!context) return;

        const key = `${activeRace.id}:gate_view`;
        if (gateViewKeysRef.current.has(key)) return;
        gateViewKeysRef.current.add(key);
        sendRewardGateEvent('reward_gate_view', context);
    }, [activeRace, shouldShowRewardGate, buildRewardContext]);

    useEffect(() => {
        if (!activeRace || isActiveRaceUnlocked || !isReady) return;
        if (
            !isSupported &&
            (unavailableReason === 'rewarded_temporarily_disabled' || unavailableReason === 'rewarded_fullscreen_disabled')
        ) return;
        const context = buildRewardContext();
        if (!context) return;

        const status = isSupported ? 'ready' : 'unavailable';
        const key = `${currentDate}:${venue.venue_name}:${status}:${unavailableReason ?? 'none'}`;
        if (adAvailabilityKeysRef.current.has(key)) return;
        adAvailabilityKeysRef.current.add(key);
        sendRewardGateEvent(isSupported ? 'reward_ad_ready' : 'reward_ad_unavailable', {
            ...context,
            ad_status: status,
            reason: isSupported ? undefined : unavailableReason ?? 'rewarded_not_available',
        });
    }, [activeRace, isActiveRaceUnlocked, isReady, isSupported, unavailableReason, buildRewardContext]);

    useEffect(() => {
        if (!activeRace || !isPremiumDetailVisible) return;
        const context = buildRewardContext();
        if (!context) return;

        const key = `${activeRace.id}:premium_view`;
        if (premiumViewKeysRef.current.has(key)) return;
        premiumViewKeysRef.current.add(key);
        const isOpenAccess = isIntentionalRewardedDisableReason(unavailableReason);
        sendRewardGateEvent('premium_data_view', {
            ...context,
            result: isActiveRaceUnlocked
                ? 'reward_unlocked'
                : isOpenAccess
                    ? 'open_access'
                    : 'soft_fallback',
            reason: isActiveRaceUnlocked || isOpenAccess
                ? undefined
                : isLoading
                    ? 'rewarded_soft_fallback_while_loading'
                    : unavailableReason ?? 'rewarded_unavailable',
        });
    }, [activeRace, isPremiumDetailVisible, isActiveRaceUnlocked, isLoading, unavailableReason, buildRewardContext]);

    useEffect(() => {
        if (!activeRace || isActiveRaceUnlocked || canUseRewardedAd) return;
        if (isIntentionalRewardedDisableReason(unavailableReason)) return;
        const context = buildRewardContext();
        if (!context) return;

        const key = `${currentDate}:${venue.venue_name}:${unavailableReason ?? 'rewarded_unavailable'}:soft_fallback`;
        if (fallbackKeysRef.current.has(key)) return;
        fallbackKeysRef.current.add(key);
        sendRewardGateEvent('reward_fallback_used', {
            ...context,
            result: 'soft_fallback',
            reason: isLoading
                ? 'rewarded_soft_fallback_while_loading'
                : unavailableReason ?? 'rewarded_unavailable',
        });
    }, [activeRace, isActiveRaceUnlocked, canUseRewardedAd, isLoading, unavailableReason, buildRewardContext]);

    return (
        <div id={`venue-${venue.venue_name}`}>
            {/* 帯が止まったかを見る目印。スマホは止まったときだけ要約の行を出す（race-sticky-selector の data-stuck） */}
            {activeRace && <div ref={selectorSentinelRef} aria-hidden="true" />}
            {activeRace && (
                <div
                    data-race-selector-sticky
                    data-race-mobile-selector
                    data-stuck={isSelectorStuck ? 'true' : 'false'}
                    className="race-sticky-selector sticky z-30 my-2 flex max-h-[88px] flex-col overflow-hidden rounded-xl bg-white ring-1 ring-inset ring-slate-200 lg:h-14 lg:flex-row lg:items-center lg:gap-3 lg:px-2"
                    aria-label="選択中のレースと1Rから12Rの切替"
                >
                    <div className="race-selector-summary flex h-8 shrink-0 items-center gap-2 px-2 lg:h-full lg:w-[250px] lg:border-r lg:border-slate-200 lg:pr-3">
                        <span className="inline-flex h-6 shrink-0 items-center gap-1 rounded-md bg-navy px-2 text-[12px] font-bold text-white">
                            {venue.venue_name}
                            <span className="font-num text-[14px]">{activeRace.race_number}R</span>
                        </span>
                        <span className="min-w-0 flex-1 truncate text-[14px] font-bold text-slate-900">{activeRace.race_name}</span>
                        <Link
                            href={`/races/${currentDate}`}
                            prefetch={false}
                            className="-mr-1 inline-flex h-8 shrink-0 items-center px-2 text-[12px] font-bold text-brand-700 hover:text-navy lg:hidden"
                        >
                            全レース
                        </Link>
                    </div>
                    <RaceSelector
                        races={venue.races}
                        selectedIndex={activeRaceIndex}
                        onSelectRace={(index) => handleRaceSelect(index, 'race_selector')}
                        raceLinks={raceLinks}
                        onSelectRaceLink={handleRaceLinkSelect}
                    />
                </div>
            )}
            {activeRace && (
                <div
                    id={`race-${activeRace.id}`}
                    className="race-detail-layout mt-1 sm:mt-2"
                    data-active-race-summary="true"
                    data-venue-name={venue.venue_name}
                    data-race-number={activeRace.race_number}
                    data-race-name={activeRace.race_name}
                    data-course-label={`${activeRace.course_type} ${activeRace.distance}m`}
                >
                    <div className="grid gap-3">
                        {/* 地方だけ：予想表の上に楽天競馬の1行（2026-10-18・利用者の選択。中央では何も出さない） */}
                        <AffiliateSlot
                            context="race_top_nar"
                            raceType={raceType}
                            venueName={venue.venue_name}
                            variant="line"
                        />
                        <div id="race-prediction-section" className="race-panel overflow-hidden">
                            <PredictionTable
                                race={activeRace}
                                refreshKey={adRefreshKey}
                                showMatchup={isPremiumDetailVisible && !isWaitingForRewardDecision}
                            />
                        </div>


                        <AffiliateSlot
                            context="race_after_prediction"
                            raceType={raceType}
                            venueName={venue.venue_name}
                            selectionKey={`prediction-read-${adRefreshKey}`}
                            variant="compact"
                        />

                        {/* 中の塊どうしの間も、外の並びと同じ 12px にする（2026-12-24 から PC も gap で決める） */}
                        <div id="race-detail-data-section" className="flex flex-col gap-3">
                        {/* プレミアム・ロック切り替え部分 */}
                        {(activeRace && isPremiumDetailVisible) ? (
                            isWaitingForRewardDecision ? (
                                <PremiumDetailPlaceholder showAd={Boolean(shouldShowAd)} />
                            ) : (
                                <>
                                <div id="race-matchup-section">
                                    <StableMatchupTable race={activeRace} />
                                </div>

                                <div className="grid gap-3 xl:grid-cols-2">
                                    <section className="race-analysis-panel race-panel flex flex-col px-3 pb-3 pt-2 md:px-6 md:pb-4 md:pt-4">
                                        <h2 id="race-detail-heading" className="race-section-heading race-section-heading--flush">展開予測</h2>
                                        {/* 「琥珀の輪はAI上位3頭」の説明は置かない（2026-09-26 利用者の指定） */}
                                        <p className="race-section-lead">1コーナーの位置取り予測。</p>
                                        <StartPositionChart predictions={activeRace.predictions} />
                                    </section>

                                    <section className="race-analysis-panel race-panel flex flex-col px-3 pb-3 pt-2 md:px-6 md:pb-4 md:pt-4">
                                        <h2 id="race-frame-heading" className="race-section-heading race-section-heading--flush">馬番の傾向</h2>
                                        <div className="h-[128px] md:h-[220px]">
                                            <HorseNumberAdvantageChart
                                                advantages={activeRace.horse_number_advantages}
                                                courseType={activeRace.course_type}
                                                distance={activeRace.distance}
                                                runnerNumbers={activeRace.predictions.map((p) => p.horse_number)}
                                                runnerWaku={Object.fromEntries(activeRace.predictions.map((p) => [p.horse_number, resolveWaku(p, activeRace.predictions.length)]))}
                                            />
                                        </div>
                                    </section>
                                </div>
                                </>
                            )
                        ) : shouldShowRewardGate ? (
                            <div className="relative overflow-hidden rounded-xl" style={{ minHeight: '320px' }}>
                                {/* 背景: ぼかした実データ */}
                                <div className="select-none pointer-events-none" aria-hidden="true">
                                    <div className="blur-[6px] opacity-60">
                                        <div className="mb-2">
                                            <StableMatchupTable race={activeRace} />
                                        </div>
                                        <div className="mb-2">
                                            <div className="race-panel p-2 sm:p-3">
                                                <div className="flex items-center gap-2 p-2 text-base font-bold text-slate-800 sm:p-3">
                                                    <LineIcon name="lanes" size={20} className="block shrink-0 text-navy" />
                                                    <span>展開予測</span>
                                                </div>
                                                <div className="px-2 pb-2 sm:px-3 sm:pb-3">
                                                    <StartPositionChart predictions={activeRace.predictions} />
                                                </div>
                                            </div>
                                        </div>
                                    </div>
                                </div>

                                {/* オーバーレイ: 4つの分析データプレビュー + 解除ボタン */}
                                <div className="absolute inset-0 flex flex-col items-center justify-center bg-white/95 px-4">
                                    <div className="text-center max-w-sm w-full">
                                        <p className="mb-3 text-[14px] font-bold text-slate-900">このレースの詳細分析を表示</p>
                                        <div className="mb-4 grid grid-cols-2 gap-2 text-left">
                                            {REWARD_PREVIEW_ITEMS.map((item) => (
                                                <div key={item.title} className="flex items-center gap-2 rounded-lg border border-slate-200 bg-white px-2 py-2">
                                                    <LineIcon name={item.icon} size={20} className="block shrink-0 text-brand-700" />
                                                    <p className="min-w-0 text-[14px] font-bold leading-snug text-slate-900">{item.title}</p>
                                                </div>
                                            ))}
                                        </div>
                                        <button
                                            type="button"
                                            onClick={() => handleRewardGateClick()}
                                            className="ui-btn ui-btn--primary ui-btn--full"
                                        >
                                            {canUseRewardedAd ? (
                                                '広告を見て詳細分析を表示'
                                            ) : (
                                                '詳細分析を表示'
                                            )}
                                        </button>
                                    </div>
                                </div>
                            </div>
                        ) : null}

                        {/* AIレース展望（常時表示、SEO・滞在時間向上） */}
                        {/* AIレース展望（RaceAnalysis）と同じ条件の過去成績（RaceConditionComparison）は 2026-09-26 に外した（利用者の指定） */}

                        </div>

                        {/* コース図は、開いたレースのときだけ出す（ページの中で切り替えた先は距離が違うことがある）。PC は右の列に置く */}
                        {visibleCourseMap && <div className="lg:hidden">{visibleCourseMap}</div>}

                        {engagedAdSlot && (
                            <RaceEngagedAd slot={engagedAdSlot} pageKey={currentDate} />
                        )}

                        {(() => {
                            // 開催日ボードから来た詳細ページでは、この会場の他のレースは番号とURLだけを持っている
                            const nextLink = raceLinks?.find((link) => link.raceNumber === activeRace.race_number + 1);
                            const nextRace = venue.races[activeRaceIndex + 1];
                            const nextTopHorse = nextRace?.predictions?.[0];
                            if (!nextLink && !nextRace) return null;
                            const inner = (
                                <>
                                    <span className="inline-flex h-10 w-10 shrink-0 items-baseline justify-center rounded-lg bg-navy pt-2 font-num text-[20px] font-bold leading-none text-white" aria-hidden="true">
                                        {activeRace.race_number + 1}<span className="ml-px text-[12px]">R</span>
                                    </span>
                                    <span className="flex min-w-0 flex-1 flex-col gap-1">
                                        <span className="text-[12px] font-bold text-slate-500">次のレース</span>
                                        <span className="truncate text-[14px] font-bold text-slate-900">
                                            {nextRace ? nextRace.race_name : `${venue.venue_name}${activeRace.race_number + 1}Rの分析を見る`}
                                        </span>
                                        {nextTopHorse && nextTopHorse.deviation_score != null && (
                                            <span className="flex min-w-0 items-center gap-2 text-[14px] text-slate-700">
                                                AI 1位
                                                <HorseNumber number={nextTopHorse.horse_number} waku={resolveWaku(nextTopHorse, nextRace.predictions.length)} size={20} />
                                                <span className="min-w-0 break-words">{nextTopHorse.horse_name}</span>
                                                <b className="font-num text-[14px] text-brand-600">{nextTopHorse.deviation_score.toFixed(1)}</b>
                                            </span>
                                        )}
                                    </span>
                                    <LineIcon name="chevR" size={20} className="block shrink-0 text-slate-500" />
                                </>
                            );
                            const cardClass = 'flex w-full items-center gap-3 rounded-xl border border-slate-200 bg-white px-3 py-2 text-left transition-colors duration-150 hover:border-brand-300 sm:my-2 md:p-4';
                            if (nextRace) {
                                return (
                                    <button type="button" onClick={() => handleRaceSelect(activeRaceIndex + 1, 'analysis_next_button')} className={cardClass}>
                                        {inner}
                                    </button>
                                );
                            }
                            return (
                                <Link
                                    href={nextLink!.href}
                                    prefetch={false}
                                    rel={nextLink!.rel}
                                    onClick={(event) => handleRaceLinkSelect(
                                        nextLink!.raceNumber,
                                        nextLink!.href,
                                        event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey,
                                    )}
                                    className={cardClass}
                                >
                                    {inner}
                                </Link>
                            );
                        })()}

                        {/* 以前はここに「AI偏差値・馬番の傾向の見方」（開閉）と「他の日付の分析もチェック」を置いていた。
                            見本に無く、見方は表の「?」、ほかの日付は末尾の「前日／この日の全レース／翌日」と重なるため外した（2026-09-25） */}

                        {/* MultiplexAd削除: 最下部のviewable率が極端に低い広告を廃止（Active View 27-45%改善施策） */}

                        <div id="race-related-articles-section">
                            {relatedArticles}
                        </div>
                    </div>

                    <aside className="hidden flex-col gap-3 lg:flex lg:self-stretch">
                        {visibleCourseMap}
                        <div className="side-panel">
                            <RacePageJumpNav />
                        </div>
                    </aside>
                </div>
            )}
        </div>
    );
});

VenuePanel.displayName = 'VenuePanel';

export const RaceTabs = ({ data, relatedArticles, courseMap, initialVenueName, initialRaceNumber, initialRaceLinks, engagedAdSlot }: { data: RaceDayPrediction, relatedArticles?: ReactNode, courseMap?: ReactNode, initialVenueName?: string | null, initialRaceNumber?: number | null, initialRaceLinks?: RaceSelectorLink[], engagedAdSlot?: string }) => {
    // 開催日のタブ（中央／地方・会場の切り替え）は開催日ボード（/races/[date]）が持つ。
    // ここはレース詳細として、選ばれた会場の1会場だけを描く。
    const jra = data?.jra ?? [];
    const nar = data?.nar ?? [];
    const { isRaceUnlocked, isReady, isLoading: isAdLoading, isSupported, unavailableReason, showAd, unlock } = useRewardedAd();

    const jraVenue = jra.find((v) => v.venue_name === initialVenueName);
    const narVenue = nar.find((v) => v.venue_name === initialVenueName);
    const venue = jraVenue ?? narVenue ?? jra[0] ?? nar[0];
    const raceType: 'jra' | 'nar' = jraVenue || (!narVenue && jra.length > 0) ? 'jra' : 'nar';

    if (!venue) {
        return <div className="race-panel p-6 text-center text-slate-600">対象日のレースデータがありません。</div>;
    }

    return (
        <div className="mt-1 sm:mt-2">
            <VenuePanel
                venue={venue}
                raceType={raceType}
                relatedArticles={relatedArticles}
                courseMap={initialVenueName === venue.venue_name ? courseMap : undefined}
                initialRaceNumber={initialVenueName === venue.venue_name ? initialRaceNumber : null}
                raceLinks={initialVenueName === venue.venue_name ? initialRaceLinks : undefined}
                engagedAdSlot={engagedAdSlot}
                isRaceUnlocked={isRaceUnlocked}
                isReady={isReady}
                isLoading={isAdLoading}
                isSupported={isSupported}
                unavailableReason={unavailableReason}
                showAd={showAd}
                unlock={unlock}
            />
        </div>
    );
};
