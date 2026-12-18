"use client";

import { useCallback, useEffect, useState } from "react";
import { AlertCircle, Eye, EyeOff, Pencil, Plus, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Alert, AlertDescription } from "@/components/ui/alert";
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
import { Dialog, DialogContent, DialogDescription, DialogHeader, DialogTitle } from "@/components/ui/dialog";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { EtlError, pdfPasswordsApi, type PdfPasswordEntry } from "@/services/etlApi";

const MAX_PASSWORD = 256;
const MAX_LABEL = 100;

/** PROJ-155: list of PDF passwords below the watched folders (tab "DMS"). */
export function PdfPasswordsSection() {
  const { t } = useTranslation();
  const [items, setItems] = useState<PdfPasswordEntry[] | null>(null);
  const [keyOk, setKeyOk] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [revealed, setRevealed] = useState<Record<number, string>>({});
  const [editing, setEditing] = useState<PdfPasswordEntry | "new" | null>(null);
  const [deleting, setDeleting] = useState<PdfPasswordEntry | null>(null);

  const load = useCallback(async () => {
    try {
      const res = await pdfPasswordsApi.list();
      setItems(res.items);
      setKeyOk(res.key_ok);
      setError(null);
    } catch {
      setError(t("settings.dms.pdfPasswords.loadError"));
      setItems([]);
    }
  }, [t]);

  useEffect(() => {
    void load();
  }, [load]);

  // Jump target of the link in the ETL status view (#pdf-passwords)
  useEffect(() => {
    if (items !== null && window.location.hash === "#pdf-passwords") {
      document.getElementById("pdf-passwords")?.scrollIntoView();
    }
  }, [items]);

  async function toggleReveal(entry: PdfPasswordEntry) {
    if (revealed[entry.id] !== undefined) {
      setRevealed(({ [entry.id]: _drop, ...rest }) => rest);
      return;
    }
    try {
      const res = await pdfPasswordsApi.reveal(entry.id);
      setRevealed((r) => ({ ...r, [entry.id]: res.password }));
    } catch (err) {
      setError(
        err instanceof EtlError && err.code === "pdf_key_unavailable"
          ? t("settings.dms.pdfPasswords.keyError")
          : t("settings.dms.pdfPasswords.revealError"),
      );
    }
  }

  async function confirmDelete(entry: PdfPasswordEntry) {
    try {
      await pdfPasswordsApi.remove(entry.id);
      setDeleting(null);
      setRevealed(({ [entry.id]: _drop, ...rest }) => rest);
      await load();
    } catch {
      setDeleting(null);
      setError(t("settings.dms.pdfPasswords.deleteError"));
    }
  }

  return (
    <section id="pdf-passwords" className="space-y-4 pt-8" data-testid="pdf-passwords">
      <div className="flex items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-foreground">{t("settings.dms.pdfPasswords.title")}</h2>
          <p className="text-sm text-muted-foreground">{t("settings.dms.pdfPasswords.intro")}</p>
        </div>
        <Button size="sm" className="gap-1.5 bg-blue-600 hover:bg-blue-700 text-white" onClick={() => setEditing("new")}>
          <Plus className="h-4 w-4" />
          {t("settings.dms.pdfPasswords.add")}
        </Button>
      </div>

      {(error || !keyOk) && (
        <Alert variant="destructive" className="bg-red-900/30 border-red-800">
          <AlertCircle className="h-4 w-4" />
          <AlertDescription>{!keyOk ? t("settings.dms.pdfPasswords.keyError") : error}</AlertDescription>
        </Alert>
      )}

      {items !== null && items.length === 0 ? (
        <div className="rounded-lg border border-border bg-card p-8 text-center">
          <p className="text-muted-foreground">{t("settings.dms.pdfPasswords.emptyTitle")}</p>
          <p className="mt-1 text-sm text-muted-foreground">{t("settings.dms.pdfPasswords.emptyDesc")}</p>
        </div>
      ) : (
        items !== null && (
          <div className="overflow-x-auto rounded-lg border border-border bg-card">
            <table className="w-full text-sm">
              <thead>
                <tr className="border-b border-border text-left text-muted-foreground">
                  <th className="p-3">{t("settings.dms.pdfPasswords.table.label")}</th>
                  <th className="p-3">{t("settings.dms.pdfPasswords.table.password")}</th>
                  <th className="p-3">{t("settings.dms.pdfPasswords.table.decrypted")}</th>
                  <th className="p-3 text-right">{t("settings.dms.pdfPasswords.table.actions")}</th>
                </tr>
              </thead>
              <tbody>
                {items.map((e) => (
                  <tr key={e.id} className="border-b border-border last:border-0" data-testid={`pdf-pw-${e.id}`}>
                    <td className="p-3">{e.label ?? <span className="text-muted-foreground">{t("settings.dms.pdfPasswords.noLabel")}</span>}</td>
                    <td className="p-3 font-mono">
                      <span data-testid="pdf-pw-value" className="whitespace-pre break-all">
                        {revealed[e.id] !== undefined ? revealed[e.id] : "••••••"}
                      </span>
                    </td>
                    <td className="p-3">{e.decrypted_count}</td>
                    <td className="p-3">
                      <div className="flex justify-end gap-1">
                        <Button
                          variant="ghost"
                          size="icon"
                          onClick={() => toggleReveal(e)}
                          aria-label={revealed[e.id] !== undefined ? t("settings.dms.pdfPasswords.hide") : t("settings.dms.pdfPasswords.show")}
                        >
                          {revealed[e.id] !== undefined ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
                        </Button>
                        <Button variant="ghost" size="icon" onClick={() => setEditing(e)} aria-label={t("settings.dms.pdfPasswords.edit")}>
                          <Pencil className="h-4 w-4" />
                        </Button>
                        <Button variant="ghost" size="icon" onClick={() => setDeleting(e)} aria-label={t("settings.dms.pdfPasswords.remove")}>
                          <Trash2 className="h-4 w-4" />
                        </Button>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )
      )}

      {editing !== null && (
        <PasswordDialog
          entry={editing === "new" ? null : editing}
          onClose={() => setEditing(null)}
          onSaved={async () => {
            setEditing(null);
            setRevealed({});
            await load();
          }}
        />
      )}

      {deleting && (
        <AlertDialog open onOpenChange={(o) => !o && setDeleting(null)}>
          <AlertDialogContent className="bg-card border-border text-foreground">
            <AlertDialogHeader>
              <AlertDialogTitle>{t("settings.dms.pdfPasswords.deleteDialog.title")}</AlertDialogTitle>
              <AlertDialogDescription className="text-muted-foreground">
                {t("settings.dms.pdfPasswords.deleteDialog.desc", {
                  label: deleting.label ?? t("settings.dms.pdfPasswords.noLabel"),
                })}
                {deleting.decrypted_count > 0 && (
                  <span className="mt-2 block">
                    {t("settings.dms.pdfPasswords.deleteDialog.descUsed", { count: deleting.decrypted_count })}
                  </span>
                )}
              </AlertDialogDescription>
            </AlertDialogHeader>
            <AlertDialogFooter>
              <AlertDialogCancel className="bg-transparent border-border text-foreground hover:bg-accent hover:text-foreground">
                {t("common.cancel")}
              </AlertDialogCancel>
              <AlertDialogAction onClick={() => confirmDelete(deleting)} className="bg-red-600 hover:bg-red-700 text-white">
                {t("common.delete")}
              </AlertDialogAction>
            </AlertDialogFooter>
          </AlertDialogContent>
        </AlertDialog>
      )}
    </section>
  );
}

function PasswordDialog({
  entry,
  onClose,
  onSaved,
}: {
  entry: PdfPasswordEntry | null;
  onClose: () => void;
  onSaved: () => Promise<void>;
}) {
  const { t } = useTranslation();
  const [password, setPassword] = useState("");
  const [label, setLabel] = useState(entry?.label ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(ev: React.FormEvent) {
    ev.preventDefault();
    setError(null);
    // The password is used exactly as typed: no trimming.
    if (entry === null && password.length === 0) return setError(t("settings.dms.pdfPasswords.passwordEmpty"));
    if (password.length > MAX_PASSWORD) return setError(t("settings.dms.pdfPasswords.passwordTooLong"));
    if (label.trim().length > MAX_LABEL) return setError(t("settings.dms.pdfPasswords.labelTooLong"));
    setBusy(true);
    try {
      if (entry === null) {
        await pdfPasswordsApi.create(password, label.trim() || null);
      } else {
        const changes: { password?: string; label?: string | null } = {};
        if (password.length > 0) changes.password = password; // empty = keep the old password
        if ((label.trim() || null) !== entry.label) changes.label = label.trim() || null;
        if (Object.keys(changes).length > 0) await pdfPasswordsApi.update(entry.id, changes);
      }
      await onSaved();
    } catch (err) {
      if (err instanceof EtlError && err.code === "duplicate") {
        const existing = err.body.label as string | null | undefined;
        setError(
          existing
            ? t("settings.dms.pdfPasswords.duplicateWithLabel", { label: existing })
            : t("settings.dms.pdfPasswords.duplicate"),
        );
      } else if (err instanceof EtlError && err.code === "pdf_key_unavailable") {
        setError(t("settings.dms.pdfPasswords.keyError"));
      } else if (err instanceof EtlError && err.code === "invalid") {
        setError(err.message);
      } else {
        setError(t("settings.dms.pdfPasswords.saveError"));
      }
    } finally {
      setBusy(false);
    }
  }

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent className="bg-card border-border text-foreground sm:max-w-md">
        <DialogHeader>
          <DialogTitle>
            {entry ? t("settings.dms.pdfPasswords.dialog.editTitle") : t("settings.dms.pdfPasswords.dialog.addTitle")}
          </DialogTitle>
          <DialogDescription className="text-muted-foreground">{t("settings.dms.pdfPasswords.dialog.desc")}</DialogDescription>
        </DialogHeader>
        <form onSubmit={submit} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="pdf-pw-password">{t("settings.dms.pdfPasswords.dialog.passwordLabel")}</Label>
            <Input
              id="pdf-pw-password"
              type="text"
              autoComplete="off"
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="font-mono"
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="pdf-pw-label">{t("settings.dms.pdfPasswords.dialog.labelLabel")}</Label>
            <Input
              id="pdf-pw-label"
              value={label}
              placeholder={t("settings.dms.pdfPasswords.dialog.labelPlaceholder")}
              onChange={(e) => setLabel(e.target.value)}
            />
          </div>
          {error && (
            <p role="alert" className="text-sm text-red-400">
              {error}
            </p>
          )}
          <div className="flex justify-end gap-2">
            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
              {t("common.cancel")}
            </Button>
            <Button type="submit" disabled={busy} className="bg-blue-600 hover:bg-blue-700 text-white">
              {busy ? t("common.saving") : t("common.save")}
            </Button>
          </div>
        </form>
      </DialogContent>
    </Dialog>
  );
}
