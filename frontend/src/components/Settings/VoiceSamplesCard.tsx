"use client";

import { useCallback, useEffect, useState } from "react";
import { Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { formatDate } from "@/i18n/format";
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
} from "@/components/ui/alert-dialog";
import { Button } from "@/components/ui/button";
import { useToast } from "@/hooks/use-toast";
import { deleteMySamples, getMySamples, type VoiceSampleSource } from "@/services/voiceApi";

/** Own voice samples grouped by source (PROJ-103): name, count, date, delete with confirmation. */
export function sourceLabel(
  t: (k: string) => string,
  s: Pick<VoiceSampleSource, "kind" | "name">
): string {
  if (s.kind === "webapp") return t("settings.voiceSamples.webapp");
  if (s.kind === "device" && s.name) return s.name;
  return t("settings.voiceSamples.unknownDevice");
}

export function VoiceSamplesCard({ refreshKey }: { refreshKey: number }) {
  const { t } = useTranslation();
  const { toast } = useToast();
  const [sources, setSources] = useState<VoiceSampleSource[]>([]);
  const [target, setTarget] = useState<VoiceSampleSource | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    try {
      setSources(await getMySamples());
    } catch {
      setSources([]);
    }
  }, []);

  useEffect(() => {
    load();
  }, [load, refreshKey]);

  async function confirmDelete() {
    if (!target) return;
    setBusy(true);
    try {
      await deleteMySamples(target.source);
      toast({ title: t("settings.voiceSamples.deleted") });
      setTarget(null);
      await load();
    } catch {
      toast({ title: t("common.error"), description: t("settings.voiceSamples.deleteError"), variant: "destructive" });
    } finally {
      setBusy(false);
    }
  }

  if (sources.length === 0) return null;

  return (
    <div className="space-y-2" data-testid="voice-samples">
      <h4 className="text-sm font-medium text-foreground">{t("settings.voiceSamples.title")}</h4>
      <ul className="divide-y divide-border rounded-md border border-border">
        {sources.map((s) => (
          <li key={s.source} className="flex items-center justify-between gap-2 p-3">
            <div className="min-w-0">
              <p className="text-sm text-foreground truncate">{sourceLabel(t, s)}</p>
              <p className="text-xs text-muted-foreground">
                {t("settings.voiceSamples.count", { count: s.count })}
                {s.recorded_at ? ` · ${formatDate(s.recorded_at)}` : ""}
              </p>
            </div>
            <Button
              variant="ghost"
              size="icon"
              onClick={() => setTarget(s)}
              className="h-8 w-8 shrink-0 text-muted-foreground hover:text-red-400"
              aria-label={t("settings.voiceSamples.deleteAria", { name: sourceLabel(t, s) })}
            >
              <Trash2 className="h-4 w-4" />
            </Button>
          </li>
        ))}
      </ul>

      <AlertDialog open={!!target} onOpenChange={(open) => !open && !busy && setTarget(null)}>
        <AlertDialogContent className="bg-card border-border text-foreground">
          <AlertDialogHeader>
            <AlertDialogTitle className="text-red-400">{t("settings.voiceSamples.deleteTitle")}</AlertDialogTitle>
            <AlertDialogDescription className="text-muted-foreground">
              {t("settings.voiceSamples.deleteDesc", { name: target ? sourceLabel(t, target) : "" })}
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel
              disabled={busy}
              className="bg-transparent border-border text-foreground hover:bg-accent hover:text-foreground"
            >
              {t("common.cancel")}
            </AlertDialogCancel>
            <AlertDialogAction
              onClick={(e) => {
                e.preventDefault();
                confirmDelete();
              }}
              disabled={busy}
              className="bg-red-600 hover:bg-red-700 text-white"
            >
              {busy ? t("common.deleting") : t("common.delete")}
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  );
}
