'use client';

import { useEffect, useId, useState } from 'react';
import Link from 'next/link';
import { LineIcon, type LineIconName } from '@/components/LineIcon';
import {
    DATA_ENTITY_LABELS,
    splitPersonDisplayName,
    TRAINER_AFFILIATION_OPTIONS,
} from '@/lib/data-directory';
import { CLOSED_DATA_ENTITY_TYPES, isClosedDataPath } from '@/lib/closed-data-pages';
import {
    sendDataSearchEvent,
    sendDataSearchResultClickEvent,
} from '@/lib/analytics';
import type {
    DataEntityType,
    DataSearchResult,
    DataSearchResponse,
} from '@/lib/types';


type SearchableEntityType = Exclude<DataEntityType, 'grade'>;

const SEARCH_PLACEHOLDERS: Record<SearchableEntityType, string> = {
    horse: '競走馬名を入力',
    jockey: '騎手名を入力',
    trainer: '調教師名を入力',
    course: '例：東京芝1600m',
};

/** 種類ごとの札のアイコン（色は1つにそろえる） */
const ENTITY_ICONS: Record<SearchableEntityType, LineIconName> = {
    horse: 'race',
    jockey: 'user',
    trainer: 'user',
    course: 'pin',
};

function sampleSizeBucket(sampleSize: number): '0_4' | '5_9' | '10_49' | '50_plus' {
    if (sampleSize < 5) return '0_4';
    if (sampleSize < 10) return '5_9';
    if (sampleSize < 50) return '10_49';
    return '50_plus';
}

export function DataSearchPanel({
    entityType,
    heading = 'データを検索',
    searchSurface = 'data_hub',
}: {
    entityType?: SearchableEntityType;
    heading?: string;
    searchSurface?: 'data_hub' | 'directory';
}) {
    const inputId = useId();
    const [query, setQuery] = useState('');
    const [affiliation, setAffiliation] = useState('');
    const [results, setResults] = useState<DataSearchResult[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [hasSearched, setHasSearched] = useState(false);
    const [errorMessage, setErrorMessage] = useState<string | null>(null);

    useEffect(() => {
        const normalized = `${entityType === 'trainer' ? affiliation : ''}${query.trim()}`.trim();
        if (normalized.length < 2) {
            setResults([]);
            setHasSearched(false);
            setIsLoading(false);
            setErrorMessage(null);
            return;
        }

        const controller = new AbortController();
        const timer = window.setTimeout(async () => {
            setIsLoading(true);
            setErrorMessage(null);
            try {
                const response = await fetch(`/api/data/search?q=${encodeURIComponent(normalized)}`, {
                    cache: 'no-store',
                    signal: controller.signal,
                });
                if (!response.ok) {
                    throw new Error('検索データを取得できませんでした。');
                }
                const data = await response.json() as DataSearchResponse;
                // 競走馬・調教師のページは提供を終了した（2026-09-26）。API が返しても結果に出さない
                const openItems = data.items.filter(
                    (item) => !CLOSED_DATA_ENTITY_TYPES.has(item.entity_type) && !isClosedDataPath(item.url),
                );
                const nextResults = openItems
                    .filter((item) => !entityType || item.entity_type === entityType)
                    .filter((item) => !affiliation || item.affiliation === affiliation)
                    .slice(0, entityType ? 20 : 12);
                setResults(nextResults);
                setHasSearched(true);
                sendDataSearchEvent({
                    query_length: normalized.length,
                    result_count: nextResults.length,
                    search_surface: searchSurface,
                });
            } catch (error) {
                if (controller.signal.aborted) return;
                setResults([]);
                setHasSearched(true);
                setErrorMessage(error instanceof Error ? error.message : '検索データを取得できませんでした。');
            } finally {
                if (!controller.signal.aborted) setIsLoading(false);
            }
        }, 220);

        return () => {
            window.clearTimeout(timer);
            controller.abort();
        };
    }, [affiliation, entityType, query, searchSurface]);

    const placeholder = entityType
        ? SEARCH_PLACEHOLDERS[entityType]
        : '騎手名、東京芝1600mなど';
    const completeQuery = `${entityType === 'trainer' ? affiliation : ''}${query.trim()}`.trim();

    return (
        <section aria-labelledby={`${inputId}-heading`} className="overflow-hidden rounded-xl border border-slate-200 bg-white">
            {/* 見出しの灰色の帯と線はやめ、文字だけ残す（2026-09-26） */}
            <div className="px-3 pt-3 sm:px-6 sm:pt-6">
                <h2 id={`${inputId}-heading`} className="flex items-center gap-1 text-xs font-bold text-slate-900 sm:text-sm">
                    <LineIcon name="search" size={16} className="block shrink-0 text-navy" />
                    {heading}
                </h2>
            </div>
            <div className="px-3 pb-3 pt-2 sm:px-6 sm:pb-6">
                <label htmlFor={inputId} className={entityType ? 'sr-only' : 'mb-1 block text-xs font-bold text-slate-600'}>
                    {entityType ? `${DATA_ENTITY_LABELS[entityType]}名で検索` : 'キーワード'}
                </label>
                <div className="flex min-h-10 items-center rounded-lg border border-slate-300 bg-white focus-within:border-brand-500 focus-within:ring-2 focus-within:ring-brand-100">
                    <LineIcon name="search" size={20} className="ml-3 block shrink-0 text-slate-500" />
                    <input
                        id={inputId}
                        type="search"
                        value={query}
                        onChange={(event) => setQuery(event.target.value)}
                        placeholder={placeholder}
                        autoComplete="off"
                        className="min-h-8 min-w-0 flex-1 border-0 bg-transparent px-3 py-1 text-sm font-semibold text-slate-950 outline-none placeholder:font-normal placeholder:text-slate-500 focus:outline-none focus:ring-0"
                    />
                    {completeQuery && (
                        <Link
                            prefetch={false}
                            href={`/search?q=${encodeURIComponent(completeQuery)}`}
                            className="mr-2 inline-flex min-h-10 shrink-0 items-center rounded-md bg-brand-600 px-3 text-sm font-bold text-white transition-colors duration-150 hover:bg-brand-800 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-brand-500 focus-visible:ring-offset-2"
                        >
                            全検索
                        </Link>
                    )}
                </div>
                {entityType === 'trainer' && (
                    <div className="mt-3 grid grid-cols-[72px_1fr] items-center gap-2">
                        <label htmlFor={`${inputId}-affiliation`} className="text-xs font-bold text-slate-600">
                            所属
                        </label>
                        <select
                            id={`${inputId}-affiliation`}
                            value={affiliation}
                            onChange={(event) => setAffiliation(event.target.value)}
                            className="min-h-10 w-full rounded-lg border border-slate-300 bg-white px-3 text-sm font-bold text-slate-800 outline-none focus:border-brand-500 focus:ring-2 focus:ring-brand-100"
                        >
                            <option value="">すべての所属</option>
                            {TRAINER_AFFILIATION_OPTIONS.map((option) => (
                                <option key={option} value={option}>{option}</option>
                            ))}
                        </select>
                    </div>
                )}
                {/* 入力欄の下の使い方の文はやめた（2026-09-26） */}
            </div>

            <div aria-live="polite" aria-busy={isLoading} className="border-t border-slate-100">
                {isLoading && (
                    <p className="px-3 py-3 sm:px-6 text-sm font-semibold text-slate-600">検索しています…</p>
                )}
                {!isLoading && errorMessage && (
                    <p className="px-3 py-3 sm:px-6 text-sm font-semibold text-goal">{errorMessage}</p>
                )}
                {!isLoading && hasSearched && !errorMessage && results.length === 0 && (
                    <div className="px-3 py-3 sm:px-6">
                        <p className="text-sm font-bold text-slate-800">一致するデータが見つかりませんでした。</p>
                        <p className="mt-1 text-xs leading-snug text-slate-500">
                            騎手は姓だけ、コースは「東京 芝 1600m」のように短くして探してください。
                        </p>
                    </div>
                )}
                {!isLoading && results.length > 0 && (
                    <div className="divide-y divide-slate-100">
                        {results.map((item, index) => {
                            const display = splitPersonDisplayName(
                                item.name,
                                item.entity_type,
                                item.affiliation,
                            );
                            const badgeIcon = ENTITY_ICONS[item.entity_type as SearchableEntityType];
                            return (
                                <Link
                                    key={`${item.entity_type}-${item.id}`}
                                    href={item.url}
                                    prefetch={false}
                                    onClick={() => {
                                        sendDataSearchResultClickEvent({
                                            entity_type: item.entity_type,
                                            result_position: index + 1,
                                            result_count: results.length,
                                            search_surface: searchSurface,
                                            sample_size_bucket: sampleSizeBucket(item.sample_size),
                                        });
                                    }}
                                    className="grid min-h-12 grid-cols-[auto_1fr_auto] items-center gap-3 px-3 py-2 transition-colors duration-150 hover:bg-slate-50 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-brand-500 sm:px-6"
                                >
                                    <span className="inline-flex min-h-6 items-center gap-1 rounded border border-slate-200 bg-slate-50 px-2 text-[12px] font-bold text-slate-700">
                                        {badgeIcon && <LineIcon name={badgeIcon} size={16} />}
                                        {DATA_ENTITY_LABELS[item.entity_type as SearchableEntityType] ?? 'データ'}
                                    </span>
                                    <span className="min-w-0">
                                        <span className="flex min-w-0 items-center gap-2">
                                            <span className="truncate font-bold text-slate-950">{display.name}</span>
                                            {display.affiliation && (
                                                <span className="shrink-0 rounded border border-slate-200 bg-white px-2 py-0.5 text-[12px] font-bold text-slate-600">
                                                    {display.affiliation}
                                                </span>
                                            )}
                                        </span>
                                        <span className="mt-1 block truncate text-xs text-slate-500">{item.description}</span>
                                    </span>
                                    <LineIcon name="arrowR" size={16} className="block shrink-0 text-slate-500" />
                                </Link>
                            );
                        })}
                    </div>
                )}
            </div>
        </section>
    );
}
