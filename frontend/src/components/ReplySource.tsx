import { useDetails, sourceNames } from "./details";

/** Under an agent reply: where its facts came from, once, in quiet text. */
export function ReplySource({ sources }: { sources?: string[] }) {
  const { show } = useDetails();
  if (!sources || sources.length === 0) return null;
  const names = show ? sources : sourceNames(sources);
  return <div className="bubble-source">Source: {names.join(" · ")}</div>;
}
