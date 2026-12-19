import { useEffect, useState } from "react";
import { Link } from "react-router-dom";
import { getFullVideo } from "../data/videos.js";
import "../styles/feed.css";

export default function FullVideoPage() {
  const [video, setVideo] = useState(null);
  const [loading, setLoading] = useState(true);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    document.body.classList.add("fullvideo-page-active");
    getFullVideo()
      .then(setVideo)
      .catch((error) => {
        console.error("Could not load full video.", error);
        setVideo(null);
      })
      .finally(() => setLoading(false));
    return () => document.body.classList.remove("fullvideo-page-active");
  }, []);

  return (
    <main className="fullvideo-page">
      <header className="fullvideo-header">
        <Link className="fullvideo-back-link" to="/clips">
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M19 12H5m6 6-6-6 6-6" />
          </svg>
          <span>Back to clips</span>
        </Link>
      </header>
      <section className="fullvideo-content" aria-labelledby="fullvideo-title">
        <div className="fullvideo-copy">
          <h1 className="fullvideo-title" id="fullvideo-title">
            {video?.title ?? "Full video"}
          </h1>
          <p className="fullvideo-subtitle">A full-length documentary.</p>
        </div>
        <div className="fullvideo-player-container">
          {loading ? (
            <div className="fullvideo-placeholder" role="status">
              <span>Loading video...</span>
            </div>
          ) : video?.url && !hasError ? (
            <video
              className="fullvideo-player"
              src={video.url}
              controls
              playsInline
              onError={() => setHasError(true)}
            />
          ) : (
            <div className="fullvideo-placeholder">
              <strong>Full cut soon!</strong>
              <span>Check back later.</span>
            </div>
          )}
        </div>
      </section>
    </main>
  );
}
