"use client";

import { useEffect } from "react";

import { ChatPanel, ChatProvider } from "@/components/chat-panel";
import { DataPage } from "@/components/data-page";
import { DemoBadge, DemoControlsShortcut } from "@/components/demo-controls";
import { LanguageSync } from "@/components/language-menu";
import { LiveSync } from "@/components/live-sync";
import { AutoExplain } from "@/components/monitor/auto-explain";
import { Monitor } from "@/components/monitor/monitor";
import { NavBar } from "@/components/nav-bar";
import { Overview } from "@/components/overview";
import { SignIn } from "@/components/sign-in";
import { useAnalysis } from "@/hooks/use-analysis";
import { useProfile } from "@/hooks/use-profile";
import { useView } from "@/hooks/use-view";
import { useT } from "@/lib/i18n";
import { searchForView, viewFromSearch, wantsFresh } from "@/lib/view-url";

/** The RF expert page: Gabriel's monitor, under a one-line subtitle. */
function RfExpertPage() {
  const { t } = useT();
  return (
    <>
      <div className="mx-auto max-w-[1600px] px-4 pt-4 sm:px-6">
        <h1 className="text-lg font-medium tracking-tight">{t("nav.rf")}</h1>
        <p className="text-muted-foreground text-sm">{t("nav.subtitle.rf")}</p>
      </div>
      <Monitor />
    </>
  );
}

/**
 * The whole app: sign-in first, then the navigation bar and one of three pages (Overview,
 * RF expert, Reliability and data). The chat, live polling, the hidden demo controls
 * (Shift+D) and the demo badge are shared by every page.
 */
export function AppShell() {
  const restored = useProfile((s) => s.restored);
  const signedIn = useProfile((s) => s.active !== null);
  const editing = useProfile((s) => s.editing);
  const restoreProfile = useProfile((s) => s.restore);
  const view = useView((s) => s.view);
  const restoreView = useView((s) => s.restore);
  const refresh = useAnalysis((s) => s.refresh);

  useEffect(() => {
    const { pathname, search } = window.location;
    // /?fresh=1 starts at sign-in with nothing saved; the parameter is then dropped.
    const fresh = wantsFresh(search);
    restoreProfile(fresh);
    if (fresh) window.history.replaceState(null, "", `${pathname}${searchForView(viewFromSearch(search), search)}`);
    restoreView();
    const onBack = () => restoreView();
    window.addEventListener("popstate", onBack);
    return () => window.removeEventListener("popstate", onBack);
  }, [restoreProfile, restoreView]);

  // Picks up a result that outlived a page reload, or a run still going.
  useEffect(() => {
    void refresh();
  }, [refresh]);

  return (
    <ChatProvider>
      <LiveSync />
      <LanguageSync />
      {/* Demo scene controls: hidden, opened with Shift+D (the backup if the HackRF fails). */}
      <DemoControlsShortcut />
      {!restored ? null : !signedIn || editing ? (
        <SignIn />
      ) : (
        <div className="bg-background text-foreground min-h-dvh">
          <NavBar />
          {view === "overview" && <Overview />}
          {view === "rf" && <RfExpertPage />}
          {view === "data" && <DataPage />}
          <ChatPanel />
          <AutoExplain />
        </div>
      )}
      {/* Fixed to the bottom-right corner, on every screen. */}
      <DemoBadge />
    </ChatProvider>
  );
}
