import Link from "next/link";
export function Brand() {
  return (
    <Link
      prefetch={false}
      className="brand"
      href="/dashboard"
      aria-label="Fantasy OS ana sayfa"
    >
      <svg viewBox="0 0 40 40" width="34" height="34" aria-hidden="true">
        <path
          d="M20 3 36 20 20 37 4 20Z"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.5"
        />
        <path d="M20 11 28 20 20 29 12 20Z" fill="currentColor" />
      </svg>
      <span>Fantasy OS</span>
    </Link>
  );
}
