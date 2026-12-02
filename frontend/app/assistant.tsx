"use client";

import { AssistantRuntimeProvider } from "@assistant-ui/react";
import { useStreamRuntime } from "@assistant-ui/react-langchain";
import { useEffect } from "react";

import { AlertFeed } from "@/components/alert-feed";
import { Thread } from "@/components/assistant-ui/elements/thread.aui";
import { LiveHeader } from "@/components/live-header";
import { StopList } from "@/components/stop-list";
import { IDLE_POLL_MS, LISTENING_POLL_MS, useLive } from "@/hooks/use-live";

/** Keep the snapshot fresh: fast while listening, slow otherwise. */
function LivePoll() {
  const listening = useLive((s) => s.snapshot.listening);
  const refresh = useLive((s) => s.refresh);

  useEffect(() => {
    void refresh();
    const id = setInterval(() => void refresh(), listening ? LISTENING_POLL_MS : IDLE_POLL_MS);
    return () => clearInterval(id);
  }, [listening, refresh]);

  return null;
}

function Problems() {
  const requestError = useLive((s) => s.requestError);
  const radioError = useLive((s) => s.snapshot.error);
  const message = requestError ?? radioError;
  if (!message) return null;
  return (
    <p role="alert" className="border-destructive bg-destructive/10 text-error-text mb-4 rounded-md border p-3 text-sm">
      {message}
    </p>
  );
}

export function Assistant() {
  const runtime = useStreamRuntime({
    assistantId: process.env.NEXT_PUBLIC_LANGGRAPH_ASSISTANT_ID || "agent",
    apiUrl: process.env.NEXT_PUBLIC_LANGGRAPH_API_URL || "http://localhost:2024",
    // Over SSE the SDK waits for a fetch that Firefox only settles once the
    // stream has data, and an idle subscription never sends any, so replies
    // never arrive there.
    transport: "websocket",
  });

  return (
    <AssistantRuntimeProvider runtime={runtime}>
      <LivePoll />
      <div className="flex h-full min-h-0 flex-col">
        <LiveHeader />
        <div className="flex min-h-0 flex-1 flex-col lg:flex-row">
          <main className="border-border min-h-0 overflow-y-auto px-4 py-5 lg:w-[58%] lg:border-e">
            <Problems />
            <AlertFeed />
            <StopList />
          </main>
          <aside aria-label="Chat" className="min-h-[24rem] min-w-0 flex-1 lg:min-h-0">
            <Thread />
          </aside>
        </div>
      </div>
    </AssistantRuntimeProvider>
  );
}
