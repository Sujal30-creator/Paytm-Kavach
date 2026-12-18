import { formatMoneyDisplay } from "@/lib/money";
import type { Language } from "@/lib/types";
import { UNIFIED_COPY } from "@/lib/unifiedCopy";

interface AnomalyComparisonChartProps {
  language: Language;
  currency: string;
  /** All amounts are decimal strings copied from the anomaly response. Nothing is invented or reconstructed. */
  min: string;
  max: string;
  median: string;
  proposed: string;
}

/** Width as a percentage of the scale, for drawing only. Money is never computed from these. */
function share(value: string, scale: number): number {
  const n = Number(value);
  if (!Number.isFinite(n) || scale <= 0) return 0;
  return Math.max(0, Math.min(100, (n / scale) * 100));
}

/**
 * An honest comparison of the aggregate baseline the API returns (past range, typical payment) with the proposed
 * payment, as horizontal bars on one linear scale from ₹0. The API does not return individual past payments, so no
 * individual points or dates are drawn. A text summary and a table carry the same information without colour.
 */
export function AnomalyComparisonChart({ language, currency, min, max, median, proposed }: AnomalyComparisonChartProps) {
  const t = UNIFIED_COPY[language].chart;
  const money = (v: string) => formatMoneyDisplay(v, currency);
  const scale = Math.max(Number(max) || 0, Number(proposed) || 0) * 1.04;
  const rows = [
    { key: "range", label: t.pastRange, value: `${money(min)} – ${money(max)}`, from: share(min, scale), to: share(max, scale) },
    { key: "typical", label: t.typical, value: money(median), from: 0, to: share(median, scale) },
    { key: "proposed", label: t.proposed, value: money(proposed), from: 0, to: share(proposed, scale) },
  ];
  const summary = t.summary(money(min), money(max), money(median), money(proposed));
  return (
    <figure className="k-anomchart" aria-label={t.title}>
      <figcaption className="k-anomchart__title">{t.title}</figcaption>
      <p className="k-sr-only">{summary}</p>
      <div className="k-anomchart__rows" aria-hidden="true">
        {rows.map((row) => (
          <div key={row.key} className={`k-anomchart__row k-anomchart__row--${row.key}`}>
            <span className="k-anomchart__label">{row.label}</span>
            <span className="k-anomchart__track">
              <span
                className="k-anomchart__bar"
                style={{ marginLeft: `${row.from}%`, width: `${Math.max(row.to - row.from, 0.8)}%` }}
              />
            </span>
            <span className="k-anomchart__value">{row.value}</span>
          </div>
        ))}
      </div>
      <p className="k-hint k-anomchart__note">{t.scaleNote}</p>
      <table className="k-sr-only">
        <caption>{t.title}</caption>
        <tbody>
          {rows.map((row) => (
            <tr key={row.key}>
              <th scope="row">{row.label}</th>
              <td>{row.value}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </figure>
  );
}
