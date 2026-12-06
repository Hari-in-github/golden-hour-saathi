import type { TranscriptItem } from "../types";
import { useDetails } from "./details";

/** An action or status line in a conversation: plain words for everyone, its sources always,
 *  the raw tool call and timing only with "Show details" on. */
export function SystemLine({ item }: { item: TranscriptItem }) {
  const { show } = useDetails();
  return (
    <div className="sys-line">
      <span>{item.text}</span>
      {item.citations && item.citations.length > 0 && (
        <span className="sys-cites">
          {item.citations.map((c) => (
            <span key={c} className="citation-tag">
              {c}
            </span>
          ))}
        </span>
      )}
      {show && item.detail && <code className="sys-detail">{item.detail}</code>}
    </div>
  );
}
