"use client";

import { useEffect, useRef, useState } from "react";
import { getToken } from "@/services/auth";
import { Skeleton } from "@/components/ui/skeleton";
import { FileText } from "lucide-react";

interface ThumbnailImageProps {
  /** Source id (PROJ-128): thumbnail from alice-search-tools. */
  sourceId?: string;
  /** Legacy Weaviate UUID of older conversations: thumbnail from the old route (until PROJ-142). */
  uuid?: string;
  alt: string;
  className?: string;
}

export function ThumbnailImage({ sourceId, uuid, alt, className = "" }: ThumbnailImageProps) {
  const thumbUrl = sourceId
    ? `/api/search/thumbnail/${encodeURIComponent(sourceId)}`
    : uuid
      ? `/api/dms/thumbnail/${encodeURIComponent(uuid)}`
      : null;
  const [src, setSrc] = useState<string | null>(null);
  const [error, setError] = useState(false);
  const objectUrlRef = useRef<string | null>(null);

  useEffect(() => {
    let cancelled = false;

    async function load() {
      const token = getToken();
      if (!token) return;
      if (!thumbUrl) {
        setError(true);
        return;
      }

      try {
        const res = await fetch(thumbUrl, {
          headers: { Authorization: `Bearer ${token}` },
        });
        if (cancelled) return;
        if (!res.ok) {
          if (!cancelled) setError(true);
          return;
        }
        const blob = await res.blob();
        if (cancelled) return;
        const url = URL.createObjectURL(blob);
        objectUrlRef.current = url;
        setSrc(url);
      } catch {
        if (!cancelled) setError(true);
      }
    }

    load();

    return () => {
      cancelled = true;
      if (objectUrlRef.current) {
        URL.revokeObjectURL(objectUrlRef.current);
        objectUrlRef.current = null;
      }
    };
  }, [thumbUrl]);

  if (error) {
    return (
      <div className={`flex items-center justify-center bg-muted ${className}`}>
        <FileText className="w-12 h-12 text-muted-foreground" />
      </div>
    );
  }

  if (!src) {
    return <Skeleton className={`bg-muted ${className}`} />;
  }

  return (
    <img
      src={src}
      alt={alt}
      className={`object-cover ${className}`}
      draggable={false}
    />
  );
}
