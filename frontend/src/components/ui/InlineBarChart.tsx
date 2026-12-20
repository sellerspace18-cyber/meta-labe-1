import { EmptyState } from "./EmptyState";

export interface BarChartItem {
  label: string;
  value: number | null | undefined;
}

export function InlineBarChart({ title, description, items }: { title: string; description: string; items: BarChartItem[] }) {
  const availableItems = items.filter((item): item is BarChartItem & { value: number } =>
    typeof item.value === "number" && Number.isFinite(item.value),
  );
  const maximum = Math.max(...availableItems.map((item) => item.value), 0);

  return (
    <section className="inline-chart panel">
      <header className="panel-heading">
        <div><h2>{title}</h2><p className="panel-copy">{description}</p></div>
      </header>
      {availableItems.length === 0 ? <EmptyState>No chart data is available yet.</EmptyState> : (
        <div className="chart-bars" role="list">
          {availableItems.map((item, index) => (
            <div className="chart-bar-row" role="listitem" key={`${item.label}-${index}`}>
              <span className="chart-bar-label" title={item.label}>{item.label}</span>
              <div className="chart-bar-track"><span style={{ width: `${maximum > 0 ? Math.max(0, item.value / maximum * 100) : 0}%` }} /></div>
              <strong>{new Intl.NumberFormat("en", { maximumFractionDigits: 2 }).format(item.value)}</strong>
            </div>
          ))}
        </div>
      )}
    </section>
  );
}
