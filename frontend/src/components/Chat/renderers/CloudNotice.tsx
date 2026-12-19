"use client";

import { Cloud } from "lucide-react";
import { useTranslation } from "react-i18next";

/** PROJ-135: hint below an answer that used results from a cloud service. */
export function CloudNotice() {
  const { t } = useTranslation();
  return (
    <p className="flex items-center gap-1.5 px-4 pb-1 text-xs text-muted-foreground">
      <Cloud className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      {t("chat.step.cloudNotice")}
    </p>
  );
}
