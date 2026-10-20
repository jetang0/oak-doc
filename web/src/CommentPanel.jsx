import { useEffect, useState } from "react";

const API = import.meta.env.VITE_API_URL;

export default function CommentPanel({ clipId, formOpen = true }) {
  const [comments, setComments] = useState([]);
  const [name, setName] = useState("");
  const [body, setBody] = useState("");
  const [token, setToken] = useState(null);
  const [error, setError] = useState("");

  async function load() {
    const res = await fetch(`${API}/clips/${clipId}/comments`);
    if (res.ok) setComments(await res.json());
  }

  useEffect(() => { load(); }, [clipId]);

  async function submit(e) {
    e.preventDefault();
    setError("");
    const res = await fetch(`${API}/comments`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ clip_id: clipId, display_name: name, body }),
    });
    if (!res.ok) {
      setError("Could not post your comment.");
      return;
    }
    const data = await res.json();
    setToken(data.token);
    try {
      localStorage.setItem(`token:${data.id}`, data.token);
    } catch {}
    setBody("");
    load();
  }

  return (
    <div>
      <ul>
        {comments.map((c) => (
          <li key={c.id}><strong>{c.display_name}</strong> {c.body}</li>
        ))}
      </ul>
      {comments.length === 0 && <p>No comments yet.</p>}
      {formOpen && (
        <form onSubmit={submit}>
          <input value={name} onChange={(e) => setName(e.target.value)}
                 placeholder="Display name" maxLength={40} required />
          <input value={body} onChange={(e) => setBody(e.target.value)}
                 placeholder="Add a comment" maxLength={1000} required />
          <button type="submit">Post</button>
        </form>
      )}
      {error && <p>{error}</p>}
      {token && (
        <div role="dialog">
          <p>Save this deletion token. It is shown only once:</p>
          <code>{token}</code>
          <button onClick={() => navigator.clipboard.writeText(token)}>Copy</button>
          <button onClick={() => setToken(null)}>Done</button>
        </div>
      )}
    </div>
  );
}