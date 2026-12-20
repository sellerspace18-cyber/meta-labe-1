export function LoadingSkeleton({ rows = 3 }: { rows?: number }) {
  return (
    <div className="loading-skeleton" aria-label="Loading" role="status">
      {Array.from({ length: rows }, (_, index) => <span key={index} />)}
    </div>
  );
}
