import { formatMoneyDisplay } from "@/lib/money";

interface AmountProps {
  amount: string;
  currency?: string | null;
  size?: "md" | "lg" | "xl";
  tone?: "default" | "critical" | "warning" | "positive";
}

/** A rupee amount in tabular figures with Indian digit grouping. The value is a decimal string, never a number. */
export function Amount({ amount, currency = "INR", size = "md", tone = "default" }: AmountProps) {
  return <span className={`k-amount k-amount--${size} k-amount--${tone}`}>{formatMoneyDisplay(amount, currency)}</span>;
}
