import { useEffect, useState } from "react";
import { getFullVideo } from "../data/videos.js";
import "../styles/feed.css";

export default function FullVideoPage() {
  const [video, setVideo] = useState(null);
  const [hasError, setHasError] = useState(false);

  useEffect(() => {
    document.body.classList.add("fullvideo-page-active");
    getFullVideo().then(setVideo);
    return () => document.body.classList.remove("fullvideo-page-active");
  }, []);

  return (
    <main className="fullvideo-page">
      <header className="fullvideo-header">
        <h1 className="fullvideo-title">{video?.title ?? "Loading video..."}</h1>
        <a className="fullvideo-back-link" href="/clips">
          Back to clips
        </a>
      </header>
      <div className="fullvideo-player-container">
        {video && !hasError ? (
          <video
            className="fullvideo-player"
            src={video.url}
            controls
            playsInline
            onError={() => setHasError(true)}
          />
        ) : hasError ? (
          <div className="fullvideo-placeholder">
            <strong>{video?.title}</strong>
            <span>this might be the place where the full documentary will be</span>
          </div>
        ) : null}
      </div>
    </main>
  );
}
