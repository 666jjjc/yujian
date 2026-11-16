export function Logo({ size = 28 }: { size?: number }) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 64 64"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      aria-hidden
    >
      <circle cx="32" cy="32" r="32" fill="#111111" />
      <path
        d="M32 14v28"
        stroke="#fff"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <path
        d="M22 22h20"
        stroke="#fff"
        strokeWidth="2.5"
        strokeLinecap="round"
      />
      <path
        d="M22 22c0 6 4.5 10 10 12 5.5-2 10-6 10-12"
        stroke="#fff"
        strokeWidth="2.2"
        fill="none"
      />
      <circle cx="32" cy="44" r="3" fill="#fff" />
    </svg>
  )
}
