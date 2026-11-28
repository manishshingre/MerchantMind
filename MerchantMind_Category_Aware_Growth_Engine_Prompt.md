# Feature Enhancement: Category-Aware AI Business Growth & Dynamic Offer Recommendation Engine (not to be used)

You are working on **MerchantMind**, an AI-powered business partner for
small and medium-sized merchants. I want to significantly enhance its
existing offer recommendation engine.

Before making any changes, thoroughly inspect the existing codebase,
architecture, PRD, ML/analytics engine, database schema, APIs, frontend
and existing recommendation workflow.

Your objective is to evolve MerchantMind from a primarily time-based
offer recommendation system into an **intelligent, category-aware
business growth engine that understands each merchant's business and
continuously learns how to improve its profitability.**

Do not unnecessarily rewrite existing functionality. Extend the existing
architecture and reuse components wherever possible.

------------------------------------------------------------------------

## 1. Core Product Vision

Currently, MerchantMind primarily identifies slow business hours by
analysing historical transactions and recommends offers to increase
sales during those periods.

I want to go beyond this approach.

The system should understand:

-   What type of business the merchant operates.
-   What products or services the merchant sells.
-   What the merchant's business objectives are.
-   Which products/services generate higher margins.
-   Which products are frequently purchased together.
-   Which products have declining demand or excess inventory, if
    inventory data is available.
-   Which customer segments are most likely to respond to specific
    offers.
-   Which business strategies can improve revenue, customer retention,
    average order value and overall profitability.

Based on this information, MerchantMind should recommend
**business-specific growth strategies and offers**, rather than
recommending generic discounts.

The recommendation engine should combine:

1.  Historical transaction analytics.
2.  Real-time incoming transaction data.
3.  Merchant business category and product/service information.
4.  Customer purchasing behaviour.
5.  Business-specific strategies researched from the internet.
6.  Machine Learning predictions and experimentation.
7.  Campaign performance and continuous learning.

The ultimate objective is to maximise the merchant's incremental profit,
not simply increase transaction volume.

------------------------------------------------------------------------

## 2. Merchant Onboarding: Understand the Business First

Introduce a new business profiling and onboarding workflow.

When a merchant uses MerchantMind for the first time, ask them to
describe their business in natural language.

For example:

-   "I own a bakery where I sell cakes, pastries, bread and other bakery
    products."
-   "I run a men's salon offering haircuts, shaving, hair spa and facial
    services."
-   "I operate a dairy shop selling milk, paneer, curd, cheese and other
    dairy products."
-   "I run a clothing store selling men's and women's apparel."
-   "I own a restaurant specialising in North Indian food."

The system should use an LLM to understand this description and classify
the merchant into an appropriate business category and subcategory.

### Category classification

Do not hardcode only a handful of categories.

Research popular small-business and merchant categories, particularly in
the Indian market, and design a scalable hierarchical category taxonomy.

Start with categories such as:

-   Food & Beverage
    -   Bakery
    -   Dairy
    -   Restaurant
    -   Café
    -   Fast Food
    -   Sweet Shop
    -   Juice Shop
-   Personal Care & Wellness
    -   Men's Salon
    -   Women's Salon
    -   Spa
    -   Beauty Parlour
    -   Fitness Centre
-   Retail
    -   Grocery / Kirana
    -   Clothing
    -   Footwear
    -   Electronics
    -   Cosmetics
    -   Stationery
-   Healthcare
    -   Pharmacy
    -   Medical Store
    -   Diagnostic Centre
-   Home & Lifestyle Services
    -   Laundry
    -   Dry Cleaning
    -   Repair Services

These are initial examples, not a restrictive list.

The classification system should support new categories and
subcategories without requiring major code changes.

### Business profile information

Capture the following information wherever available:

-   Business description.
-   Primary category and subcategory.
-   Products or services offered.
-   Approximate product/service prices.
-   Product-level or category-level gross margins, if available.
-   Business operating hours.
-   Business objectives.
-   Preferred offer types.
-   Maximum acceptable discount.
-   Other merchant-defined constraints.

Do not make onboarding unnecessarily complicated. Ask only essential
questions initially and allow merchants to update their business profile
later.

For merchants who cannot provide margin information, use conservative
category-level priors and explicitly communicate the assumptions.

Persist this information in the database and make it available to the
recommendation engine.

------------------------------------------------------------------------

## 3. Business-Specific Offer Recommendation Engine

This is the most important enhancement.

Build a recommendation engine that understands the merchant's business
category and recommends strategies that are appropriate for that
particular industry.

The same discount strategy should not be applied to every business.

For example:

### A. Bakery / Dairy Business

Business objective: - Reduce perishable inventory wastage. - Sell
products before their freshness window expires. - Increase daily revenue
without unnecessarily discounting products that already sell well.

Example recommendations:

1.  After 10 PM, offer 50% off selected cakes and bakery products that
    are approaching their sell-by time.
2.  Offer a buy-2-get-1 deal on selected pastries during low-demand
    hours.
3.  Recommend a bread-and-milk combo during morning hours.
4.  Offer discounts on products with historically low sales or excess
    inventory.

The ML engine should consider: - Historical product demand by hour. -
Day-of-week patterns. - Product sales velocity. - Inventory and expiry
information, if integrated. - Expected wastage. - Product margins. -
Customer purchase patterns.

Important: Never assume that a bakery has unsold cakes or that products
are nearing expiry unless inventory or merchant-provided information
supports it.

### B. Barber / Salon Business

Business objective: - Increase average transaction value. - Increase
revenue per customer. - Improve utilisation during low-demand slots. -
Cross-sell services.

Example recommendations:

Suppose: - Haircut = ₹400 - Hair spa = ₹500 - Combined individual price
= ₹900

Recommend a haircut + hair spa combo at ₹700.

Other examples: - Haircut + beard trimming combo. - Haircut + facial
package. - Weekday afternoon grooming package. - Loyalty offer for
customers who have not visited in 45 days.

The engine should analyse: - Most frequently purchased services. -
Services commonly purchased together. - Average bill value. -
Service-level margins. - Customer visit frequency. - Repeat customer
behaviour. - Time slots with available capacity.

The objective is to increase average order value and contribution
profit, not blindly discount services.

### C. Restaurant / Café

Business objective: - Increase average order value. - Fill low-demand
hours. - Improve repeat visits.

Example recommendations: - Coffee + sandwich combo. - Family meal
bundles. - Afternoon snack offers. - Discounts for lapsed customers. -
High-margin add-on recommendations.

### D. Kirana / Grocery Store

Business objective: - Increase basket size. - Encourage repeat
purchases. - Improve sales of complementary products.

Example recommendations: - Complementary product bundles. - Discounts on
selected products when the basket exceeds a threshold. - Loyalty rewards
for frequent customers. - Targeted offers for customers whose usual
purchase frequency has declined.

### E. Clothing / Retail Store

Business objective: - Increase basket value. - Move slow-moving stock. -
Improve product discovery.

Example recommendations: - Buy 2, get 10% off. - Complementary product
bundles. - Seasonal clearance offers. - Targeted offers based on
previous purchases.

These are examples to demonstrate the expected intelligence. The system
must not restrict itself to these predefined strategies.

------------------------------------------------------------------------

## 4. Internet Research: Industry-Specific Business Growth Intelligence

Introduce an industry research component.

The AI agent should be able to research publicly available information
on the internet to identify:

-   Popular growth strategies for the merchant's business category.
-   Common promotional campaigns used by successful businesses.
-   Effective bundling strategies.
-   Customer retention techniques.
-   Seasonal and festival-based opportunities.
-   Cross-selling and upselling strategies.
-   Industry-specific pricing and promotional patterns.

For example, if the merchant is classified as a bakery, the research
agent should look for proven bakery growth strategies rather than
generic retail discount suggestions.

If the merchant is a salon, it should research salon-specific upselling,
service bundling and customer retention strategies.

### Research architecture

Implement a research workflow that:

1.  Identifies the merchant's category and subcategory.
2.  Generates relevant research queries.
3.  Retrieves information from credible online sources.
4.  Extracts actionable business strategies.
5.  Maps those strategies to the merchant's transaction data and
    business constraints.
6.  Converts suitable strategies into structured offer candidates.
7.  Passes candidates to the ML engine for evaluation.

Do not blindly copy internet recommendations.

Internet research should generate possible strategies, while actual
recommendations must be validated against the merchant's own data.

Store research results with: - Strategy name. - Applicable business
category. - Description. - Source URL. - Research timestamp. - Expected
business objective. - Relevant offer type.

Avoid repeatedly researching the same category on every transaction.
Cache category-level research and refresh it periodically or when
meaningful new information is available.

If internet access is unavailable, the system should fall back to
existing category knowledge and historical performance.

------------------------------------------------------------------------

## 5. ML Engine: Category-Aware Offer Selection

Design the ML architecture to select the best offer based on
merchant-specific and category-specific context.

The system should not simply ask an LLM to generate discounts.

The LLM can propose and explain strategies, but the deterministic
analytics and ML engine must evaluate their expected business impact.

### Input features

Use features from multiple dimensions:

**Merchant features** - Business category and subcategory. - Business
operating hours. - Average daily transactions. - Average ticket size. -
Historical revenue. - Business-specific objectives. - Merchant-defined
margin and discount constraints.

**Transaction features** - Transaction timestamp. - Transaction
amount. - Product/service information, when available. - Purchase
frequency. - Hourly and daily transaction patterns. - Basket
composition. - Historical offer redemptions.

**Customer features** - Recency, frequency and monetary value. -
Customer lifetime behaviour. - Frequently purchased products/services. -
Customer response to previous campaigns. - New, regular, high-value and
lapsed customer segments.

**Contextual features** - Merchant category. - Time of day. - Day of
week. - Seasonality. - Festival/holiday information. - Weather, if
relevant and available. - Industry research strategies.

### Candidate generation

Generate multiple candidate business strategies instead of immediately
selecting one.

For example, a salon may have these candidates:

1.  Haircut + hair spa combo.
2.  Weekday afternoon haircut discount.
3.  Lapsed-customer reactivation offer.
4.  Loyalty reward for repeat visits.
5.  Facial add-on promotion.

A bakery may have:

1.  Late-night clearance discount.
2.  Morning breakfast combo.
3.  Buy-2-get-1 pastry promotion.
4.  Targeted offer for repeat customers.
5.  Promotion for slow-moving products.

### Candidate evaluation

Evaluate each candidate using measurable business objectives.

Consider: - Expected incremental revenue. - Expected incremental
profit. - Gross margin. - Discount cost. - Customer redemption
probability. - Cannibalisation of existing purchases. - Average order
value uplift. - Customer retention potential. - Inventory wastage
reduction, if supported by data. - Available capacity. - Uncertainty in
predictions.

Rank the candidates according to the merchant's objective and recommend
the most profitable viable strategy.

A useful optimisation objective could be:

**Maximise:** Expected incremental contribution profit

**Subject to:** - Merchant's maximum discount. - Minimum contribution
margin. - Daily campaign budget. - Business operating hours. - Inventory
availability, when known. - Customer eligibility and consent. - Capacity
constraints. - Existing campaign restrictions.

Do not optimise only for gross revenue or transaction count.

Retain the existing Monte Carlo offer optimiser and extend it where
appropriate.

------------------------------------------------------------------------

## 6. Dynamic Business Objectives

Introduce the concept of business objectives.

Different merchants may have different priorities, and the engine should
adapt its recommendations accordingly.

Possible objectives:

1.  Increase average order value.
2.  Increase total revenue.
3.  Improve profit margins.
4.  Reduce inventory wastage.
5.  Increase repeat customers.
6.  Reactivate lapsed customers.
7.  Improve sales during slow hours.
8.  Increase cross-selling and upselling.
9.  Improve customer retention.

The merchant should be able to select a primary objective during
onboarding and modify it later.

The recommendation engine should prioritise strategies that align with
the selected objective.

For example:

A bakery selecting "Reduce inventory wastage" should receive
recommendations focused on perishable inventory and demand patterns.

A salon selecting "Increase average bill value" should receive
recommendations focused on service combinations and upselling.

------------------------------------------------------------------------

## 7. Continuous Learning: Measure, Learn and Rotate Offers

I want MerchantMind to become a self-improving system.

After an offer is approved, activated and completed, the system must
analyse its actual performance.

Do not consider an offer successful merely because sales increased.

Measure the actual incremental impact against an appropriate control
group or switchback experiment.

Track:

-   Revenue before and after the campaign.
-   Incremental transactions.
-   Average transaction value.
-   Incremental contribution profit.
-   Offer redemption rate.
-   New customers acquired.
-   Repeat customer behaviour.
-   Customer retention.
-   Inventory wastage reduction, when data is available.
-   Campaign cost.

Compare actual performance against the original prediction.

### Learning mechanism

Feed campaign outcomes back into the ML engine.

The system should learn:

-   Which offer types work best for a particular category.
-   Which offers work best for a specific merchant.
-   Which customer segments respond to which offers.
-   Which time slots work best.
-   Which discount depths produce the highest incremental profit.
-   Which combinations of products or services perform best.

Extend the existing contextual Thompson Sampling bandit.

Use hierarchical learning:

**Category-level prior → Merchant-level learning → Campaign-level
feedback.**

This is particularly important for new merchants who have limited
historical transaction data.

A new salon should be able to benefit from learnings across other
salons, while the system gradually adapts to its own customers and
transaction patterns.

### Dynamic offer rotation

Introduce an offer lifecycle and rotation mechanism.

For example:

-   Campaign A: Haircut + hair spa combo.
-   Campaign B: Weekday afternoon discount.
-   Campaign C: Lapsed customer reactivation.

After measuring campaign performance, the system should decide whether
to:

1.  Continue the successful offer.
2.  Improve its discount or pricing.
3.  Change its target audience.
4.  Change its time slot.
5.  Test another offer strategy.
6.  Stop an underperforming offer.

Avoid continuously repeating the same offer to the same customers.

Prevent offer fatigue and unnecessary discounts.

The engine should prioritise profitable incremental growth over campaign
volume.

------------------------------------------------------------------------

## 8. Merchant Dashboard Enhancements

Extend the existing dashboard to make this intelligence visible.

### A. Business Profile

Display: - Business category. - Subcategory. - Business description. -
Products/services. - Business objectives. - Margin and discount
preferences.

Allow the merchant to edit the information.

### B. AI Business Insights

Introduce a new section called **"Business Growth Insights"**.

Display actionable insights such as:

-   "Your average bill value is ₹350. Customers who purchase haircuts
    frequently do not purchase hair spa services. A combo offer may
    increase your average bill value."
-   "Your bakery experiences a consistent decline in cake sales after 9
    PM. Consider a targeted clearance campaign for eligible unsold
    inventory."
-   "Your regular customers are visiting less frequently this month.
    Consider a loyalty-based reactivation campaign."

Every insight should be backed by actual available data.

### C. Recommended Offers

Each recommendation card should display:

-   Recommended offer.
-   Business objective.
-   Why this offer was selected.
-   Target customer segment.
-   Applicable time slot.
-   Expected revenue uplift.
-   Expected incremental profit.
-   Expected average basket value uplift, where relevant.
-   Estimated campaign cost.
-   Confidence/uncertainty range.
-   Key assumptions and risks.

Provide Approve, Edit and Reject options.

### D. Campaign Performance

Show: - Active and completed campaigns. - Offer performance. - Predicted
versus actual results. - Incremental profit. - Customer response. -
Winning and underperforming strategies. - Recommendations for the next
campaign.

### E. Business Growth Scorecard

Introduce a simple scorecard that tracks improvements over time:

-   Revenue growth.
-   Average order value.
-   Repeat customer rate.
-   Incremental profit.
-   Offer effectiveness.
-   Inventory wastage reduction, where supported.

Do not create an arbitrary AI-generated score. Every metric should have
a defined calculation and data source.

------------------------------------------------------------------------

## 9. Architecture and Implementation Requirements

Study the existing architecture before deciding how to implement this
feature.

Extend existing components instead of duplicating them.

Consider introducing or extending the following modules:

-   `business_classifier.py`
-   `category_taxonomy.py`
-   `business_profile.py`
-   `industry_research.py`
-   `strategy_generator.py`
-   `candidate_generator.py`
-   `category_features.py`
-   `offer_ranker.py`
-   `campaign_learner.py`
-   `offer_rotation.py`

These are suggested responsibilities, not mandatory filenames. Follow
the existing repository conventions.

Extend the existing database models to support:

-   Merchant business profiles.
-   Category and subcategory taxonomy.
-   Product/service catalogue, if available.
-   Business objectives.
-   Industry research and strategy library.
-   Offer strategy candidates.
-   Category-level ML priors.
-   Merchant-level model state.
-   Campaign performance history.
-   Offer rotation history.

Ensure that the existing transaction ingestion, forecasting, customer
segmentation, offer optimisation, approval workflow and campaign
measurement continue working.

Maintain clear separation between:

**LLM responsibilities** - Understanding merchant descriptions. -
Category classification. - Industry research. - Generating strategy
candidates. - Explaining recommendations. - Generating offer copy. -
Conversational interaction.

**ML/analytics responsibilities** - Transaction analysis. - Demand
forecasting. - Customer segmentation. - Basket analysis. - Offer
response prediction. - Profit optimisation. - Candidate ranking. -
Campaign evaluation. - Continuous learning.

The LLM must not invent revenue, margin, transaction or
campaign-performance numbers.

All numerical recommendations must originate from deterministic
analytics or ML outputs.

------------------------------------------------------------------------

## 10. Safety and Business Guardrails

Maintain the existing human-in-the-loop approval workflow.

No customer-facing campaign should be activated without merchant
approval.

Additional requirements:

-   Never recommend a discount that violates merchant-defined margin
    constraints.
-   Never assume inventory or expiry information that is not available.
-   Do not recommend offers that are likely to create negative
    incremental profit.
-   Show uncertainty where historical data is insufficient.
-   Clearly distinguish observed data from estimated values.
-   Do not expose raw customer information to the LLM.
-   Respect customer messaging consent and opt-outs.
-   Maintain audit logs for recommendations, approvals and campaign
    execution.
-   Avoid repeatedly targeting customers with promotions.

For new merchants with insufficient historical data, use category-level
priors and conservative recommendations.

------------------------------------------------------------------------

## 11. Testing and Validation

Create comprehensive tests for the new functionality.

At minimum, validate these scenarios:

**Scenario 1: Bakery** - Merchant describes a bakery. - System
classifies it correctly. - Engine identifies relevant bakery
strategies. - Late-night clearance and product bundling are
considered. - Recommendations respect margins and inventory
availability.

**Scenario 2: Salon** - Merchant describes a barber shop. - System
identifies personal care/salon category. - Engine identifies
cross-selling and service bundling opportunities. - Haircut + hair spa
combo is evaluated against individual service margins. - Recommendation
optimises incremental contribution profit.

**Scenario 3: Kirana Store** - System identifies complementary
purchasing behaviour. - Generates basket-value improvement strategies. -
Recommends relevant product bundles.

**Scenario 4: New Merchant** - Merchant has very little transaction
history. - Category-level priors are used. - Recommendations show wider
uncertainty. - System avoids overconfident predictions.

**Scenario 5: Campaign Learning** - A campaign is approved and
completed. - Actual outcomes are measured against control. - Model
parameters are updated. - Subsequent recommendations adapt based on the
results.

**Scenario 6: Poor Campaign Performance** - An offer generates higher
revenue but lower incremental profit. - System identifies that it was
not economically successful. - The strategy is modified or discontinued.

**Scenario 7: Offer Rotation** - Multiple campaigns are evaluated. - The
system avoids repeatedly recommending the same ineffective strategy. -
Successful strategies are retained or improved.

------------------------------------------------------------------------

## 12. Implementation Approach

Please follow this order:

**Phase 1: Codebase Understanding** - Inspect the entire existing
repository. - Understand the current ML engine and offer recommendation
flow. - Identify existing reusable components. - Document architectural
changes required. - Identify dependencies and missing capabilities.

**Phase 2: Internet Research and Category Taxonomy** - Research popular
merchant business categories, particularly in India. - Develop a
scalable category/subcategory taxonomy. - Research industry-specific
promotional and growth strategies. - Create a structured category
strategy library.

**Phase 3: Merchant Business Profiling** - Implement merchant
description input. - Implement AI-powered category classification. -
Persist merchant profiles. - Add business objectives and relevant
merchant preferences.

**Phase 4: Intelligence and ML Engine** - Implement category-aware
candidate generation. - Integrate merchant transaction and customer
analytics. - Evaluate candidates using expected incremental profit. -
Extend the existing offer optimiser and contextual bandit.

**Phase 5: Continuous Learning** - Integrate campaign performance
feedback. - Update category and merchant-level learning. - Implement
offer rotation. - Prevent offer fatigue.

**Phase 6: Dashboard Integration** - Add Business Profile. - Add
Business Growth Insights. - Enhance Recommended Offers. - Enhance
Campaign Performance. - Add Business Growth Scorecard.

**Phase 7: Testing and Demo** - Run all existing tests. - Add the new
category-specific scenarios. - Test the complete merchant
onboarding-to-campaign-learning lifecycle. - Ensure the existing
functionality has not regressed.

------------------------------------------------------------------------

## 13. Important Instructions

1.  Do not build a static rule-based system that simply maps a bakery to
    a bakery discount and a salon to a salon combo. Category-specific
    rules can generate initial candidates, but ML and analytics must
    evaluate which strategy is actually suitable.

2.  Do not make the LLM responsible for deciding which discount is
    profitable. Use deterministic calculations and ML predictions.

3.  Do not rely entirely on internet research. Merchant transaction
    history must remain the primary source of merchant-specific
    decisions.

4.  Use category-level knowledge to solve the cold-start problem for new
    merchants.

5.  Support multiple business categories and allow the taxonomy to
    expand.

6.  Keep the existing MerchantMind architecture, UI design language and
    functionality wherever possible.

7.  All recommendations must explain WHY they were generated and WHAT
    business objective they improve.

8.  Distinguish between synthetic data, actual merchant data and
    estimated assumptions throughout the dashboard.

9.  If external APIs, web search providers or integrations are
    unavailable, implement clean adapters and usable mock/fallback
    functionality. Do not pretend that external integrations are
    working.

10. Prioritise a functional end-to-end implementation over introducing
    unnecessary complexity or additional technologies.

11. Do not stop after creating architecture documents or suggesting
    implementation plans. Implement the feature, integrate it into the
    existing application and test it.

12. Do not remove or break any existing MerchantMind capabilities.

------------------------------------------------------------------------

## Expected Final Outcome

I want MerchantMind to behave like an intelligent business consultant
for every merchant.

A bakery owner should receive bakery-specific growth strategies.

A barber should receive service-bundling and upselling recommendations.

A kirana owner should receive basket-value and customer-retention
recommendations.

A restaurant owner should receive food-bundling and demand-based
promotions.

Most importantly, the system should continuously learn from the
merchant's actual business outcomes.

**The final product should follow this intelligence loop:**

Merchant Onboarding → Business Understanding → Category Classification →
Industry Research → Transaction Analytics → Strategy Generation →
ML-Based Offer Evaluation → Merchant Approval → Campaign Execution →
Performance Measurement → Model Learning → Dynamic Offer Rotation.

The ultimate goal is to make MerchantMind a genuine AI business growth
partner that helps merchants make better business decisions and increase
their incremental profitability, rather than just suggesting discounts
during slow hours.

Start by inspecting the existing codebase and preparing a concise
implementation plan. Then proceed with implementation.
