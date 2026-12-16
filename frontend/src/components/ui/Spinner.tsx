/** A small rotating ring. Decorative: the surrounding text or aria-live region says what is loading. */
export function Spinner({ className = "" }: { className?: string }) {
  return <span className={`k-spinner ${className}`} aria-hidden="true" />;
}
