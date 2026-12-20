export function LandingActionLabel({ children, className }: { children: string; className?: string }) {
  return (
    <span className={`l-action-mask ${className ?? ""}`}>
      <span className="l-action-track">
        <span>{children}</span>
        <span aria-hidden="true">{children}</span>
      </span>
    </span>
  );
}
