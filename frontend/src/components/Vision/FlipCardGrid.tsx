"use client";

import { useState } from "react";
import { visionKey, type VisionResult } from "@/services/api";
import { FlipCard, type CardFace } from "./FlipCard";

interface FlipCardGridProps {
  results: VisionResult[];
}

export function FlipCardGrid({ results }: FlipCardGridProps) {
  // Track the active face per card (keyed by source id / legacy uuid)
  const [faces, setFaces] = useState<Record<string, CardFace>>({});

  const setFace = (uuid: string, face: CardFace) => {
    setFaces((prev) => ({ ...prev, [uuid]: face }));
  };

  return (
    <div
      className={`
        grid gap-3 p-3
        grid-cols-1
        sm:grid-cols-2
        lg:grid-cols-[repeat(auto-fill,minmax(min(420px,100%),1fr))]
      `}
    >
      {results.map((result) => (
        <FlipCard
          key={visionKey(result)}
          result={result}
          face={faces[visionKey(result)] ?? "front"}
          onFaceChange={(face) => setFace(visionKey(result), face)}
        />
      ))}
    </div>
  );
}
