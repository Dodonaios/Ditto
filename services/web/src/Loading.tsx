// While a step loads: a few quiet bars where the content will be, so nothing jumps.
export function Loading({ lines = 3 }: { lines?: number }) {
  return (
    <div className="skeleton" aria-busy="true" aria-label="Φόρτωση">
      {Array.from({ length: lines }, (_, index) => (
        <i key={index} style={{ width: `${92 - index * 17}%` }} />
      ))}
    </div>
  );
}
