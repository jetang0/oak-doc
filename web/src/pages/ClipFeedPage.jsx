import { useCallback, useEffect, useRef, useState } from "react";
import CommentPanel from "../CommentPanel.jsx";
import ClipSlide from "../components/ClipSlide.jsx";
import MuteButton from "../components/MuteButton.jsx";
import { getClips } from "../data/videos.js";
import "../styles/feed.css";

export default function ClipFeedPage() {
  const [clips, setClips] = useState([]);
  const [loading, setLoading] = useState(true);
  const [commentClip, setCommentClip] = useState(null);
  const [commentFormOpen, setCommentFormOpen] = useState(false);
  const [muted, setMuted] = useState(true);
  const [erroredClips, setErroredClips] = useState(() => new Set());
  const videoRefs = useRef(new Map());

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

  function openComments(clip) {
    setCommentFormOpen(false);
    setCommentClip(clip);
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
                onCommentClick={() => openComments(clip)}
                onVideoError={() => markVideoError(clip.id)}
              />
              {erroredClips.has(clip.id) && (
                <div className="feed-error-placeholder">
                  <strong>{clip.title}</strong>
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
            if (event.target === event.currentTarget) setCommentClip(null);
          }}
        >
          <section
            className="feed-comment-sheet"
            role="dialog"
            aria-modal="true"
            aria-labelledby="feed-sheet-title"
          >
            <header className="feed-sheet-header">
              <h2 className="feed-sheet-title" id="feed-sheet-title">
                Comments: {commentClip.title}
              </h2>
              <button
                className="feed-sheet-close"
                type="button"
                onClick={() => setCommentClip(null)}
                aria-label="Close comments"
              >
                Close
              </button>
            </header>
            <div className="feed-comment-content">
              <button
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
