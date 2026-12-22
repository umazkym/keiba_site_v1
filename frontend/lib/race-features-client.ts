import type { RaceDataFeatures } from '@/lib/types';

// 出走表の行を最初に開いたときだけ読む。同じレースの2頭目からは、取り置きをそのまま使う。
const featuresCache = new Map<string, RaceDataFeatures>();
const pendingFeatures = new Map<string, Promise<RaceDataFeatures>>();

/** 出走馬の成績（通算・同じ条件・騎手）を返す。失敗したら reject する。 */
export const loadRaceFeatures = (raceId: string): Promise<RaceDataFeatures> => {
    const cached = featuresCache.get(raceId);
    if (cached) return Promise.resolve(cached);
    const pending = pendingFeatures.get(raceId);
    if (pending) return pending;

    const request = fetch(`/api/data/races/${encodeURIComponent(raceId)}`)
        .then(async (response) => {
            if (!response.ok) throw new Error(`race_features_${response.status}`);
            const data = await response.json() as RaceDataFeatures;
            if (!Array.isArray(data.runners)) throw new Error('race_features_invalid');
            featuresCache.set(raceId, data);
            return data;
        })
        .finally(() => pendingFeatures.delete(raceId));
    pendingFeatures.set(raceId, request);
    return request;
};
