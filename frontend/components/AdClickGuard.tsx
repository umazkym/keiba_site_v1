'use client';

import { useEffect, useRef, useState, type ReactNode } from 'react';
import {
  applyDeviceSwitchFromHash,
  isAdBlockedOnDevice,
  isDeviceSwitchSaved,
  startAdClickWatch,
} from '@/lib/ad-click-guard';
import { isAdsenseScriptPresent } from '@/lib/adsense-script';
import { sendAdClickGuardEvent } from '@/lib/analytics';

type Notice = { title: string; note: ReactNode };

/** 言葉の途中で折れないように、文節ごとに1つの箱にする。 */
function Phrase({ children }: { children: string }) {
  return <span className="inline-block">{children}</span>;
}

const readNotice = (): Notice | null => {
  const deviceSwitch = applyDeviceSwitchFromHash();
  if (!deviceSwitch) return null;
  if (deviceSwitch === 'on') {
    return {
      title: 'この端末の広告を元に戻しました',
      note: <><Phrase>次に開くページから、</Phrase><Phrase>ふだんどおりに</Phrase><Phrase>表示します。</Phrase></>,
    };
  }
  return isDeviceSwitchSaved()
    ? {
        title: 'この端末では広告を出しません',
        note: <><Phrase>戻すときは、</Phrase><Phrase>アドレスの最後を</Phrase>{' '}<Phrase>#ads-on にして</Phrase><Phrase>開いてください。</Phrase></>,
      }
    : {
        title: '設定を保存できませんでした',
        note: <><Phrase>プライベートブラウズを</Phrase><Phrase>切って、</Phrase><Phrase>もう一度</Phrase><Phrase>開いてください。</Phrase></>,
      };
};

/**
 * 同じ端末の広告の繰り返しクリックを見張り、上限に達した端末では広告を読み込まない。
 * 運営者・家族の端末は `/#ads-off` を開いて止める。決まりは lib/ad-click-guard.ts。
 */
export function AdClickGuard() {
  const [notice, setNotice] = useState<Notice | null>(null);
  const closeButtonRef = useRef<HTMLButtonElement>(null);

  useEffect(() => {
    let isReloading = false;

    // 出ている広告は隠さない（規約違反）。読み直して、最初から読み込まない状態にする。
    const reloadWithoutAds = () => {
      if (isReloading || !isAdsenseScriptPresent()) return;
      isReloading = true;
      window.location.reload();
    };

    const handleHash = () => {
      const nextNotice = readNotice();
      if (!nextNotice) return;
      setNotice(nextNotice);
      if (isAdBlockedOnDevice()) reloadWithoutAds();
    };

    handleHash();
    window.addEventListener('hashchange', handleHash);
    const stopWatch = startAdClickWatch({
      onState: sendAdClickGuardEvent,
      onBlocked: reloadWithoutAds,
    });

    return () => {
      window.removeEventListener('hashchange', handleHash);
      stopWatch();
    };
  }, []);

  useEffect(() => {
    if (notice) closeButtonRef.current?.focus();
  }, [notice]);

  if (!notice) return null;

  const close = () => {
    setNotice(null);
    // 保存できない端末では、アドレスの印だけが頼りなので残す。
    if (window.location.hash === '#ads-off' && !isDeviceSwitchSaved()) return;
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
  };

  return (
    <div className="fixed inset-0 z-[70] flex items-center justify-center bg-slate-900/40 p-4">
      <div
        role="dialog"
        aria-modal="true"
        aria-labelledby="ad-device-switch-title"
        aria-describedby="ad-device-switch-note"
        className="w-full max-w-sm rounded-2xl bg-white p-4 text-center shadow-elevated"
      >
        <p id="ad-device-switch-title" className="text-base font-bold text-slate-900">{notice.title}</p>
        <p id="ad-device-switch-note" className="mt-2 text-sm text-slate-700">{notice.note}</p>
        <button ref={closeButtonRef} type="button" onClick={close} className="ui-btn ui-btn--primary mt-4 w-full">
          閉じる
        </button>
      </div>
    </div>
  );
}
