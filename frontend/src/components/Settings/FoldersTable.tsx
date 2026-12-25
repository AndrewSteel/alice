"use client";

import { Pencil, Trash2 } from "lucide-react";
import { useTranslation } from "react-i18next";
import { Button } from "@/components/ui/button";
import { Switch } from "@/components/ui/switch";
import {
  Table,
  TableBody,
  TableCell,
  TableHead,
  TableHeader,
  TableRow,
} from "@/components/ui/table";
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip";
import { TooltipProvider } from "@/components/ui/tooltip";
import type { DmsFolder } from "@/services/dms";

interface FoldersTableProps {
  folders: DmsFolder[];
  onEdit: (folder: DmsFolder) => void;
  onDelete: (folder: DmsFolder) => void;
  onToggle: (folder: DmsFolder) => void;
}

function truncate(text: string | null, max: number): string {
  if (!text) return "";
  return text.length > max ? text.slice(0, max) + "..." : text;
}

// ---------- Row (Desktop) ----------

interface RowProps {
  folder: DmsFolder;
  onEdit: (folder: DmsFolder) => void;
  onDelete: (folder: DmsFolder) => void;
  onToggle: (folder: DmsFolder) => void;
}

function DesktopRow({ folder, onEdit, onDelete, onToggle }: RowProps) {
  const { t } = useTranslation();

  return (
    <TableRow className="border-border hover:bg-accent/50">
      <TableCell className="text-foreground font-mono text-sm max-w-[300px] truncate">
        {folder.path}
      </TableCell>
      <TableCell className="text-foreground text-sm max-w-[200px]">
        {truncate(folder.description, 60)}
      </TableCell>
      <TableCell className="text-center">
        <Switch
          checked={folder.enabled}
          onCheckedChange={() => onToggle(folder)}
          aria-label={folder.enabled
            ? t("settings.dms.table.disableAria", { path: folder.path })
            : t("settings.dms.table.enableAria", { path: folder.path })}
        />
      </TableCell>
      <TableCell className="text-right">
        <div className="flex items-center justify-end gap-1">
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onEdit(folder)}
                className="h-8 w-8 text-muted-foreground hover:text-foreground"
                aria-label={t("settings.dms.table.editAria", { path: folder.path })}
              >
                <Pencil className="h-4 w-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>{t("settings.dms.table.edit")}</TooltipContent>
          </Tooltip>
          <Tooltip>
            <TooltipTrigger asChild>
              <Button
                variant="ghost"
                size="icon"
                onClick={() => onDelete(folder)}
                className="h-8 w-8 text-muted-foreground hover:text-red-400"
                aria-label={t("settings.dms.table.deleteAria", { path: folder.path })}
              >
                <Trash2 className="h-4 w-4" />
              </Button>
            </TooltipTrigger>
            <TooltipContent>{t("settings.dms.table.delete")}</TooltipContent>
          </Tooltip>
        </div>
      </TableCell>
    </TableRow>
  );
}

// ---------- Row (Mobile) ----------

function MobileRow({ folder, onEdit, onDelete, onToggle }: RowProps) {
  const { t } = useTranslation();

  return (
    <div className="p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <p className="text-sm font-mono text-foreground break-all min-w-0">{folder.path}</p>
        <Switch
          checked={folder.enabled}
          onCheckedChange={() => onToggle(folder)}
          aria-label={folder.enabled
            ? t("settings.dms.table.disableAria", { path: folder.path })
            : t("settings.dms.table.enableAria", { path: folder.path })}
          className="shrink-0"
        />
      </div>
      {folder.description && (
        <p className="text-xs text-muted-foreground truncate">
          {truncate(folder.description, 40)}
        </p>
      )}
      <div className="flex items-center gap-2">
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onEdit(folder)}
          className="h-7 gap-1 text-muted-foreground hover:text-foreground px-2"
        >
          <Pencil className="h-3.5 w-3.5" />
          {t("settings.dms.table.edit")}
        </Button>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onDelete(folder)}
          className="h-7 gap-1 text-muted-foreground hover:text-red-400 px-2"
        >
          <Trash2 className="h-3.5 w-3.5" />
          {t("settings.dms.table.delete")}
        </Button>
      </div>
    </div>
  );
}

// ---------- Main Table Component ----------

export function FoldersTable({ folders, onEdit, onDelete, onToggle }: FoldersTableProps) {
  const { t } = useTranslation();

  return (
    <TooltipProvider>
      <div className="rounded-lg border border-border overflow-hidden">
        {/* Desktop table */}
        <div className="hidden md:block">
          <Table>
            <TableHeader>
              <TableRow className="border-border hover:bg-transparent">
                <TableHead className="text-muted-foreground">{t("settings.dms.table.path")}</TableHead>
                <TableHead className="text-muted-foreground">{t("settings.dms.table.description")}</TableHead>
                <TableHead className="text-muted-foreground text-center">{t("settings.dms.table.status")}</TableHead>
                <TableHead className="text-muted-foreground text-right">{t("settings.dms.table.actions")}</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {folders.map((folder) => (
                <DesktopRow
                  key={folder.id}
                  folder={folder}
                  onEdit={onEdit}
                  onDelete={onDelete}
                  onToggle={onToggle}
                />
              ))}
            </TableBody>
          </Table>
        </div>

        {/* Mobile card list */}
        <div className="md:hidden divide-y divide-border">
          {folders.map((folder) => (
            <MobileRow
              key={folder.id}
              folder={folder}
              onEdit={onEdit}
              onDelete={onDelete}
              onToggle={onToggle}
            />
          ))}
        </div>
      </div>
    </TooltipProvider>
  );
}
