import { useEffect, useState } from "react";
import { T } from "../i18n.jsx";

/** Shown while the API is being retried after a 5xx / network error (see api.js). Replaces a hard failure. */
export default function RetryBanner() {
  const [on, setOn] = useState(false);
  useEffect(() => {
    const h = (e) => setOn(e.detail);
    window.addEventListener("pp:retrying", h);
    return () => window.removeEventListener("pp:retrying", h);
  }, []);
  return on ? <T k="retrying" as="p" className="retry-banner" role="status" /> : null;
}
