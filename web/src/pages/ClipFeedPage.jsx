import { useCallback, useEffect, useRef, useState } from "react";
import CommentPanel from "../CommentPanel.jsx";
import ClipSlide from "../components/ClipSlide.jsx";
import MuteButton from "../components/MuteButton.jsx";
import { getClips } from "../data/videos.js";
import "../styles/feed.css";

const IP_HASHING_LIVE = false; // TODO: flip to true only when IP hashing and the 24-hour purge are deployed.
const COMMENT_HELP_COPY = {
  title: "How comments work here",
  introduction:
    "There are no accounts. Your browser keeps a private key on this device, and only that key can delete your comments. The site never receives it.",
  bullets: [
    {
      label: "Delete a comment:",
      text: "use the same browser; a Delete button appears on your own comments.",
    },
    {
      label: "Delete from another device, or after clearing browser data:",
      text: 'save your recovery code first (see "Recovery code" below the comments). Anyone with the code can delete all your comments, so keep it private. If you lose it, the site owner can still remove a comment on request.',
    },
    {
      label: "Your name and comment are public.",
      text: "Pick a name that doesn't identify you if you prefer.",
    },
    {
      label: "Spam protection:",
      text: "your IP address is never stored in readable form. A scrambled version limits spam and is erased after 24 hours.",
      gated: true,
    },
  ],
};

export default function ClipFeedPage() {
  const [clips, setClips] = useState([]);
  const [loading, setLoading] = useState(true);
  const [commentClip, setCommentClip] = useState(null);
  const [commentFormOpen, setCommentFormOpen] = useState(false);
  const [commentHelpOpen, setCommentHelpOpen] = useState(false);
  const [muted, setMuted] = useState(true);
  const [erroredClips, setErroredClips] = useState(() => new Set());
  const videoRefs = useRef(new Map());
  const commentsTriggerRef = useRef(null);
  const sheetCloseRef = useRef(null);
  const commentHelpRegionRef = useRef(null);
  const commentHelpButtonRef = useRef(null);

  useEffect(() => {
    document.body.classList.add("feed-page-active");
    getClips()
      .then(setClips)
      .finally(() => setLoading(false));
    return () => document.body.classList.remove("feed-page-active");
  }, []);

  useEffect(() => {
    if (!commentClip) return undefined;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    return () => {
      document.body.style.overflow = previousOverflow;
    };
  }, [commentClip]);

  useEffect(() => {
    if (!commentHelpOpen) return undefined;

    function closeHelpOnOutsideClick(event) {
      if (!commentHelpRegionRef.current?.contains(event.target)) {
        setCommentHelpOpen(false);
      }
    }

    function closeHelpOnEscape(event) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      event.stopPropagation();
      setCommentHelpOpen(false);
      window.requestAnimationFrame(() => commentHelpButtonRef.current?.focus());
    }

    document.addEventListener("pointerdown", closeHelpOnOutsideClick);
    window.addEventListener("keydown", closeHelpOnEscape, true);
    return () => {
      document.removeEventListener("pointerdown", closeHelpOnOutsideClick);
      window.removeEventListener("keydown", closeHelpOnEscape, true);
    };
  }, [commentHelpOpen]);

  useEffect(() => {
    if (!commentClip) return undefined;

    const focusFrame = window.requestAnimationFrame(() => sheetCloseRef.current?.focus());
    function handleKeyDown(event) {
      if (event.key !== "Escape") return;
      event.preventDefault();
      setCommentHelpOpen(false);
      setCommentClip(null);
      window.requestAnimationFrame(() => commentsTriggerRef.current?.focus());
    }

    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [commentClip]);

  useEffect(() => {
    if (clips.length === 0) return undefined;

    const observer = new IntersectionObserver(
      (entries) => {
        const mostVisible = entries
          .filter(
            (entry) => entry.isIntersecting && entry.intersectionRatio >= 0.6,
          )
          .sort((a, b) => b.intersectionRatio - a.intersectionRatio)[0];

        if (!mostVisible) {
          videoRefs.current.forEach((video) => {
            video.pause();
            video.currentTime = 0;
          });
          return;
        }
        const clipId = mostVisible.target.getAttribute("data-clip-id");
        videoRefs.current.forEach((video, id) => {
          if (id === clipId && !erroredClips.has(id) && !video.error) {
            video.muted = muted;
            video.play().catch((error) => {
              if (error.name !== "AbortError") {
                console.error("Could not play clip video.", error);
              }
            });
          } else {
            video.pause();
            video.currentTime = 0;
          }
        });
      },
      { threshold: 0.6 },
    );

    document.querySelectorAll(".feed-slide-shell").forEach((slide) => observer.observe(slide));
    return () => observer.disconnect();
  }, [clips, erroredClips, muted]);

  const setVideoRef = useCallback((clipId, video) => {
    if (video) videoRefs.current.set(clipId, video);
    else videoRefs.current.delete(clipId);
  }, []);

  function toggleVideo(clipId) {
    const video = videoRefs.current.get(clipId);
    if (!video || erroredClips.has(clipId) || video.error) return;

    if (video.paused) {
      video.play().catch((error) => {
        if (error.name !== "AbortError") {
          console.error("Could not play clip video.", error);
        }
      });
    } else {
      video.pause();
    }
  }

  function toggleMuted() {
    const nextMuted = !muted;
    videoRefs.current.forEach((video) => {
      video.muted = nextMuted;
    });
    setMuted(nextMuted);
  }

  function markVideoError(clipId) {
    setErroredClips((current) => new Set(current).add(clipId));
  }

  function openComments(clip, event) {
    commentsTriggerRef.current = event.currentTarget;
    setCommentFormOpen(false);
    setCommentHelpOpen(false);
    setCommentClip(clip);
  }

  function closeComments() {
    setCommentHelpOpen(false);
    setCommentClip(null);
    window.requestAnimationFrame(() => commentsTriggerRef.current?.focus());
  }

  return (
    <main className="feed-page">
      <div className="feed-scroller">
        {loading ? (
          <p className="feed-state">Loading clips...</p>
        ) : clips.length === 0 ? (
          <p className="feed-state">No clips found.</p>
        ) : (
          clips.map((clip) => (
            <div
              className="feed-slide-shell"
              data-clip-id={clip.id}
              key={clip.id}
            >
              <ClipSlide
                clip={clip}
                videoRef={(video) => setVideoRef(clip.id, video)}
                onVideoClick={() => toggleVideo(clip.id)}
                onCommentClick={(event) => openComments(clip, event)}
                onVideoError={() => markVideoError(clip.id)}
              />
              {erroredClips.has(clip.id) && (
                <div className="feed-error-placeholder">
                  {clip.title && <strong>{clip.title}</strong>}
                  <span>video not found</span>
                </div>
              )}
            </div>
          ))
        )}
      </div>
      <MuteButton muted={muted} onToggle={toggleMuted} />
      {commentClip && (
        <div
          className="feed-sheet-backdrop"
          onClick={(event) => {
            if (event.target === event.currentTarget) closeComments();
          }}
        >
          <section
            className="feed-comment-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="feed-sheet-title"
          >
            <div className="feed-sheet-handle" aria-hidden="true" />
            <header className="feed-sheet-header">
              <h2 className="feed-sheet-title" id="feed-sheet-title">
                {commentClip.title ? `Comments: ${commentClip.title}` : "Comments"}
              </h2>
              <div
                className="feed-sheet-help-control"
                ref={commentHelpRegionRef}
              >
                <button
                  ref={commentHelpButtonRef}
                  className="feed-sheet-help"
                  type="button"
                  aria-label="Help about comments"
                  aria-expanded={commentHelpOpen}
                  aria-controls="feed-comment-help"
                  onClick={() => setCommentHelpOpen((open) => !open)}
                >
                  ?
                </button>
                <div
                  className="feed-comment-help-popover"
                  id="feed-comment-help"
                  aria-labelledby="feed-comment-help-title"
                  hidden={!commentHelpOpen}
                >
                  <h3 id="feed-comment-help-title">
                    {COMMENT_HELP_COPY.title}
                  </h3>
                  <p>{COMMENT_HELP_COPY.introduction}</p>
                  <ul>
                    {COMMENT_HELP_COPY.bullets
                      .filter((bullet) => !bullet.gated || IP_HASHING_LIVE)
                      .map((bullet) => (
                        <li key={bullet.label}>
                          <strong>{bullet.label}</strong> {bullet.text}
                        </li>
                      ))}
                  </ul>
                </div>
              </div>
              <button
                ref={sheetCloseRef}
                className="feed-sheet-close"
                type="button"
                onClick={closeComments}
                aria-label="Close comments"
              >
                Close
              </button>
            </header>
            <div className="feed-comment-content">
              <button
                className="feed-comment-toggle"
                type="button"
                onClick={() => setCommentFormOpen((open) => !open)}
                aria-expanded={commentFormOpen}
              >
                {commentFormOpen ? "Hide form" : "Add a comment"}
              </button>
              <CommentPanel
                clipId={commentClip.id}
                formOpen={commentFormOpen}
              />
            </div>
          </section>
        </div>
      )}
    </main>
  );
}
