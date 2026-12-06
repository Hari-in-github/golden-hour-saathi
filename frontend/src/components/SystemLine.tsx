import type { TranscriptItem } from "../types";
import { useDetails } from "./details";

/** An action the agent took, in plain words. Its sources and the raw tool call show only with "Show details" on;
 *  the reply itself names its source (ReplySource). */
export function SystemLine({ item }: { item: TranscriptItem }) {
  const { show } = useDetails();
  return (
    <div className="sys-line">
      <span>{item.text}</span>
      {item.system && <span className="sim-tag" title="This government system is simulated in the demo">Simulated · {item.system}</span>}
      {show && item.citations && item.citations.length > 0 && (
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
