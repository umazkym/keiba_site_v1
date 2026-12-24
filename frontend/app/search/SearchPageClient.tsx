'use client';

import { useSearchParams, useRouter } from 'next/navigation';
import { useState, useEffect } from 'react';
import Link from 'next/link';
import {
    sendDataSearchEvent,
    sendDataSearchResultClickEvent,
    type DataEntityEventType,
} from '@/lib/analytics';
import type { DataSearchResponse } from '@/lib/types';
import { isClosedDataPath } from '@/lib/closed-data-pages';

interface SearchResult {
    type: SearchIndexItem['type'];
    title: string;
    description: string;
    url: string;
    sampleSize?: number;
}

export interface SearchIndexItem {
    type: 'article' | 'page' | 'course' | 'horse' | 'jockey' | 'trainer' | 'grade' | 'race';
    title: string;
    description: string;
    url: string;
    keywords: string[];
}

function normalize(value: string) {
    return value.toLowerCase().replace(/\s+/g, '');
}

function scoreResult(item: SearchIndexItem, query: string) {
    const normalizedQuery = normalize(query);
    const haystack = normalize([
        item.title,
        item.description,
        item.type,
        ...item.keywords,
    ].join(' '));

    if (!normalizedQuery) return 0;
    if (normalize(item.title) === normalizedQuery) return 100;
    if (normalize(item.title).includes(normalizedQuery)) return 60;
    if (item.keywords.some((keyword) => normalize(keyword).includes(normalizedQuery))) return 45;
    if (haystack.includes(normalizedQuery)) return 25;

    const queryParts = query
        .split(/[\s　]+/)
        .map((part) => part.trim())
        .filter(Boolean);

    return queryParts.reduce((score, part) => {
        const normalizedPart = normalize(part);
        if (!normalizedPart) return score;
        if (normalize(item.title).includes(normalizedPart)) return score + 12;
        if (haystack.includes(normalizedPart)) return score + 6;
        return score;
    }, 0);
}

function getResultLabel(type: SearchIndexItem['type']) {
    switch (type) {
        case 'article':
            return '記事';
        case 'course':
            return 'コース';
        case 'horse':
            return '競走馬';
        case 'jockey':
            return '騎手';
        case 'trainer':
            return '調教師';
        case 'grade':
            return '重賞';
        case 'race':
            return 'レース';
        default:
            return 'ページ';
    }
}

// 種類の札は1つの色にそろえる（種類は文字で読める。2026-12-24）
const BADGE_CLASS = 'border-slate-200 bg-slate-50 text-slate-700';

function isDataEntityType(type: SearchIndexItem['type']): type is DataEntityEventType {
    return ['course', 'horse', 'jockey', 'trainer', 'grade'].includes(type);
}

function sampleSizeBucket(sampleSize: number): '0_4' | '5_9' | '10_49' | '50_plus' {
    if (sampleSize < 5) return '0_4';
    if (sampleSize < 10) return '5_9';
    if (sampleSize < 50) return '10_49';
    return '50_plus';
}

export default function SearchPageClient({ searchIndex }: { searchIndex: SearchIndexItem[] }) {
    const searchParams = useSearchParams();
    const router = useRouter();
    const query = searchParams.get('q') || '';
    const [results, setResults] = useState<SearchResult[]>([]);
    const [isLoading, setIsLoading] = useState(false);
    const [searchPerformed, setSearchPerformed] = useState(false);

    useEffect(() => {
        if (query.trim()) {
            performSearch(query);
        }
    }, [query]);

    const performSearch = async (searchQuery: string) => {
        setIsLoading(true);
        setSearchPerformed(true);

        const localResults: SearchResult[] = searchIndex
            .map((item) => ({ item, score: scoreResult(item, searchQuery) }))
            .filter(({ score }) => score > 0)
            .sort((a, b) => b.score - a.score)
            .slice(0, 24)
            .map(({ item }) => ({
                type: item.type,
                title: item.title,
                description: item.description,
                url: item.url,
            }));

        let dataResults: SearchResult[] = [];
        try {
            const response = await fetch(`/api/data/search?q=${encodeURIComponent(searchQuery.trim())}`, {
                cache: 'no-store',
            });
            if (response.ok) {
                const data = await response.json() as DataSearchResponse;
                dataResults = data.items.map((item) => ({
                    type: item.entity_type,
                    title: item.name,
                    description: item.description,
                    url: item.url,
                    sampleSize: item.sample_size,
                }));
            }
        } catch {
            // データAPIが一時的に利用できない場合も記事・静的ページ検索は維持する。
        }
        const seen = new Set<string>();
        const nextResults = [...dataResults, ...localResults]
            // 競走馬・調教師のページは提供を終了した（2026-09-26）。API や手元の一覧が返しても出さない
            .filter((item) => !isClosedDataPath(item.url))
            .filter((item) => {
                if (seen.has(item.url)) return false;
                seen.add(item.url);
                return true;
            })
            .slice(0, 30);
        setResults(nextResults);
        sendDataSearchEvent({
            query_length: searchQuery.trim().length,
            result_count: nextResults.length,
            search_surface: 'site_search',
        });
        setIsLoading(false);
    };

    const handleSearchChange = (e: React.FormEvent<HTMLFormElement>) => {
        e.preventDefault();
        const formData = new FormData(e.currentTarget);
        const searchTerm = formData.get('q') as string;

        if (searchTerm.trim()) {
            router.push(`/search?q=${encodeURIComponent(searchTerm)}`);
        }
    };

    return (
        <div className="page-col pb-6 pt-2 sm:pb-16">
            <header className="rounded-xl bg-white p-3 ring-1 ring-inset ring-slate-200 sm:p-6">
                <h1 className="font-display text-[24px] font-bold leading-snug text-slate-900 sm:text-[32px]">
                    サイト内検索
                </h1>
                <p className="mt-1 max-w-3xl text-sm leading-relaxed text-slate-600">
                    記事、レース関連ページ、運営情報をキーワードで探せます。レース名、騎手名、コース名などで検索してください。
                </p>
                <form onSubmit={handleSearchChange} className="mt-2">
                    <div className="flex gap-2">
                        <input
                            type="text"
                            name="q"
                            defaultValue={query}
                            placeholder="例: 東京芝2000m"
                            className="h-10 min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-3 text-base text-slate-900 outline-none focus:border-brand-600"
                        />
                        <button
                            type="submit"
                            className="ui-btn ui-btn--primary shrink-0"
                        >
                            検索
                        </button>
                    </div>
                </form>
            </header>

            <main className="mt-2">
                {query && (
                    <div className="mb-2 flex flex-wrap items-center justify-between gap-2">
                        <p className="text-xs font-bold text-slate-600">
                            「<span className="text-slate-950">{query}</span>」の検索結果
                        </p>
                        {!isLoading && searchPerformed && (
                            <p className="rounded-full border border-slate-200 bg-white px-2 py-0.5 text-[12px] font-bold text-slate-500">
                                {results.length}件
                            </p>
                        )}
                    </div>
                )}

                {isLoading && (
                    <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
                        <div className="mx-auto h-8 w-8 animate-spin rounded-full border-b-2 border-primary" />
                    </div>
                )}

                {searchPerformed && !isLoading && results.length === 0 && (
                    <div className="rounded-xl border border-slate-200 bg-white p-6 text-center">
                        <p className="text-xs font-bold text-slate-950">該当する項目が見つかりませんでした。</p>
                        <p className="mt-1 text-[12px] text-slate-500">条件を少し広げるか、単語を変えて再検索してください。</p>
                    </div>
                )}

                {!isLoading && results.length > 0 && (
                    <div className="grid gap-2 sm:grid-cols-2 md:grid-cols-3">
                        {results.map((result, index) => (
                            <Link
                                key={`${result.type}-${result.url}`}
                                href={result.url}
                                prefetch={false}
                                onClick={() => {
                                    if (!isDataEntityType(result.type)) return;
                                    sendDataSearchResultClickEvent({
                                        entity_type: result.type,
                                        result_position: index + 1,
                                        result_count: results.length,
                                        search_surface: 'site_search',
                                        sample_size_bucket: sampleSizeBucket(result.sampleSize ?? 0),
                                    });
                                }}
                                className="group rounded-xl border border-slate-200 bg-white p-2 transition-colors duration-150 hover:border-slate-300 hover:bg-slate-50"
                            >
                                <span className={`inline-flex rounded-full border px-2 py-0.5 text-[12px] font-bold ${BADGE_CLASS}`}>
                                    {getResultLabel(result.type)}
                                </span>
                                <h2 className="mt-1 line-clamp-2 text-xs font-bold leading-snug text-slate-950 group-hover:text-primary">
                                    {result.title}
                                </h2>
                                <p className="mt-1 line-clamp-2 text-[12px] leading-relaxed text-slate-600">{result.description}</p>
                                <p className="mt-1 truncate text-[12px] text-slate-500">{result.url}</p>
                            </Link>
                        ))}
                    </div>
                )}

                {/* 検索前に出していた使い方の説明カード3枚はやめた（2026-09-26 利用者の指定） */}
            </main>
        </div>
    );
}
