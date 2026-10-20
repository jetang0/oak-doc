export default function MuteButton({ muted, onToggle }) {
  return (
    <button
      className="feed-mute-button"
      type="button"
      aria-label={muted ? "Unmute videos" : "Mute videos"}
      aria-pressed={!muted}
      onClick={onToggle}
    >
      {muted ? "Unmute" : "Mute"}
    </button>
  );
}
