import { getFilteredMatchups } from '@/lib/api';
import type { MatchupData } from '@/lib/types';

// 対戦表（MatchupTable）と、出走表の行を開いた中身（RunnerDetailPanel）で同じ取り置きを使う。
// どちらか先に読んだほうの結果を、もう一方がそのまま使う。
export const matchupCache = new Map<string, MatchupData>();

const pendingMatchups = new Map<string, Promise<MatchupData>>();

export const getDefaultMatchupRange = (raceDateString: string) => {
    const raceDate = new Date(`${raceDateString}T00:00:00Z`);
    const dayBeforeRace = new Date(raceDate);
    dayBeforeRace.setUTCDate(raceDate.getUTCDate() - 1);
    const yearStart = new Date(Date.UTC(raceDate.getUTCFullYear(), 0, 1));
    return {
        startDate: yearStart.toISOString().split('T')[0],
        endDate: dayBeforeRace.toISOString().split('T')[0],
    };
};

export const getMatchupCacheKey = (raceId: string, startDate: string, endDate: string) =>
    `${raceId}:${startDate}:${endDate}`;

/** 対戦表の初めの期間（その年の1月1日〜レースの前日）の対戦データを返す。 */
export const loadDefaultMatchups = (raceId: string, raceDate: string): Promise<MatchupData> => {
    const { startDate, endDate } = getDefaultMatchupRange(raceDate);
    const key = getMatchupCacheKey(raceId, startDate, endDate);
    const cached = matchupCache.get(key);
    if (cached) return Promise.resolve(cached);
    const pending = pendingMatchups.get(key);
    if (pending) return pending;

    const request = getFilteredMatchups(raceId, startDate, endDate)
        .then((data) => {
            if (!data) throw new Error('matchup_data_unavailable');
            matchupCache.set(key, data);
            return data;
        })
        .finally(() => pendingMatchups.delete(key));
    pendingMatchups.set(key, request);
    return request;
};
