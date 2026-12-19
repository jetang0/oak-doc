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
  const [website, setWebsite] = useState("");
  const formVisibleAt = useRef(Date.now());
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [mine, setMine] = useState(() => new Set());
  const [deleting, setDeleting] = useState(() => new Set());
  const [confirmingDeleteId, setConfirmingDeleteId] = useState(null);
  const [fadingComments, setFadingComments] = useState(() => new Set());
  const [recoveryCode, setRecoveryCode] = useState("");
  const [recoveryInput, setRecoveryInput] = useState("");
  const [importReview, setImportReview] = useState(false);
  const recoveryDetails = useRef(null);
  const loadSequence = useRef(0);
  const [ownershipRevision, setOwnershipRevision] = useState(0);
  const currentClipId = useRef(clipId);

  useEffect(() => {
    if (formOpen) formVisibleAt.current = Date.now();
  }, [formOpen]);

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
          website,
          elapsed_ms: Math.max(0, Date.now() - formVisibleAt.current),
        }),
      });
      if (res.status === 429) {
        setError("You're posting too fast. Please wait a minute and try again.");
        return;
      }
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
      setConfirmingDeleteId(null);
      setFadingComments((current) => new Set(current).add(id));
      await new Promise((resolve) => window.setTimeout(resolve, 250));
      setCommentResult((current) => current.clipId === clipId
        ? { ...current, items: current.items.filter((comment) => comment.id !== id) }
        : current);
      setFadingComments((current) => {
        const next = new Set(current);
        next.delete(id);
        return next;
      });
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
    <div className="comment-panel">
      <div className="comment-list-region">
        <ul className="comment-list">
        {comments.map((comment) => (
          <li
            className={`comment-row${fadingComments.has(comment.id) ? " comment-row--fading" : ""}`}
            key={comment.id}
          >
            <span className="comment-avatar" aria-hidden="true">
              {comment.display_name.trim().charAt(0).toUpperCase() || "?"}
            </span>
            <div className="comment-row-content">
              <p className="comment-message">
                <strong>{comment.display_name}</strong> {comment.body}
              </p>
              {mine.has(comment.id) && (
                confirmingDeleteId === comment.id ? (
                  <div className="comment-delete-confirmation" role="group" aria-label="Confirm comment deletion">
                    <span>Delete this comment?</span>
                    <button
                      type="button"
                      onClick={() => setConfirmingDeleteId(null)}
                      disabled={deleting.has(comment.id)}
                    >
                      Cancel
                    </button>
                    <button
                      className="comment-delete-confirm"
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
                  </div>
                ) : (
                  <button
                    className="comment-delete-button"
                    type="button"
                    aria-label={`Delete ${comment.display_name}'s comment`}
                    onClick={() => setConfirmingDeleteId(comment.id)}
                  >
                    <svg viewBox="0 0 24 24" aria-hidden="true">
                      <path d="M4 7h16M10 11v6m4-6v6M6 7l1 14h10l1-14M9 7V4h6v3" />
                    </svg>
                  </button>
                )
              )}
            </div>
          </li>
        ))}
        </ul>
        {comments.length === 0 && <p className="comment-empty">No comments yet.</p>}
      </div>
      {error && <p className="comment-error-banner" role="alert">{error}</p>}
      {notice && (
        <p className="comment-notice-banner" role="status">
          {notice}
          {notice === POST_SUCCESS_NOTICE && (
            <button className="comment-notice-action" type="button" onClick={openRecovery}>
              Back up recovery code
            </button>
          )}
        </p>
      )}
      <details className="recovery-card" ref={recoveryDetails}>
        <summary>
          <strong>Recovery code</strong>
          <span>Back up or restore access to your comments</span>
        </summary>
        <div className="recovery-card-content">
          <p className="recovery-explanation">
            Keep this code private; anyone with it can delete all of your comments.
          </p>
          {recoveryCode ? (
            <div className="recovery-code-row">
              <code>{recoveryCode}</code>
              <button type="button" onClick={copyRecoveryCode}>Copy</button>
            </div>
          ) : (
            <button type="button" onClick={showRecoveryCode}>Show recovery code</button>
          )}
          <label className="recovery-import-label">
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
            <div className="recovery-import-warning">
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
      {formOpen && (
        <form className="comment-composer" onSubmit={submit}>
          <input
            className="comment-honeypot"
            name="website"
            value={website}
            onChange={(event) => setWebsite(event.target.value)}
            tabIndex={-1}
            autoComplete="off"
            aria-hidden="true"
          />
          <input
            className="comment-name-input"
            aria-label="Display name"
            value={name}
            onChange={(e) => setName(e.target.value)}
            placeholder="Display name"
            maxLength={40}
            required
          />
          <input
            className="comment-body-input"
            aria-label="Add a comment"
            value={body}
            onChange={(e) => setBody(e.target.value)}
            placeholder="Add a comment"
            maxLength={1000}
            required
          />
          <button className="comment-post-button" type="submit" disabled={!name.trim() || !body.trim()}>
            Post
          </button>
        </form>
      )}
    </div>
  );
}
