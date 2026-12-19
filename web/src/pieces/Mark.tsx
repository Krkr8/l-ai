/** The sign of L-Ai: an L whose foot stands on its own. The foot alone is the sign for "writing". */
export const Mark = ({ size = 28 }: { size?: number }) => (
  <svg className="mark" viewBox="0 0 64 72" height={size} aria-hidden="true">
    <path d="M10 10V62" />
    <path className="foot" d="M32 62H54" />
  </svg>
);
