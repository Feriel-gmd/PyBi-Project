# PyBI-Studio demonstration data

These files are packaged, read-only gallery sources. The application copies their exact bytes into an account-owned project's `v1 · Original` dataset versions. `v2 · Processed` is a separate derived version; it does not alter the packaged files or v1. SHA-256 values below identify the checked-in source bytes.

## Retail & Customer Analytics — Olist

Source: [Olist Brazilian E-Commerce Public Dataset](https://www.kaggle.com/datasets/olistbr/brazilian-ecommerce). The source is anonymized marketplace data with approximately 100,000 orders from 2016–2018. Its published license is CC BY-NC-SA 4.0; retain attribution and non-commercial/share-alike terms if distributing derived data.

| CSV | Rows × columns | Grain and primary relationships |
| --- | ---: | --- |
| `olist_orders_dataset.csv` | 99,441 × 8 | One row per `order_id`; `customer_id` → customers. |
| `olist_customers_dataset.csv` | 99,441 × 5 | One row per `customer_id`; customer geography and location IDs. |
| `olist_order_items_dataset.csv` | 112,650 × 7 | One row per order item; repeated `order_id` → orders, `product_id` → products, `seller_id` → sellers. |
| `olist_order_payments_dataset.csv` | 103,886 × 5 | One row per payment; `order_id` repeats when an order has multiple installments/payments. |
| `olist_order_reviews_dataset.csv` | 99,224 × 7 | Review rows by `review_id` and `order_id`; order IDs can repeat. Review comments are often missing. |
| `olist_products_dataset.csv` | 32,951 × 9 | One row per `product_id`; category names can be missing. |
| `olist_sellers_dataset.csv` | 3,095 × 4 | One row per `seller_id`; includes location IDs. |
| `product_category_name_translation.csv` | 71 × 2 | Portuguese to English category lookup; some product categories have no translation. |

`geolocation.csv` (1,000,164 × 5 in the supplied archive) is omitted from the gallery copy because it is substantially larger than the other tables and postal-code prefixes are not unique join keys. It remains in the user's downloaded archive. The app also limits an individual upload to 50 MiB. Child tables have different row grains: aggregate items, payments, and reviews to `order_id` before joining them together at order grain to avoid row multiplication. Some original tables contain nulls and some source-key relationships are incomplete; these are preserved for profiling and join validation.

## Bank Marketing

Source: [UCI Bank Marketing](https://archive.ics.uci.edu/dataset/222/bank%2Bmarketing), DOI [10.24432/C5K306](https://doi.org/10.24432/C5K306), CC BY 4.0.

| CSV | Rows × columns | Targets and cautions |
| --- | ---: | --- |
| `bank-additional-full.csv` | 41,188 × 21 | `y` is the yes/no term-deposit subscription target. Includes 20 input fields, no nulls, and 12 exact duplicate rows. |

This full file is ordered by date and spans May 2008 through November 2010. `duration` is known only after a call and is a target-leakage feature for a model intended to predict before contact. `campaign` describes contacts in the current campaign and should also be evaluated against the intended prediction timing. Sample charts compare contact groups and outcomes; they are descriptive, not causal.

## AI4I 2020 Predictive Maintenance

Source: [UCI AI4I 2020 Predictive Maintenance Dataset](https://archive.ics.uci.edu/dataset/601/ai4i%2B2020%2Bpredictive%2Bmaintenance%2Bdataset), DOI [10.24432/C5HS5C](https://doi.org/10.24432/C5HS5C), CC BY 4.0.

| CSV | Rows × columns | Targets and cautions |
| --- | ---: | --- |
| `ai4i2020.csv` | 10,000 × 14 | `Machine failure` is the binary target. Includes product type, air/process temperature, rotational speed, torque, tool wear, and five failure-mode labels. |

This dataset is synthetic. It has no missing cells or exact duplicate rows and includes deliberately generated failure cases. For machine-failure prediction, exclude `TWF`, `HDF`, `PWF`, `OSF`, and `RNF` from predictors because they describe failure modes/outcomes. `UDI` and `Product ID` are identifiers, not useful generalizing features. The dataset has no timestamp column, so the gallery uses feature/outcome charts rather than presenting it as time-series data.

## Source file integrity

The CSV bytes were copied from the supplied source archives without edits. Values shown here were checked against the supplied archives and the packaged CSV headers.

| File | SHA-256 |
| --- | --- |
| `olist_customers_dataset.csv` | `983a422239e1712ded753b3bf9ecf47dc73f144d306029dcfa99e70a226883d2` |
| `olist_order_items_dataset.csv` | `0bc4d068c4fe38cbb01bd90e8746e3c613fe7b4baef75fab7b0e329701c3e279` |
| `olist_order_payments_dataset.csv` | `4f713964f2815dbbaa40b9488268c55aac3627bfce5aa96cf58d1f3616de3cc0` |
| `olist_order_reviews_dataset.csv` | `012b61c7593e34f51fa614efdf802b9c7056ce6aae5307ddb93236e7cfc797d7` |
| `olist_orders_dataset.csv` | `8df58ef3d2d7e9944010f7beecd9b75367f5588ec6e3c91cec19ae3345ef9ecf` |
| `olist_products_dataset.csv` | `3e6569628a17fbc75fd206ee357b59e20364b9afa90f5b6cd5b4d624c58aa9cc` |
| `olist_sellers_dataset.csv` | `1f643d2b950373b85735e7794b20986f528d7a000432e7c6f9bcbb44d0846a0e` |
| `product_category_name_translation.csv` | `a81f0d1f27b27e7293f761bc79e3ce8f348ee39c4b3ed3e49bde38f478586278` |
| `bank-additional-full.csv` | `74adfc578bf77a7ff4bb1ba4a9f8709d9e3c6907342959c2c8416847e0afb4d8` |
| `ai4i2020.csv` | `dc6630cd9b1f0f853922fad78a1b6436570d3f1ec863f1dd5c4340ac56bc8a8e` |
