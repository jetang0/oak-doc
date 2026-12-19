import { useEffect, useRef, useState } from "react";
import { Link } from "react-router-dom";
import "@fontsource/vt323/latin-400.css";
import "./App.css";

const ABOUT_COPY = {
  heading: "About",
  description:
    "Placeholder: a short description of the documentary and the student who made it goes here. To be filled in before launch.",
};

const backgroundSlides = [
  { src: "/rot-placeholder-01.svg", delay: "0s" },
  { src: "/rot-placeholder-02.svg", delay: "-12s" },
  { src: "/rot-placeholder-03.svg", delay: "-6s" },
];

export default function App() {
  const [aboutOpen, setAboutOpen] = useState(false);
  const aboutButtonRef = useRef(null);
  const aboutDialogRef = useRef(null);

  useEffect(() => {
    document.body.classList.add("landing-page-active");
    return () => document.body.classList.remove("landing-page-active");
  }, []);

  useEffect(() => {
    if (!aboutOpen) return undefined;

    const previousOverflow = document.body.style.overflow;
    document.body.style.overflow = "hidden";
    const focusFrame = window.requestAnimationFrame(() => {
      aboutDialogRef.current?.querySelector("button")?.focus();
    });

    function trapDialogFocus(event) {
      if (event.key === "Escape") {
        event.preventDefault();
        setAboutOpen(false);
        window.requestAnimationFrame(() => aboutButtonRef.current?.focus());
        return;
      }

      if (event.key !== "Tab") return;
      const focusable = aboutDialogRef.current?.querySelectorAll(
        'button:not([disabled]), a[href], input:not([disabled]), [tabindex]:not([tabindex="-1"])',
      );
      if (!focusable?.length) {
        event.preventDefault();
        aboutDialogRef.current?.focus();
        return;
      }

      const first = focusable[0];
      const last = focusable[focusable.length - 1];
      if (event.shiftKey && document.activeElement === first) {
        event.preventDefault();
        last.focus();
      } else if (!event.shiftKey && document.activeElement === last) {
        event.preventDefault();
        first.focus();
      }
    }

    document.addEventListener("keydown", trapDialogFocus);
    return () => {
      window.cancelAnimationFrame(focusFrame);
      document.removeEventListener("keydown", trapDialogFocus);
      document.body.style.overflow = previousOverflow;
    };
  }, [aboutOpen]);

  function closeAbout() {
    setAboutOpen(false);
    window.requestAnimationFrame(() => aboutButtonRef.current?.focus());
  }

  return (
    <main className="rot-landing">
      <div className="rot-background" aria-hidden="true">
        {backgroundSlides.map(({ src, delay }) => (
          <img
            className="rot-background-slide"
            key={src}
            src={src}
            alt=""
            style={{ "--slide-delay": delay }}
          />
        ))}
      </div>
      <div className="rot-content">
        <h1 className="rot-title">ROT</h1>
        <nav className="rot-links" aria-label="Explore">
          <Link className="rot-link" to="/video">
            <span>Full video</span>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M5 12h14m-6-6 6 6-6 6" />
            </svg>
          </Link>
          <Link className="rot-link" to="/clips">
            <span>Clips feed</span>
            <svg viewBox="0 0 24 24" aria-hidden="true">
              <path d="M5 12h14m-6-6 6 6-6 6" />
            </svg>
          </Link>
        </nav>
        <button
          ref={aboutButtonRef}
          className="rot-about-button"
          type="button"
          aria-label="About this project"
          aria-haspopup="dialog"
          aria-expanded={aboutOpen}
          aria-controls="rot-about-dialog"
          onClick={() => setAboutOpen(true)}
        >
          <svg viewBox="0 0 24 24" aria-hidden="true">
            <path d="M2.5 12s3.3-6 9.5-6 9.5 6 9.5 6-3.3 6-9.5 6-9.5-6-9.5-6Z" />
            <circle cx="12" cy="12" r="2.7" />
          </svg>
        </button>
      </div>
      <div
        className="rot-about-backdrop"
        hidden={!aboutOpen}
        onClick={(event) => {
          if (event.target === event.currentTarget) closeAbout();
        }}
      >
        <section
          ref={aboutDialogRef}
          className="rot-about-dialog"
          id="rot-about-dialog"
          role="dialog"
          aria-modal="true"
          aria-labelledby="rot-about-title"
          tabIndex="-1"
        >
          <header className="rot-about-header">
            <h2 id="rot-about-title">{ABOUT_COPY.heading}</h2>
            <button
              className="rot-about-close"
              type="button"
              onClick={closeAbout}
              aria-label="Close about this project"
            >
              Close
            </button>
          </header>
          <p>{ABOUT_COPY.description}</p>
        </section>
      </div>
    </main>
  );
}
