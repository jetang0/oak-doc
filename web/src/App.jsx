import clips from "./clips.json";
import CommentPanel from "./CommentPanel";

export default function App() {
  return (
    <main>
      {clips.map((clip) => (
        <section key={clip.id} style={{ minHeight: "80vh", marginBottom: 32 }}>
          <h2>{clip.title}</h2>
          <CommentPanel clipId={clip.id} />
        </section>
      ))}
    </main>
  );
}