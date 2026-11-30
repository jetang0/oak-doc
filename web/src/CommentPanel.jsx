import { useCallback, useEffect, useLayoutEffect, useRef, useState } from "react";
import {
  exportRecovery,
  getSeed,
  importRecovery,
  ownerSecret,
  ownerTag,
  peekSeed,
} from "./lib/seed.js";

const API = import.meta.env.VITE_API_URL;
const EMPTY_COMMENTS = [];
const POST_SUCCESS_NOTICE =
  "You can delete this comment from this browser. Back up your recovery code to delete it from another device or after clearing browser data.";

async function fetchComments(clipId) {
  const res = await fetch(`${API}/clips/${clipId}/comments`);
  if (!res.ok) throw new Error("Could not load comments.");
  return res.json();
}

export default function CommentPanel({ clipId, formOpen = true }) {
  const [commentResult, setCommentResult] = useState({ clipId, items: [] });
  const comments = commentResult.clipId === clipId ? commentResult.items : EMPTY_COMMENTS;
  const [name, setName] = useState("");
  const [body, setBody] = useState("");
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mine, setMine] = useState(() => new Set());
  const [deleting, setDeleting] = useState(() => new Set());
  const [recoveryCode, setRecoveryCode] = useState("");
  const [recoveryInput, setRecoveryInput] = useState("");
  const [importReview, setImportReview] = useState(false);
  const recoveryDetails = useRef(null);
  const loadSequence = useRef(0);
  const [ownershipRevision, setOwnershipRevision] = useState(0);
  const currentClipId = useRef(clipId);

  useLayoutEffect(() => {
    currentClipId.current = clipId;
  }, [clipId]);

  const load = useCallback(async () => {
    const requestId = ++loadSequence.current;
    const requestedClipId = currentClipId.current;
    try {
      const data = await fetchComments(requestedClipId);
      if (
        requestId === loadSequence.current &&
        requestedClipId === currentClipId.current
      ) {
        setCommentResult({ clipId: requestedClipId, items: data });
        setError("");
      }
    } catch {
      if (
        requestId === loadSequence.current &&
        requestedClipId === currentClipId.current
      ) {
        setError("Could not load comments.");
      }
    }
  }, []);

  useEffect(() => {
    let active = true;
    const requestId = ++loadSequence.current;
    fetchComments(clipId)
      .then((data) => {
        if (active && requestId === loadSequence.current) {
          setCommentResult({ clipId, items: data });
          setError("");
        }
      })
      .catch(() => {
        if (active && requestId === loadSequence.current) {
          setError("Could not load comments.");
        }
      });
    return () => { active = false; };
  }, [clipId]);

  useEffect(() => {
    let active = true;
    async function findMine() {
      try {
        const seed = peekSeed();
        const mineIds = new Set();
        await Promise.all(seed ? comments.map(async (comment) => {
          if (
            comment.owner_tag &&
            (await ownerTag(await ownerSecret(seed, comment.id))) === comment.owner_tag
          ) {
            mineIds.add(comment.id);
          }
        }) : []);
        if (active) setMine(mineIds);
      } catch {
        if (active) setError("Could not verify comment ownership.");
      }
    }
    findMine();
    return () => { active = false; };
  }, [comments, ownershipRevision]);

  async function submit(e) {
    e.preventDefault();
    setError("");
    setNotice("");
    try {
      const id = crypto.randomUUID();
      const seed = getSeed();
      const secret = await ownerSecret(seed, id);
      const owner_tag = await ownerTag(secret);
      const res = await fetch(`${API}/comments`, {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          id,
          clip_id: clipId,
          display_name: name,
          body,
          owner_tag,
        }),
      });
      if (res.status === 403) {
        setError("Comments are turned off.");
        return;
      }
      if (res.status === 409) {
        setError("Could not post your comment. Please retry.");
        return;
      }
      if (!res.ok) {
        setError("Could not post your comment.");
        return;
      }
      setBody("");
      setNotice(POST_SUCCESS_NOTICE);
      setOwnershipRevision((revision) => revision + 1);
      await load();
    } catch {
      setError("Could not post your comment.");
    }
  }

  async function deleteComment(id) {
    setError("");
    try {
      const seed = peekSeed();
      if (!seed) throw new Error("No comment seed is stored in this browser.");
      const secret = await ownerSecret(seed, id);
      const res = await fetch(`${API}/comments/${encodeURIComponent(id)}`, {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ secret }),
      });
      if (res.status === 404) {
        setError("Could not delete: this browser's seed doesn't match, or the comment is already gone.");
        return;
      }
      if (!res.ok) {
        setError("Could not delete your comment.");
        return;
      }
      await load();
    } catch {
      setError("Could not delete your comment.");
    }
  }

  async function showRecoveryCode() {
    setError("");
    try {
      setRecoveryCode(await exportRecovery());
    } catch {
      setError("Could not load the recovery code.");
    }
  }

  async function copyRecoveryCode() {
    try {
      await navigator.clipboard.writeText(recoveryCode);
      setNotice("Recovery code copied.");
    } catch {
      setError("Could not copy the recovery code.");
    }
  }

  async function confirmImport() {
    setError("");
    try {
      await importRecovery(recoveryInput);
      setRecoveryCode("");
      setRecoveryInput("");
      setImportReview(false);
      setMine(new Set());
      setOwnershipRevision((revision) => revision + 1);
      setNotice("Recovery code imported. Comments are being checked with the restored seed.");
    } catch {
      setError("Invalid recovery code. Check the code and try again.");
    }
  }

  function openRecovery() {
    if (recoveryDetails.current) recoveryDetails.current.open = true;
  }

  function beginImport() {
    setError("");
    setImportReview(true);
  }

  return (
    <div>
      <ul>
        {comments.map((comment) => (
          <li key={comment.id}>
            <strong>{comment.display_name}</strong> {comment.body}
            {mine.has(comment.id) && (
              <button
                type="button"
                disabled={deleting.has(comment.id)}
                onClick={async () => {
                  setDeleting((current) => new Set(current).add(comment.id));
                  await deleteComment(comment.id);
                  setDeleting((current) => {
                    const next = new Set(current);
                    next.delete(comment.id);
                    return next;
                  });
                }}
              >
                {deleting.has(comment.id) ? "Deleting..." : "Delete"}
              </button>
            )}
          </li>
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
      {notice && (
        <p role="status">
          {notice}
          {notice === POST_SUCCESS_NOTICE && (
            <button type="button" onClick={openRecovery}>
              Back up recovery code
            </button>
          )}
        </p>
      )}
      <details ref={recoveryDetails}>
        <summary>Recovery code</summary>
        <div>
          <p>Keep this code private; anyone with it can delete all of your comments.</p>
          {recoveryCode ? (
            <>
              <code>{recoveryCode}</code>
              <button type="button" onClick={copyRecoveryCode}>Copy code</button>
            </>
          ) : (
            <button type="button" onClick={showRecoveryCode}>Show recovery code</button>
          )}
          <label>
            Import a recovery code
            <input
              value={recoveryInput}
              onChange={(event) => {
                setRecoveryInput(event.target.value);
                setImportReview(false);
              }}
              autoComplete="off"
            />
          </label>
          {importReview ? (
            <div>
              <p>
                This REPLACES this browser&apos;s seed. Anyone with the code can
                delete all of that person&apos;s comments.
              </p>
              <button type="button" onClick={confirmImport}>Replace seed and import</button>
              <button type="button" onClick={() => setImportReview(false)}>Cancel</button>
            </div>
          ) : (
            <button
              type="button"
              onClick={beginImport}
              disabled={!recoveryInput.trim()}
            >
              Review import
            </button>
          )}
        </div>
      </details>
    </div>
  );
}
