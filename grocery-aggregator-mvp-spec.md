# Grocery Basket Aggregator MVP

Version: 0.1  
Status: product specification for design and implementation  
Product owner: the user  
Audience: AI designers and developers working on this application

## 1. Mandatory language and collaboration rules

This specification is written in English for implementation clarity. This does not change the user's communication language.

- Respond to the user in Russian, including questions, progress updates, explanations, implementation reports, and handoff summaries, unless the user explicitly requests another language.
- Write all user-facing application text in Russian: navigation, buttons, field labels, tooltips, validation, errors, loading states, empty states, recommendation explanations, and export labels.
- Use English for internal code identifiers where appropriate. Do not translate brand names, URLs, or technical identifiers unnecessarily.
- Preserve the product owner's requirements. Distinguish confirmed requirements from proposed defaults and unresolved decisions.
- Do not invent prices, stock, delivery times, product attributes, fees, completed integrations, or test results.
- Deliver complete implementation within the agreed scope. Do not present placeholders, unfinished stubs, or demonstration data as working integrations.
- Do not ask the user to repeat decisions already recorded here. Ask a focused question only when an unresolved decision materially blocks work.

## 2. Product objective

Build a personal grocery basket comparison application. The user supplies a shopping list and an address. The application recommends where to obtain the basket based on total payable price and time.

The first release runs locally on the user's computer and is accessed through a desktop browser on localhost. A Telegram bot, phone interface, or hosted product may be added later.

Each purchase option in the MVP uses exactly one store. The application recommends a purchase; it does not place an order.

The three primary recommendation categories are fastest, cheapest, and balanced. Price has greater importance than time in the user's initial preference, with an adjustable price/time slider.

## 3. Scope

### Included

- Local browser interface and local backend.
- One saved user address, editable by the user.
- Manual configuration of stores and travel times.
- Excel (.xlsx) shopping-list import.
- Review and correction of imported requirements before searching.
- Store-specific collection of product prices, availability, fees, and delivery estimates where actually accessible.
- Product matching against required attributes and size tolerances.
- Separate purchase options for in-store shopping, pickup, courier delivery, and robot delivery when supported.
- Complete-basket recommendations and explicitly identified incomplete alternatives.
- Itemized total cost and time estimates.
- Visible check timestamps and source failures.
- Locally saved settings and comparison results.

### Deferred

- Splitting a basket across two or more stores.
- CSV and free-text import. Retain an architecture that allows these input methods later.
- Map APIs and automatic route calculations.
- Telegram bot and mobile-specific interface.
- Checkout, payment, and automatic transfer of a basket to a store app.
- Loyalty cards, subscriptions, personal coupons, and personalized discounts.
- Short-expiry clearance offers.
- Background price monitoring and automatic periodic refresh.

The store list will be supplied separately by the product owner. Do not invent the required stores.

## 4. Decisions and proposed defaults

Confirmed decisions include local browser delivery, Excel first, one store per basket, manual travel times, no personalized discounts, comparison on demand, and recommendations without checkout.

The following are proposed defaults rather than approved product-owner decisions:

| Decision | Proposed default |
| --- | --- |
| Shopping duration | 20 minutes, editable |
| Initial balance preference | 75% price, 25% time |
| Delivery ranges | Display the range; sort using the upper bound |
| Public promotions | Include only unconditional publicly available discounted prices |
| Missing size tolerance | Exact requested size, clearly shown before comparison |
| Package substitution | No automatic substitution of one package with multiple smaller packages |
| Excel schema | The schema in section 7 |

State material assumptions in Russian before implementing them. Do not silently present proposed defaults as explicit user decisions. Keep adjustable settings configurable.

## 5. Domain model

| Entity | Meaning |
| --- | --- |
| Shopping-list item | A user requirement, including quantity, package size, tolerance, and required attributes |
| Store product | A specific sellable product with source data |
| Store location or delivery zone | The concrete physical branch or address-dependent service area |
| Fulfillment method | In-store shopping, pickup, courier delivery, or robot delivery |
| Purchase option | A store location or delivery zone, fulfillment method, and matched basket |
| Comparison run | A timestamped evaluation of a specific input basket and settings |

Prices and stock must be associated with the actual branch or delivery zone and fulfillment method. A chain-wide product listing is not proof of local availability.

Do not assume that delivery prices equal shelf prices. Treat a store's in-store and delivery options independently unless the source confirms equivalence.

## 6. Main journey

1. The user saves an address.
2. The user configures stores and their supported fulfillment methods.
3. The user enters walking time in one direction for physical stores.
4. The user uploads an Excel file.
5. The application displays parsed requirements and row-level errors.
6. The user corrects errors and confirms ambiguous requirements.
7. The user presses «Сравнить корзину».
8. The application displays progress by store.
9. The application displays recommendations and source limitations.
10. The user opens option details and makes the purchase independently.

Searching occurs on demand. Editing the basket or relevant settings invalidates the displayed comparison and shows «Список изменён. Обновите сравнение». Do not silently reuse results as if they reflected changed inputs.

## 7. Excel import contract

Proposed first-release format: one worksheet containing one header row and one row per shopping-list requirement. Provide a downloadable example template with Russian column names.

| Название | Количество упаковок | Размер упаковки | Единица | Допуск размера | Обязательные характеристики |
| --- | ---: | ---: | --- | ---: | --- |
| Молоко | 2 | 1000 | мл | 100 | Жирность 3,2% |
| Хлеб | 1 | 400 | г | 50 | Ржаной |
| Пармезан | 1 | 200 | г | 20 | Выдержка не менее 6 месяцев |

These rows are illustrative requirements, not the user's actual basket.

Rules:

- Quantity refers to packages and must be a positive integer.
- Package size must be positive; tolerance must be nonnegative.
- Tolerance applies to each package, not the combined basket quantity.
- Two 1000 ml packages with a 100 ml tolerance means two packages, each between 900 and 1100 ml inclusive.
- A missing tolerance uses exact size under the proposed default. Make this explicit in the review screen.
- Normalize compatible units, including liters to milliliters and kilograms to grams. Never interchange mass and volume without a valid product-specific conversion.
- Brand is unrestricted unless explicitly included in required attributes.
- Do not silently discard malformed rows or reinterpret ambiguous values. Show the affected row and an actionable Russian error.
- Do not automatically replace one requested package with multiple smaller packages in the first release.
- Keep original imported text alongside normalized requirements so the user can verify interpretation.

## 8. Product matching

A confirmed match must satisfy product type, all mandatory attributes, package-size bounds, and required quantity.

Examples:

- Rye bread must not be replaced with white wheat bread.
- A required fat percentage must be respected unless an explicit tolerance has been provided.
- Any brand of Parmesan is acceptable when brand is unrestricted, but a required maturation period must be supported by source data.
- Missing maturation information does not establish compliance with a six-month minimum.

Use four distinct item states:

| State | Russian label | Meaning |
| --- | --- | --- |
| Confirmed match | Подобрано | All mandatory requirements are supported by available data |
| Needs clarification | Нужно уточнение | A candidate exists but interpretation or evidence is insufficient |
| No suitable match | Не найдено | No suitable available product was found in successfully checked data |
| Check failed | Не удалось проверить | The source could not be checked reliably |

Do not convert a source error into an out-of-stock statement. Do not count unresolved candidates as confirmed matches.

Proposed selection rule: choose the lowest-cost confirmed match for the required number of packages. Show the selected product, its attributes, package size, quantity, unit price, line total, and source link when available.

## 9. Price calculation

Total payable = product subtotal + delivery + assembly + service fee + other mandatory charges.

- Show the total prominently and list components separately.
- For in-store shopping, show a prominent total even when it equals the product subtotal.
- Unknown fees remain unknown; never substitute zero.
- An option with an unconfirmed total cannot automatically win «Дешевле».
- Check minimum order thresholds for delivery and pickup where applicable.
- If the basket fails a threshold, mark that option unavailable for this basket. Do not automatically add unwanted goods.
- Recalculate basket-dependent charges when the basket changes, including incomplete-basket comparisons.
- Exclude personalized offers, subscription prices, loyalty-only prices, and short-expiry clearance offers in the MVP.
- Proposed policy: include unconditional public promotions and display the applicable current price.

## 10. Time calculation

### In-store shopping

Total time = outbound travel + shopping duration + return travel.

Manual travel input is explicitly labeled «Пешком в одну сторону, минут». Proposed MVP assumption: outbound and return travel times are equal. Proposed default shopping duration is 20 minutes and is editable.

### Delivery

Use the source's address-specific delivery estimate. Preserve a range such as 25–40 minutes on the card. Proposed sorting rule: use the upper bound.

Courier and robot delivery are separate options when the source offers both. Do not automatically choose a robot merely because it is assumed cheaper; compare actual price, time, and availability.

### Pickup

Include order preparation and the collection trip. Preparation may overlap with outbound travel, so define and disclose the calculation when the source supports the necessary inputs. Do not invent a ready time or double-count overlapping time. If a reliable total cannot be calculated, mark the estimate unconfirmed.

Walking to a shop and collecting a preordered basket are distinct modes; do not assume pickup requires the full in-store shopping duration.

## 11. Complete and incomplete baskets

Primary recommendations use feasible complete baskets with confirmed required attributes. An unknown total prevents a cheapest award; unknown time prevents a fastest award. Balanced ranking requires both values to be confirmed.

Incomplete baskets appear separately as supplementary alternatives. They must not outrank complete baskets merely because they contain fewer products.

For a comparison between a complete and incomplete option:

1. Identify the same requested shopping-list positions present in both.
2. Compare the required quantities of these shared positions.
3. Show the difference in the shared product subtotal.
4. Separately show actual fees and total payable for each actual basket.
5. List the omitted positions and show coverage, such as «Найдено 8 из 10 позиций».
6. Keep the complete basket and its full total visible.

Different stores may supply different acceptable brands or package sizes within the user's tolerance. Disclose those differences; describe the comparison as shared requested positions rather than identical SKUs.

Never label the difference between a ten-item basket and an eight-item basket as savings without the shared-position comparison. If the incomplete order fails its minimum threshold, it is not a feasible delivery alternative.

If no complete option exists, state this explicitly and display partial results. Show unresolved and source-failed positions separately from confirmed missing items.

## 12. Ranking

### Fastest — «Быстрее»

Sort feasible complete options by confirmed total time ascending. Break ties using confirmed total payable where available.

### Cheapest — «Дешевле»

Sort feasible complete options by confirmed total payable ascending. Break ties using confirmed time where available.

### Balanced — «Баланс»

Provide a slider labeled «Важнее цена» and «Важнее время».

Proposed initial algorithm, subject to product-owner review:

- Use feasible complete options with confirmed cost and time.
- Normalize price and time separately over this candidate set using min-max normalization.
- normalized_price = (price - minimum_price) / (maximum_price - minimum_price).
- normalized_time = (time - minimum_time) / (maximum_time - minimum_time).
- If all values of a metric are equal, its normalized contribution is zero for every candidate.
- score = price_weight × normalized_price + time_weight × normalized_time.
- Weights sum to 1. The proposed initial weights are 0.75 for price and 0.25 for time.
- Lower scores rank higher. Break exact score ties by lower total payable, then shorter time.
- Recalculate ranking when the slider changes without fetching all sources again, provided basket and source data have not changed.

An option that is both more expensive and slower than another otherwise comparable option must not win the balanced category. At slider endpoints, use tie-breaking to respect this rule.

Explain tradeoffs with actual price and time differences. Do not present the score as a monetary saving or claim mathematical optimality beyond the observed candidates. The same option may win multiple categories.

## 13. Screens and interactions

### Basket screen

- Excel upload and example-template download.
- Editable table of imported requirements.
- Quantity, size, tolerance, and required-attribute controls.
- Row errors and clarification requests.
- Current saved address.
- Primary action «Сравнить корзину».

### Stores and settings screen

- Saved address editor.
- Configured stores and their addresses or delivery zones.
- Add, edit, disable, and re-enable stores.
- Supported fulfillment methods.
- Manual one-way travel time.
- Shopping-duration setting.
- Price/time preference.

Disabled stores remain saved but do not participate in subsequent comparisons.

### Results screen

Use three desktop columns: «Быстрее», «Дешевле», «Баланс». Each shows the top option and supports browsing the remaining ranked options through an expandable wheel-style picker inspired by a phone time selector.

Picker behavior:

1. Clicking opens the picker.
2. Scrolling previews an option.
3. Clicking the previewed option confirms it.
4. Clicking outside cancels the unconfirmed preview.
5. Cancellation restores the previously confirmed option; initially this is the top-ranked option.

Show a meaningful alternative next to or directly below the main option when one exists. Example wording, for illustration only: «На 10 минут дольше, дешевле на 120 ₽». Generate actual statements from comparison results. Do not invent a tradeoff when no such option exists.

Each summary card shows:

- Store and fulfillment method.
- Prominent total payable.
- Product subtotal and fees as secondary details.
- Total time or delivery range.
- Basket coverage and confirmation status.
- Last-check timestamp.

The user requested large red figures for the total. Apply this preference with readable contrast and explicit labels; do not use color as the sole indicator of meaning.

### Option details

- Store, address or service zone, and fulfillment method.
- Prominent total payable and full charge breakdown.
- Time and its calculation basis.
- Matched products and their attributes.
- Missing and unresolved items.
- Source errors and unconfirmed amounts.
- Check timestamps and source links where available.

### Required application states

Design initial, loading, partial-success, successful, no-complete-basket, empty-result, invalid-file, unavailable-source, and stale-result states. All visible messages must be in Russian.

## 14. Architecture

| Component | Responsibility |
| --- | --- |
| Browser frontend | Import review, settings, progress, recommendations, details |
| Local backend | File processing, validation, collection orchestration |
| Store connectors | Source-specific retrieval and normalization |
| Matching module | Requirement checks and candidate selection |
| Calculation module | Cost, time, feasibility, coverage, ranking |
| Local storage | Settings, stores, baskets, timestamped comparison runs |

Keep business logic independent of the browser UI so a future Telegram interface can reuse it. Store-specific retrieval must not be mixed with ranking or UI code.

Each connector must report what it actually supports, including branch/zone selection, fulfillment methods, price, stock, quantity information, fees, and delivery estimates. Unsupported fields must remain explicitly unknown.

A failed connector must not prevent other sources from completing. Preserve successful partial results and show which sources failed.

Persist enough provenance to explain each result: source, branch or zone, fulfillment method, observed product data, check time, selected matches, charge components, and calculation inputs. Do not present old cached data as a fresh successful check.

Technology choices and library versions are not fixed by this document. The implementing model should choose an appropriate maintainable local stack and explain the choice briefly in Russian.

## 15. Source feasibility and honest delivery

The source list is pending. Automated access, address-specific availability, delivery fees, and estimates must be verified per store before committing to integration capabilities.

- Do not claim a working scraper from a product-search demo alone.
- Do not infer local stock from a global catalog.
- Do not infer delivery fees or times from generic marketing claims.
- If a source cannot provide a required field, expose the limitation and prevent unsupported ranking claims.
- Demonstration fixtures are allowed for design and development only when clearly labeled «Демонстрация» and isolated from real comparisons.
- An adapter interface or demo connector is not a completed real-store integration.

## 16. Acceptance criteria

1. A valid Excel file produces editable normalized requirements.
2. Invalid rows are identified before comparison with actionable Russian messages.
3. Mandatory product attributes, size bounds, and package counts are respected.
4. Unknown attributes never become confirmed matches automatically.
5. Total payable includes all known mandatory fees.
6. Unknown values are never silently replaced by zero.
7. Minimum order rules affect option feasibility.
8. Incomplete alternatives use shared-position comparisons and disclose omissions.
9. Source failure is distinguished from absence or out-of-stock results.
10. In-store, pickup, courier, and robot modes remain separate options.
11. Ranking follows the disclosed rules and handles ties and equal-value normalization.
12. The wheel picker correctly previews, confirms, and cancels choices.
13. Source check times and stale-input states are visible.
14. One failed store does not discard successful results from others.
15. Settings and stores survive application restart.
16. All user-facing UI and developer communication to the user are in Russian.
17. The complete import-to-recommendation journey is verified in a browser.
18. Demonstration data cannot be mistaken for real collected results.

## 17. Instructions for the implementing AI

Use this document as the product contract. Communicate with the user in Russian and implement a Russian-language interface.

First inspect the existing project and preserve relevant work. Identify unresolved source-access decisions and explicitly distinguish them from design choices you can make independently.

Implement the core flow: Excel import → requirement review → comparison → recommendations → option details. Keep map integration, Telegram, checkout, and multi-store splitting outside the MVP.

Separate store collection, product matching, calculations, storage, and UI. Validate real source capabilities before claiming that an integration is complete.

List material proposed defaults before implementation and retain the adjustable behavior specified here. Do not silently change confirmed requirements or expand scope.

Verify product matching, totals, minimum order handling, incomplete comparisons, and ranking with meaningful examples. Test the full interaction flow in a browser. Report completed functionality, actual verification, and remaining limitations in Russian.

## 18. Outstanding inputs

- The actual initial store list.
- Source access feasibility and any required account or address configuration for each store.
- Review of the proposed Excel schema and package-substitution restriction.
- Review of the proposed balanced ranking and initial slider position.
- Review of public-promotion treatment, delivery-range sorting, and shopping-duration default.

These unresolved inputs must not be silently converted into fictional data or claimed integrations.
