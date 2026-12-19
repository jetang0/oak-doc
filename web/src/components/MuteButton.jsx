export default function MuteButton({ muted, onToggle }) {
  return (
    <button
      className="feed-mute-button"
      type="button"
      aria-label={muted ? "Unmute videos" : "Mute videos"}
      aria-pressed={!muted}
      onClick={onToggle}
    >
      <svg viewBox="0 0 24 24" aria-hidden="true">
        <path d="M3 9v6h4l5 4V5L7 9H3Z" />
        {muted ? (
          <path d="m16 9 5 6m0-6-5 6" />
        ) : (
          <>
            <path d="M16 9a5 5 0 0 1 0 6" />
            <path d="M18.5 6.5a9 9 0 0 1 0 11" />
          </>
        )}
      </svg>
    </button>
  );
}
