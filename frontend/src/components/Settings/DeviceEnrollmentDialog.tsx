"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Loader2, X } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog";
import { Progress } from "@/components/ui/progress";
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from "@/components/ui/select";
import {
  VoiceApiError,
  cancelDeviceSession,
  getDeviceSession,
  getVoiceDevices,
  startDeviceSession,
  type DeviceSession,
  type VoiceDevice,
} from "@/services/voiceApi";

const POLL_MS = 1500;

interface Props {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  /** Called when the flow ended (saved or not) so the sample list can refresh. */
  onFinished?: () => void;
}

/** Re-enroll the own voice at a Voice PE, started from the WebApp (PROJ-103). */
export function DeviceEnrollmentDialog({ open, onOpenChange, onFinished }: Props) {
  const { t } = useTranslation();
  const [devices, setDevices] = useState<VoiceDevice[]>([]);
  const [deviceId, setDeviceId] = useState("");
  const [session, setSession] = useState<DeviceSession | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [starting, setStarting] = useState(false);
  const finishedRef = useRef(false);

  const active = !!session && ["waiting", "recording", "testing", "saving"].includes(session.state);
  const ended = !!session && ["done", "aborted"].includes(session.state);

  // Load devices when opened; reset when closed.
  useEffect(() => {
    if (!open) return;
    setSession(null);
    setError(null);
    finishedRef.current = false;
    getVoiceDevices()
      .then((d) => {
        setDevices(d);
        if (d.length === 1) setDeviceId(d[0].id);
      })
      .catch(() => setError(t("settings.deviceEnroll.errors.loadDevices")));
  }, [open, t]);

  // Poll progress while active.
  useEffect(() => {
    if (!open || !active) return;
    const id = setInterval(async () => {
      try {
        const s = await getDeviceSession();
        // "none" after the gateway restarted: the flow is gone, nothing was saved.
        setSession(s.state === "none" ? { state: "aborted", reason: "restarted" } : s);
      } catch {
        /* keep polling, transient */
      }
    }, POLL_MS);
    return () => clearInterval(id);
  }, [open, active]);

  useEffect(() => {
    if (ended && !finishedRef.current) {
      finishedRef.current = true;
      onFinished?.();
    }
  }, [ended, onFinished]);

  async function handleStart() {
    setError(null);
    setStarting(true);
    try {
      setSession(await startDeviceSession(deviceId));
    } catch (err) {
      const status = err instanceof VoiceApiError ? err.status : 0;
      const key = status === 409 ? "busy" : status === 503 ? "unavailable" : status === 403 ? "forbidden" : "start";
      setError(t(`settings.deviceEnroll.errors.${key}`));
    } finally {
      setStarting(false);
    }
  }

  const handleCancel = useCallback(async () => {
    try {
      await cancelDeviceSession();
    } catch {
      /* already over */
    }
    try {
      setSession(await getDeviceSession());
    } catch {
      /* ignore */
    }
  }, []);

  function handleOpenChange(next: boolean) {
    if (!next && active) handleCancel();
    onOpenChange(next);
  }

  const total = session?.total ?? 5;
  const step = Math.min(session?.step ?? 0, total);
  const r = session?.result;

  return (
    <Dialog open={open} onOpenChange={handleOpenChange}>
      <DialogContent className="bg-card border-border text-foreground max-w-md">
        <DialogHeader>
          <DialogTitle>{t("settings.deviceEnroll.title")}</DialogTitle>
          <DialogDescription className="text-muted-foreground">
            {t("settings.deviceEnroll.desc")}
          </DialogDescription>
        </DialogHeader>

        <div className="space-y-4 py-2" aria-live="polite">
          {!session && (
            <div className="space-y-2">
              <Select value={deviceId} onValueChange={setDeviceId}>
                <SelectTrigger aria-label={t("settings.deviceEnroll.deviceLabel")}>
                  <SelectValue placeholder={t("settings.deviceEnroll.devicePlaceholder")} />
                </SelectTrigger>
                <SelectContent>
                  {devices.map((d) => (
                    <SelectItem key={d.id} value={d.id}>
                      {d.name}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
              {devices.length === 0 && !error && (
                <p className="text-xs text-muted-foreground">{t("settings.deviceEnroll.noDevices")}</p>
              )}
            </div>
          )}

          {session?.state === "waiting" && (
            <div className="flex items-start gap-3">
              <Loader2 className="h-5 w-5 animate-spin text-blue-400 shrink-0" />
              <p className="text-sm">
                {t("settings.deviceEnroll.sayWakeWord", { device: session.device_name })}{" "}
                <span className="text-muted-foreground tabular-nums">
                  {t("settings.deviceEnroll.secondsLeft", { count: session.expires_in ?? 0 })}
                </span>
              </p>
            </div>
          )}

          {(session?.state === "recording" || session?.state === "testing" || session?.state === "saving") && (
            <div className="space-y-2">
              <div className="flex items-center justify-between text-sm">
                <span className="text-muted-foreground">
                  {session.state === "recording"
                    ? t("settings.deviceEnroll.recording")
                    : session.state === "testing"
                    ? t("settings.deviceEnroll.testing")
                    : t("settings.deviceEnroll.saving")}
                </span>
                <span className="tabular-nums" data-testid="device-enroll-progress">
                  {session.state === "recording" ? `${step}/${total}` : `${total}/${total}`}
                </span>
              </div>
              <Progress
                value={(session.state === "recording" ? step / total : 1) * 100}
                className="h-2 bg-muted"
              />
              {session.state === "recording" && session.sentence && (
                <p className="rounded-md bg-muted/40 p-3 text-sm italic">„{session.sentence}“</p>
              )}
            </div>
          )}

          {session?.state === "done" && r && (
            <div className="space-y-3" data-testid="device-enroll-result">
              <div className="flex items-center gap-2">
                <Check className="h-5 w-5 text-emerald-400" />
                <p className="text-sm">{t("settings.deviceEnroll.saved")}</p>
              </div>
              <dl className="grid grid-cols-2 gap-x-3 gap-y-1 text-sm">
                <dt className="text-muted-foreground">{t("settings.deviceEnroll.result.score")}</dt>
                <dd className="tabular-nums">{r.score.toFixed(2)}</dd>
                <dt className="text-muted-foreground">{t("settings.deviceEnroll.result.second")}</dt>
                <dd className="tabular-nums">
                  {r.second_score === null ? t("settings.deviceEnroll.result.none") : r.second_score.toFixed(2)}
                </dd>
                <dt className="text-muted-foreground">{t("settings.deviceEnroll.result.threshold")}</dt>
                <dd className="tabular-nums">{r.threshold.toFixed(2)}</dd>
                <dt className="text-muted-foreground">{t("settings.deviceEnroll.result.recognized")}</dt>
                <dd>{r.recognized ? t("settings.deviceEnroll.result.yes") : t("settings.deviceEnroll.result.no")}</dd>
              </dl>
              {!r.recognized && (
                <p className="text-sm text-amber-400">{t("settings.deviceEnroll.result.hintNotRecognized")}</p>
              )}
            </div>
          )}

          {session?.state === "done" && !r && (
            <p className="text-sm">{t("settings.deviceEnroll.saved")}</p>
          )}

          {session?.state === "aborted" && (
            <div className="flex items-start gap-2" data-testid="device-enroll-aborted">
              <X className="h-5 w-5 text-red-400 shrink-0" />
              <p className="text-sm">
                {t(`settings.deviceEnroll.reasons.${session.reason ?? "error"}`, {
                  defaultValue: t("settings.deviceEnroll.reasons.error"),
                })}{" "}
                {t("settings.deviceEnroll.nothingSaved")}
              </p>
            </div>
          )}

          {error && (
            <p role="alert" className="text-sm text-red-400">
              {error}
            </p>
          )}
        </div>

        <DialogFooter className="gap-2 sm:gap-0">
          {!session && (
            <Button
              onClick={handleStart}
              disabled={!deviceId || starting}
              className="bg-blue-600 hover:bg-blue-500 text-white disabled:opacity-50"
            >
              {t("settings.deviceEnroll.start")}
            </Button>
          )}
          {active && (
            <Button variant="ghost" onClick={handleCancel} className="text-foreground hover:bg-accent">
              {t("settings.deviceEnroll.cancel")}
            </Button>
          )}
          {ended && (
            <>
              {session?.state === "aborted" && (
                <Button variant="ghost" onClick={() => { setSession(null); finishedRef.current = false; }} className="text-foreground hover:bg-accent">
                  {t("settings.deviceEnroll.retry")}
                </Button>
              )}
              <Button onClick={() => handleOpenChange(false)} className="bg-blue-600 hover:bg-blue-500 text-white">
                {t("settings.voiceEnroll.done")}
              </Button>
            </>
          )}
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
