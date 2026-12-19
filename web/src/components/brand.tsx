export function LogoMark({ className = 'h-9 w-9' }: { className?: string }) {
  return <img src="/brand/insureit-mark.svg" alt="" className={className} width="36" height="36" />;
}

/** Insure-IT logo with its name as text. */
export function Logo({ className = '' }: { className?: string }) {
  return (
    <span className={`inline-flex items-center gap-2 font-semibold ${className}`}>
      <LogoMark />
      <span>Insure-IT</span>
    </span>
  );
}

/** Professor Sure is decorative: the text beside him says everything. */
export function ProfessorSure({ className = 'h-40' }: { className?: string }) {
  return (
    <img
      src="/brand/professor-sure.svg"
      alt=""
      className={`w-auto ${className}`}
      width="400"
      height="480"
    />
  );
}
