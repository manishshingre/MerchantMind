export const objectiveLabels = {
  slow_hours: "Bring in customers during slow hours",
  basket_value: "Increase average basket value",
  repeat_visits: "Encourage repeat visits",
  reduce_waste: "Reduce waste",
  revenue: "Increase revenue",
  margins: "Improve contribution margins",
  reactivation: "Bring back lapsed customers",
  cross_selling: "Cross-sell complementary items",
  retention: "Retain recent repeat customers",
};

export type Objective = keyof typeof objectiveLabels;
