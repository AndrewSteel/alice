"use client";

import { useEffect, useRef, useCallback } from "react";
import { MessageSquare, Loader2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { MessageRenderer } from "./MessageRenderer";
import { TypingIndicator } from "./TypingIndicator";
import { Message } from "./types";
import { ToolStepGroup } from "./renderers/ToolStepGroup";
import { CloudNotice } from "./renderers/CloudNotice";
import { turnUsedCloud } from "@/lib/steps";

const NEAR_BOTTOM_PX = 150;

interface MessageListProps {
  messages: Message[];
  isLoading: boolean;
  messagesLoading?: boolean;
  isStreaming?: boolean;
  queueWaiting?: boolean;
}

type Entry =
  | { kind: "message"; message: Message }
  | { kind: "group"; id: string; steps: Message[] }
  | { kind: "cloud"; id: string };

/**
 * PROJ-135: per request (user message → next user message) that is complete, two or
 * more steps with details collapse into one group at the position of the first step,
 * and a cloud hint follows the last answer if a cloud step succeeded.
 */
function buildEntries(messages: Message[], isStreaming: boolean): Entry[] {
  const entries: Entry[] = [];
  let i = 0;
  while (i < messages.length) {
    let j = i + 1;
    while (j < messages.length && messages[j].role !== "user") j++;
    const turn = messages.slice(i, j);
    const complete = !(isStreaming && j >= messages.length);
    const detailed = turn.filter((m) => m.role === "tool_call" && m.step?.hasDetails);
    const group = complete && detailed.length >= 2;
    const cloudHint = complete && turnUsedCloud(detailed);
    let lastAnswer = -1;
    turn.forEach((m, k) => {
      if (m.role === "assistant" && m.content.length > 0) lastAnswer = k;
    });
    let groupPlaced = false;
    turn.forEach((m, k) => {
      if (group && detailed.includes(m)) {
        if (!groupPlaced) {
          entries.push({ kind: "group", id: m.id, steps: detailed });
          groupPlaced = true;
        }
      } else {
        entries.push({ kind: "message", message: m });
      }
      if (cloudHint && k === lastAnswer) entries.push({ kind: "cloud", id: m.id });
    });
    i = j;
  }
  return entries;
}

export function MessageList({
  messages,
  isLoading,
  messagesLoading,
  isStreaming = false,
  queueWaiting = false,
}: MessageListProps) {
  const { t } = useTranslation();
  const scrollContainerRef = useRef<HTMLDivElement>(null);
  const prevCount = useRef(0);

  const scrollToBottom = useCallback((behavior: ScrollBehavior = "smooth") => {
    const container = scrollContainerRef.current;
    if (!container) return;
    container.scrollTo({ top: container.scrollHeight, behavior });
  }, []);

  // Auto-scroll contract:
  //  - Always scroll when a new message is appended (count grew). Token-append
  //    during streaming mutates content without changing the array length, so
  //    countChanged precisely captures "a new message began" — even when two
  //    messages are added in the same render burst (user + assistant placeholder).
  //  - During streaming token-append: only scroll when user is within
  //    NEAR_BOTTOM_PX of the bottom.
  //  - After stream end: do NOT force scroll.
  useEffect(() => {
    const container = scrollContainerRef.current;
    if (!container) return;

    const countChanged = messages.length !== prevCount.current;

    prevCount.current = messages.length;

    const distanceFromBottom =
      container.scrollHeight - container.scrollTop - container.clientHeight;
    const nearBottom = distanceFromBottom <= NEAR_BOTTOM_PX;

    if (countChanged) {
      scrollToBottom();
      return;
    }

    if (isStreaming && nearBottom) {
      scrollToBottom();
    }
  }, [messages, isStreaming, scrollToBottom]);

  if (messagesLoading) {
    return (
      <div className="flex flex-1 items-center justify-center h-full">
        <div className="text-center space-y-3">
          <Loader2 className="h-8 w-8 text-muted-foreground mx-auto animate-spin" />
          <p className="text-muted-foreground text-sm">{t("chat.list.loading")}</p>
        </div>
      </div>
    );
  }

  if (messages.length === 0 && !isLoading && !isStreaming) {
    return (
      <div className="flex flex-1 items-center justify-center h-full">
        <div className="text-center space-y-3">
          <MessageSquare className="h-10 w-10 text-muted-foreground mx-auto" />
          <p className="text-muted-foreground text-base">{t("chat.list.empty")}</p>
        </div>
      </div>
    );
  }

  // Show typing indicator until the first token of an assistant/thinking
  // message arrives or a tool_call message is emitted.
  const lastMsg = messages[messages.length - 1];
  const lastIsEmptyAssistant =
    !!lastMsg &&
    (lastMsg.role === "assistant" || lastMsg.role === "thinking") &&
    lastMsg.content.length === 0;
  const showTypingIndicator =
    (isLoading && !isStreaming) || (isStreaming && lastIsEmptyAssistant);

  return (
    <div
      ref={scrollContainerRef}
      className="flex-1 min-h-0 overflow-y-auto"
      role="log"
      aria-label={t("chat.list.logLabel")}
    >
      <div className="mx-auto w-full max-w-[760px] py-4">
        {buildEntries(messages, isStreaming).map((entry) => {
          if (entry.kind === "group") {
            return <ToolStepGroup key={`group-${entry.id}`} id={entry.id} steps={entry.steps} />;
          }
          if (entry.kind === "cloud") {
            return <CloudNotice key={`cloud-${entry.id}`} />;
          }
          const msg = entry.message;
          // Suppress empty streaming placeholder — TypingIndicator covers it.
          if (
            isStreaming &&
            (msg.role === "assistant" || msg.role === "thinking") &&
            msg.content.length === 0
          ) {
            return null;
          }
          return <MessageRenderer key={msg.id} message={msg} />;
        })}
        {showTypingIndicator && <TypingIndicator />}
        {/* PROJ-156: the request waits behind another chat request */}
        {isStreaming && queueWaiting && (
          <p role="status" className="px-4 py-1 text-sm text-muted-foreground">
            {t("chat.queueWait")}
          </p>
        )}
      </div>
    </div>
  );
}
