export default function ClipSlide({
  clip,
  videoRef,
  onVideoClick,
  onCommentClick,
  onVideoError,
}) {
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
        aria-label={clip.title}
      />
      <div className="feed-slide-overlay">
        <h2 className="feed-slide-title">{clip.title}</h2>
        <nav className="feed-slide-actions" aria-label={`${clip.title} actions`}>
          <a className="feed-action-link" href="/video">
            Full video
          </a>
          <button
            className="feed-action-button"
            type="button"
            onClick={onCommentClick}
          >
            Comments
          </button>
        </nav>
      </div>
    </article>
  );
}
