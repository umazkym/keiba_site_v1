export type GradeRaceProfile = {
  slug: string;
  name: string;
  grade: string;
  date: string;
  venue: string;
  course: string;
  qualification: string;
  summary: string;
  focusPoints: string[];
};

export const legacyGradeRaceSlugRedirects: Record<string, string> = {
  "2026-nihon-derby": "nihon-derby",
  "2026-yasuda-kinen": "yasuda-kinen",
  "2026-takarazuka-kinen": "takarazuka-kinen",
  "2026-sprinters-stakes": "sprinters-stakes",
  "2026-tenno-sho-autumn": "tenno-sho-autumn",
  "2026-japan-cup": "japan-cup",
  "2026-mile-championship": "mile-championship",
  "2026-arima-kinen": "arima-kinen",
};

const gradeRaceNameAliases: Array<{ slug: string; names: string[] }> = [
  { slug: "nihon-derby", names: ["東京優駿", "日本ダービー"] },
  { slug: "yasuda-kinen", names: ["安田記念"] },
  { slug: "takarazuka-kinen", names: ["宝塚記念"] },
  { slug: "sprinters-stakes", names: ["スプリンターズステークス", "スプリンターズS"] },
  { slug: "tenno-sho-autumn", names: ["天皇賞秋", "天皇賞（秋）", "天皇賞(秋)"] },
  { slug: "japan-cup", names: ["ジャパンカップ"] },
  { slug: "mile-championship", names: ["マイルチャンピオンシップ", "マイルCS"] },
  { slug: "arima-kinen", names: ["有馬記念"] },
];

function normalizeGradeRaceName(name: string): string {
  return name
    .replace(/\s+/gu, "")
    .replace(/[（）()]/gu, "")
    .replace(/[・･]/gu, "")
    .toUpperCase();
}

export function normalizeGradeRaceSlug(slug: string): string {
  return legacyGradeRaceSlugRedirects[slug] ?? slug;
}

export function getGradeRaceHubPathByName(raceName: string): string | null {
  const normalizedRaceName = normalizeGradeRaceName(raceName);
  const matched = gradeRaceNameAliases.find((entry) =>
    entry.names.some((name) => normalizedRaceName === normalizeGradeRaceName(name))
  );

  return matched ? `/grade-races/${matched.slug}` : null;
}

/** レース名の書き方の一覧（過去のレースや記事を探すときに使う）。 */
export function getGradeRaceNames(slug: string): string[] {
  return gradeRaceNameAliases.find((entry) => entry.slug === slug)?.names ?? [];
}

export const gradeRaceProfiles: GradeRaceProfile[] = [
  {
    slug: "nihon-derby",
    name: "東京優駿（日本ダービー）",
    grade: "G1",
    date: "2026-05-31",
    venue: "東京",
    course: "芝2400m",
    qualification: "3歳牡馬・牝馬",
    summary:
      "3歳馬の頂点を決める一戦。東京の長い直線の前に、どの位置で折り合えるかが問われます。",
    focusPoints: [
      "東京芝2400mは直線が長く、早めに動ける持続力と上がり性能の両方を確認する",
      "人気馬でも外を回り続ける形になると距離ロスが大きく、枠順と脚質の組み合わせを見る",
      "皐月賞組、青葉賞組、プリンシパルS組でレース質が違うため、前走内容を同列に扱わない",
      "当日の馬場が高速寄りか、時計のかかる状態かで差し届く範囲を調整する",
    ],
  },
  {
    slug: "yasuda-kinen",
    name: "安田記念",
    grade: "G1",
    date: "2026-06-07",
    venue: "東京",
    course: "芝1600m",
    qualification: "3歳以上",
    summary:
      "春のマイル王を決める一戦。短距離と中距離の馬がぶつかり、前半の流れと、直線で速い脚を使えるかが問われます。",
    focusPoints: [
      "東京芝1600mは直線での加速力だけでなく、前半の追走力も必要になる",
      "外差しが届く馬場か、内で脚をためた馬が残る馬場かを当日まで確認する",
      "前走G1組とその他ローテでは相手関係が異なるため、着順よりレースレベルを見る",
      "距離短縮馬は追走、距離延長馬は末脚の持続を確認する",
    ],
  },
  {
    slug: "takarazuka-kinen",
    name: "宝塚記念",
    grade: "G1",
    date: "2026-06-14",
    venue: "阪神",
    course: "芝2200m",
    qualification: "3歳以上",
    summary:
      "上半期を締めくくるG1。コーナーで動ける力と、雨が残る馬場への対応が問われます。",
    focusPoints: [
      "阪神内回りは直線だけで差し切るより、コーナーで動けるかが重要になる",
      "梅雨時期の馬場状態を前提に、良馬場専用の末脚タイプを過信しない",
      "天皇賞春組、大阪杯組、海外帰りで疲労や距離適性の見方を分ける",
      "上位人気馬でも位置取りが後ろすぎる場合は取りこぼし条件として見る",
    ],
  },
  {
    slug: "sprinters-stakes",
    name: "スプリンターズステークス",
    grade: "G1",
    date: "2026-10-04",
    venue: "中山",
    course: "芝1200m",
    qualification: "3歳以上",
    summary:
      "秋の短距離王を決める一戦。スタートと枠順、先行争いの激しさで結果が大きく動きます。",
    focusPoints: [
      "逃げ・先行馬の数を確認し、前半が速くなりすぎるかを見る",
      "中山の坂で最後まで脚を残せる馬を重視する",
      "開催後半の馬場で内前が残るか、外差しが届くかを当日確認する",
      "高松宮記念や夏の短距離重賞組を、馬場とペースで分けて見る",
    ],
  },
  {
    slug: "tenno-sho-autumn",
    name: "天皇賞（秋）",
    grade: "G1",
    date: "2026-11-01",
    venue: "東京",
    course: "芝2000m",
    qualification: "3歳以上",
    summary:
      "秋の中距離王を決める一戦。スタート直後にコーナーがあり、枠の内と外で距離の差が出ます。",
    focusPoints: [
      "東京芝2000mは序盤の位置取りと直線の進路が重要になる",
      "内枠の人気馬は包まれリスク、外枠の実力馬は距離ロスを確認する",
      "毎日王冠組、宝塚記念組、札幌記念組でレース質を分ける",
      "上がり性能だけでなく、前半で脚を使いすぎないかを見る",
    ],
  },
  {
    slug: "japan-cup",
    name: "ジャパンカップ",
    grade: "G1",
    date: "2026-11-29",
    venue: "東京",
    course: "芝2400m",
    qualification: "3歳以上",
    summary:
      "海外の馬も参戦する国際G1。長い直線で、最後まで脚を使えるスタミナが問われます。",
    focusPoints: [
      "東京芝2400mは直線の加速と最後まで脚を維持する力を分けて見る",
      "天皇賞秋組、京都大賞典組、海外馬で前走内容を同列に扱わない",
      "内枠でロスなく運べる馬と、外から長く脚を使える馬を分ける",
      "高速馬場か時計のかかる馬場かで評価する血統と脚質を変える",
    ],
  },
  {
    slug: "mile-championship",
    name: "マイルチャンピオンシップ",
    grade: "G1",
    date: "2026-11-22",
    venue: "京都",
    course: "芝1600m",
    qualification: "3歳以上",
    summary:
      "秋のマイル王を決める一戦。3コーナーからの下り坂で加速し、直線の進路取りが鍵になります。",
    focusPoints: [
      "京都外回りは下りでスムーズに加速できるかを見る",
      "差し馬は直線だけでなく、4コーナーでの位置取りを確認する",
      "スプリント寄りの馬は追走、2000m寄りの馬は切れ味を分ける",
      "馬場が重い場合は瞬発力型を過信しない",
    ],
  },
  {
    slug: "arima-kinen",
    name: "有馬記念",
    grade: "G1",
    date: "2026-12-27",
    venue: "中山",
    course: "芝2500m",
    qualification: "3歳以上",
    summary:
      "一年を締めくくるグランプリ。コーナーを6回まわる小回りで、スタミナと器用さが問われます。",
    focusPoints: [
      "中山芝2500mは長距離適性だけでなく小回りで動けるかを見る",
      "秋に激走した馬は疲労と馬体重を確認する",
      "内で脚をためる馬と早めに動ける馬を分ける",
      "東京向きの瞬発力型は人気でも評価を調整する",
    ],
  },
];

export function getGradeRaceProfile(slug: string): GradeRaceProfile | undefined {
  const canonicalSlug = normalizeGradeRaceSlug(slug);
  return gradeRaceProfiles.find((profile) => profile.slug === canonicalSlug);
}
