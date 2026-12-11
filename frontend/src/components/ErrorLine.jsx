import { T } from "../i18n.jsx";

/** A failed load is never shown as "empty": say so, and offer a retry button (>= 56px). */
export default function ErrorLine({ onRetry }) {
  return (
    <div className="error-line" role="alert">
      <T k="error" as="p" className="stop" />
      {onRetry && <button type="button" onClick={onRetry}><T k="retryBtn" /></button>}
    </div>
  );
}
