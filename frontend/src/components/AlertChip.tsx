// A forecast alert code as a small tag (extension E1).
import { clsx } from "clsx";
import { alertLabel } from "../lib/forecast";

export function AlertChip({ code }: { code: string }) {
  const tone = ["expected_peak", "possible_record"].includes(code) ? "border-shared/30 bg-shared-soft text-shared"
    : ["inactive_at_origin", "expected_drop"].includes(code) ? "border-recovering/30 bg-recovering-soft text-[#7a4108]"
    : "border-rule bg-ledger text-ink-soft";
  return <span className={clsx("inline-flex rounded-sm border px-1.5 py-0.5 text-xs font-medium", tone)}>{alertLabel(code)}</span>;
}
