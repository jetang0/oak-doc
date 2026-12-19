import { useCallback, useRef, useState } from "react";

const STORAGE_KEY = "oak-doc:liked-clips";

function readLikedClipIds() {
  try {
    const stored = localStorage.getItem(STORAGE_KEY);
    if (!stored) return [];
    const parsed = JSON.parse(stored);
    return Array.isArray(parsed)
      ? parsed.filter((clipId) => typeof clipId === "string")
      : [];
  } catch {
    return [];
  }
}

export default function useLike(clipId, initialCount) {
  const [liked, setLiked] = useState(() => readLikedClipIds().includes(clipId));
  const likedRef = useRef(liked);
  const baseCount = Number(initialCount ?? 0);
  const count = (Number.isFinite(baseCount) ? baseCount : 0) + (liked ? 1 : 0);

  const toggle = useCallback(() => {
    const nextLiked = !likedRef.current;
    likedRef.current = nextLiked;
    setLiked(nextLiked);

    const likedClipIds = new Set(readLikedClipIds());
    if (nextLiked) likedClipIds.add(clipId);
    else likedClipIds.delete(clipId);

    try {
      localStorage.setItem(STORAGE_KEY, JSON.stringify([...likedClipIds]));
    } catch {
      // Storage failures must not prevent the in-memory toggle.
    }
  }, [clipId]);

  return { liked, count, toggle };
}
