/** Golden Hour Saathi mark: a medical cross whose upright is a road with lane markings. */
export function Logo({ size = 36 }: { size?: number }) {
  return (
    <svg width={size} height={size} viewBox="0 0 40 40" role="img" aria-label="Golden Hour Saathi">
      <rect x="1" y="1" width="38" height="38" rx="11" fill="#0E6B48" />
      <path d="M16 7h8v9h9v8h-9v9h-8v-9H7v-8h9z" fill="#FFFFFF" />
      <path d="M20 9v4M20 16v3M20 22v3M20 28v3" stroke="#0E6B48" strokeWidth="1.8" strokeLinecap="round" />
    </svg>
  );
}

/** Small Indian highway milestone (yellow top), used to show where the crash happened. */
export function MilestoneIcon() {
  return (
    <svg width="14" height="18" viewBox="0 0 36 44" aria-hidden="true">
      <path d="M2 42V18C2 9 9 2 18 2s16 7 16 16v24z" fill="#FFFFFF" stroke="#13261D" strokeWidth="3" />
      <path d="M3.5 18C3.5 10 10 3.5 18 3.5S32.5 10 32.5 18z" fill="#F6C344" />
    </svg>
  );
}
