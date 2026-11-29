export const sessionPath = "/revision/session/indexing";
export const resultPath = sessionPath + "/results";
export const comparisonPath = "/connections/index-choice";
export const sourcePath = "/sources/index-notes";

export const concepts = [
  {
    id: "inverted-index",
    name: "Inverted index",
    field: "Search systems",
    summary:
      "Find the documents containing a term by looking up its posting list.",
    example:
      "A catalogue search for “tea” looks up the term once and retrieves the document IDs that contain it.",
  },
  {
    id: "btree",
    name: "B-tree index",
    field: "Database systems",
    summary:
      "Keep keys in order so a lookup can seek to a boundary and scan a range.",
    example:
      "A price filter seeks to the first product at ₹500 and walks the index until the price passes ₹900.",
  },
  {
    id: "write-amplification",
    name: "Write amplification",
    field: "Storage systems",
    summary:
      "One logical update can trigger several physical writes across data and index structures.",
    example:
      "Updating a product can change its row, its price index and its searchable description.",
  },
];
export const prompts = [
  {
    mode: "Recall",
    title: "Inverted index",
    reason: "Due for cold recall",
    minutes: 2,
    prompt:
      "How does an inverted index help you find documents that contain a word?",
    rubric:
      "A term maps to a posting list of document IDs. Looking up the term gives a set of candidate documents without scanning the whole collection.",
    source: 0,
  },
  {
    mode: "Connect",
    title: "B-tree and inverted indexes",
    reason: "Revisit the lookup trade-off",
    minutes: 3,
    prompt:
      "You have a price range and a search term. Which index would you use for each, and why?",
    rubric:
      "An ordered B-tree can seek and scan a price range. A term-to-document posting list finds matches for a word. The work depends on the shape of the query.",
    source: 1,
  },
  {
    mode: "Apply",
    title: "Design a catalogue index",
    reason: "Try a new workload",
    minutes: 3,
    prompt:
      "A parts catalogue has frequent price changes, rare description edits and a strict write budget. What would you index first? What would change your decision?",
    rubric:
      "Start from measured query frequency and selectivity. Price ranges benefit from ordered keys, text search from postings. Each extra index adds maintenance. State a workload change that would reverse your choice.",
    source: 2,
  },
];
export const routeTitles: Record<string, string> = {
  "/dashboard": "Today",
  "/login": "Sign in",
  "/onboarding": "Learning preferences",
  "/knowledge/new": "Add knowledge",
  [sourcePath]: "Review source",
  "/knowledge": "Library",
  ...Object.fromEntries(concepts.map((c) => ["/knowledge/" + c.id, c.name])),
  "/graph": "Knowledge graph",
  "/connections": "Connections",
  [comparisonPath]: "Compare indexes",
  "/revision": "Revision plan",
  [sessionPath]: "Revision studio",
  [resultPath]: "Session results",
  "/revision/calendar": "Revision calendar",
  "/revision/history": "Review history",
  "/analytics": "Learning progress",
  "/search": "Search",
  "/notifications": "Notifications",
  "/settings": "Settings",
};
