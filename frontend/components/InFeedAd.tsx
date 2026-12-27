'use client';

import { useEffect, useMemo, useRef, useState, type CSSProperties } from 'react';
import { Adsense } from './Adsense';
import { sendAdImpressionEvent } from '@/lib/analytics';
import {
    DEV_AD_TEST_STATUS,
    RACE_LEGACY_INFEED_SLOT,
    isManualAdsEnabled,
    shouldShowDevAdPlaceholders,
    shouldSuppressAdsInDevelopment,
} from '@/lib/ad-config';
import { useAdViewableEvent } from '@/hooks/useAdViewableEvent';
import { getAdChannelForPlacement } from '@/lib/ad-channels';
import { isAdBlockedOnDevice } from '@/lib/ad-click-guard';

type InFeedAdProps = {
    /** 広告スロットID（省略時はインフィード専用スロットを使用） */
    slot?: string;
    /** レース切替等でリフレッシュするためのキー */
    refreshKey?: string;
    /** GA4計測用の詳細な広告位置名 */
    analyticsPlacement?: string;
    /** 広告実験の割当名 */
    analyticsVariant?: string;
    /** カードデザインに合わせるための追加CSSクラス */
    className?: string;
    /** 初回読み込み時に広告リクエストを開始するビューポート外余白 */
    lazyRootMargin?: string;
    /** レース切替などの再読み込み時に即時リクエストを許可するビューポート外余白(px) */
    refreshRootMarginPx?: number;
};

const AD_CLIENT = 'ca-pub-4411270831448240';
// ★ AdSenseで新規作成した「インフィード」形式の専用スロット
const INFEED_LAYOUT_KEY = '-g0+4h+46-dp+9m';

/**
 * インフィード広告専用コンポーネント
 * 
 * ★ 重要な変更: ディスプレイ形式スロット → インフィード形式スロットに移行
 * 
 * AdSense管理画面で「インフィード広告」として作成したスロットを使用。
 * data-ad-format="fluid" + data-ad-layout-key により、
 * Googleがコンテンツカードに溶け込むネイティブ広告を配信する。
 * 
 * AdSenseの注意: コンテナの高さは固定してはいけない（fluid形式の要件）。
 * → 旧実装の height: 280px 固定を削除し、display: block に変更。
 */
export const InFeedAd = ({
    slot,
    refreshKey = '',
    analyticsPlacement = 'infeed',
    analyticsVariant,
    className = '',
    lazyRootMargin = '680px 0px 680px 0px',
    refreshRootMarginPx = 720,
}: InFeedAdProps) => {
    const containerRef = useRef<HTMLDivElement>(null);
    const devStatusKeyRef = useRef('');
    const [adLoaded, setAdLoaded] = useState(false);
    const [adUnfilled, setAdUnfilled] = useState(false);
    const adStyle = useMemo<CSSProperties>(
        () => ({ display: 'block', minHeight: '200px' }),
        []
    );

    useEffect(() => {
        devStatusKeyRef.current = '';
        setAdLoaded(false);
        setAdUnfilled(false);
    }, [refreshKey]);

    // ローカル画面検証では ?ad_test_status=filled|unfilled でGoogle応答を再現する。
    useEffect(() => {
        if (!shouldShowDevAdPlaceholders || typeof window === 'undefined') return;

        const requestedStatus = DEV_AD_TEST_STATUS
            || new URLSearchParams(window.location.search).get('ad_test_status');
        if (requestedStatus !== 'filled' && requestedStatus !== 'unfilled') return;

        const resolvedSlot = slot || RACE_LEGACY_INFEED_SLOT;
        const statusKey = `${refreshKey}:${resolvedSlot}:${requestedStatus}`;
        if (devStatusKeyRef.current === statusKey) return;
        devStatusKeyRef.current = statusKey;

        if (requestedStatus === 'filled') {
            setAdLoaded(true);
            setAdUnfilled(false);
            sendAdImpressionEvent({
                placement: analyticsPlacement,
                format: 'in_feed',
                slot: resolvedSlot,
                variant: analyticsVariant,
            });
            return;
        }

        setAdLoaded(false);
        setAdUnfilled(true);
    }, [analyticsPlacement, analyticsVariant, refreshKey, slot]);

    useEffect(() => {
        if (process.env.NODE_ENV !== 'production') return;

        const container = containerRef.current;
        if (!container) return;

        // 広告を読み込まない端末では、配信なし（unfilled）と同じ見た目にする。
        if (isAdBlockedOnDevice()) {
            setAdLoaded(false);
            setAdUnfilled(true);
            return;
        }

        const applyAdStatus = () => {
            const ins = container.querySelector('ins.adsbygoogle');
            if (!ins) return false;

            const status = ins.getAttribute('data-ad-status');
            if (status === 'filled') {
                setAdLoaded(true);
                sendAdImpressionEvent({
                    placement: analyticsPlacement,
                    format: 'in_feed',
                    slot: slot || RACE_LEGACY_INFEED_SLOT,
                    variant: analyticsVariant,
                });
                observer.disconnect();
                return true;
            } else if (status?.startsWith('unfill')) {
                setAdLoaded(false);
                setAdUnfilled(true);
                observer.disconnect();
                return true;
            }
            return false;
        };

        const observer = new MutationObserver(() => {
            applyAdStatus();
        });

        observer.observe(container, {
            childList: true,
            subtree: true,
            attributes: true,
            attributeFilter: ['data-ad-status'],
        });

        applyAdStatus();
        const statusTimer = window.setTimeout(applyAdStatus, 1000);

        return () => {
            window.clearTimeout(statusTimer);
            observer.disconnect();
        };
    }, [refreshKey, analyticsPlacement, analyticsVariant, slot]);

    useAdViewableEvent({
        targetRef: containerRef,
        isFilled: adLoaded,
        refreshKey,
        ad: {
            placement: analyticsPlacement,
            format: 'in_feed',
            slot: slot || RACE_LEGACY_INFEED_SLOT,
            variant: analyticsVariant,
        },
    });

    if (!isManualAdsEnabled || shouldSuppressAdsInDevelopment) return null;

    return (
        <div
            ref={containerRef}
            className={`ad-reserve-stripes overflow-hidden rounded-xl border border-slate-200 relative w-full p-2 sm:p-3 sm:mt-2 sm:mb-2 ${adUnfilled ? 'invisible pointer-events-none' : ''} ${className}`}
            style={{ minHeight: '220px' }}
            data-ad-state={adLoaded ? 'filled' : adUnfilled ? 'unfilled' : 'loading'}
            data-ad-variant={analyticsVariant}
            data-dev-ad-test-status={shouldShowDevAdPlaceholders ? DEV_AD_TEST_STATUS || undefined : undefined}
        >

            {/* 広告ラベル: コンテンツとの誤認を防ぐための表示 */}
            <div className="absolute top-0 right-0 max-w-fit px-2 py-0.5 rounded-bl text-[12px] text-slate-400 font-medium bg-slate-100/80 z-10 pointer-events-none">
                広告
            </div>

            {/* 
              * ★ インフィード形式: fluid + layoutKey
              * 高さ固定なし（AdSenseの要件: コンテナの高さは変更可能でなければならない）
              * Googleがサイトデザインに合った広告を自動配信
              */}
            <Adsense
                client={AD_CLIENT}
                slot={slot || RACE_LEGACY_INFEED_SLOT}
                refreshKey={refreshKey}
                style={adStyle}
                format="fluid"
                layoutKey={INFEED_LAYOUT_KEY}
                isResponsive={false}
                lazyRootMargin={lazyRootMargin}
                refreshRootMarginPx={refreshRootMarginPx}
                adChannel={getAdChannelForPlacement(analyticsPlacement)}
            />
        </div>
    );
};
