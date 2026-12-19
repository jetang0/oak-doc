import { useRef, useState } from "react";
import useLike from "../hooks/useLike.js";

const compactCount = new Intl.NumberFormat(undefined, {
  notation: "compact",
  maximumFractionDigits: 1,
});

export default function ClipSlide({
  clip,
  videoRef,
  onVideoClick,
  onCommentClick,
  onVideoError,
}) {
  const clipTitle = clip.title?.trim();
  const { liked, count, toggle } = useLike(clip.id, clip.likes);
  const [floatingHearts, setFloatingHearts] = useState([]);
  const nextHeartId = useRef(0);

  function toggleLike() {
    const isLiking = !liked;
    toggle();
    const reducedMotion =
      typeof window !== "undefined" &&
      window.matchMedia?.("(prefers-reduced-motion: reduce)").matches;
    if (
      isLiking &&
      !reducedMotion
    ) {
      const heart = {
        id: nextHeartId.current++,
        drift: Math.round(Math.random() * 36 - 18),
      };
      setFloatingHearts((hearts) => [...hearts, heart]);
    }
  }

  function removeFloatingHeart(id) {
    setFloatingHearts((hearts) => hearts.filter((heart) => heart.id !== id));
  }

  return (
    <article className="feed-slide">
      <video
        ref={videoRef}
        className="feed-video"
        src={clip.video_url}
        loop
        muted
        playsInline
        preload="metadata"
        onClick={onVideoClick}
        onError={onVideoError}
        aria-label={clipTitle || "Video clip"}
      />
      <div className="feed-slide-overlay">
        <div className="feed-slide-copy">
          {clipTitle && <h2 className="feed-slide-title">{clipTitle}</h2>}
          {clip.caption && <p className="feed-slide-caption">{clip.caption}</p>}
        </div>
        <nav
          className="feed-slide-actions"
          aria-label={clipTitle ? `${clipTitle} actions` : "Clip actions"}
        >
          <div className="feed-action-group">
            <button
              className="feed-like-button"
              type="button"
              aria-label={`${liked ? "Unlike clip" : "Like clip"}, ${count} ${count === 1 ? "like" : "likes"}`}
              aria-pressed={liked}
              onClick={toggleLike}
            >
              <svg viewBox="0 0 24 24" aria-hidden="true">
                <path d="M20.8 4.6a5.5 5.5 0 0 0-7.8 0L12 5.7l-1.1-1.1a5.5 5.5 0 0 0-7.8 7.8l1.1 1.1L12 21l7.8-7.5 1.1-1.1a5.5 5.5 0 0 0-.1-7.8Z" />
              </svg>
              {floatingHearts.map((heart) => (
                <span
                  key={heart.id}
                  className="feed-floating-heart"
                  style={{ "--heart-drift": `${heart.drift}px` }}
                  aria-hidden="true"
                  onAnimationEnd={() => removeFloatingHeart(heart.id)}
                >
                  ♥
                </span>
              ))}
            </button>
            <span className="feed-action-count" aria-hidden="true">
              {compactCount.format(count)}
            </span>
          </div>
          <button
            className="feed-action-button"
            type="button"
            aria-label="Comments"
            onClick={onCommentClick}
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M20 11.5a7.5 7.5 0 0 1-7.5 7.5H6l-3 2v-5.5a7.5 7.5 0 1 1 17-4Z" />
            </svg>
          </button>
          <a
            className="feed-action-button feed-full-video-link"
            href="/video"
            aria-label="Watch full video"
          >
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M2.5 2.5h13v19h-13zM15.5 9l6-3.5v13l-6-3.5zM6 2.5v3.5m5-3.5v3.5m-5 10v3.5m5-3.5v3.5" />
            </svg>
          </a>
        </nav>
      </div>
    </article>
  );
}
