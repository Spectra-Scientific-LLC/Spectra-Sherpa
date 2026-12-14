export const NODE_CATEGORY_LABELS: Readonly<Record<string, string>> = {
  data: "Data",
  synthesis: "Simulation & Synthesis",
  preprocessing: "Preprocessing",
  transfer: "Calibration Transfer",
  time_series: "Time Series",
  selection: "Feature Selection & Design",
  exploratory: "Exploration & Decomposition",
  regression: "Regression",
  classification: "Classification",
  clustering: "Clustering",
  validation: "Validation & Diagnostics",
  output: "Results & Export",
  deploy: "Deployment & Model Application",
};

export const NODE_CATEGORY_ORDER: readonly string[] = [
  "data",
  "synthesis",
  "preprocessing",
  "transfer",
  "time_series",
  "selection",
  "exploratory",
  "regression",
  "classification",
  "clustering",
  "validation",
  "output",
  "deploy",
];

// Library placement for nodes whose registry category no longer describes
// what they do. The registry category is part of each node's contract digest,
// so the node keeps it; only the library shelves it elsewhere.
const LIBRARY_CATEGORY_OVERRIDES: Readonly<Record<string, string>> = {
  // A fixed publication replay that reports pooled out-of-fold validation.
  "selection.anton_publisher_replay": "validation",
};

export const libraryCategory = (node: { node_type: string; category: string }): string =>
  LIBRARY_CATEGORY_OVERRIDES[node.node_type] ?? node.category;

export const nodeCategoryLabel = (category: string): string =>
  NODE_CATEGORY_LABELS[category] ||
  category.replace(/_/g, " ").replace(/\b\w/g, (character) => character.toUpperCase());

export const sortNodeCategories = (categories: string[]): string[] => {
  const positions = new Map(NODE_CATEGORY_ORDER.map((category, index) => [category, index]));
  return [...new Set(categories)].sort((left, right) => {
    const leftPosition = positions.get(left) ?? Number.MAX_SAFE_INTEGER;
    const rightPosition = positions.get(right) ?? Number.MAX_SAFE_INTEGER;
    return leftPosition - rightPosition || left.localeCompare(right);
  });
};
