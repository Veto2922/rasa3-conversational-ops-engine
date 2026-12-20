# Rasa NLU & Core Evaluation Report

> **Model:** `rasa/models/20261220-222643-visible-skin.tar.gz`  
> **Config:** `rasa/config.yml` (`language: en`, `recipe: default.v1`, `DIETClassifier`, `RegexEntityExtractor`, `FallbackClassifier` @ `0.45`, `MemoizationPolicy`, `RulePolicy` core fallback @ `0.30`, `TEDPolicy`)  
> **Source artifacts:** [docs/results/nlu/](results/nlu/) and [docs/results/core/](results/core/)

---

## 1. Executive Summary

| Evaluation Suite | Key Metric | Result | Notes |
| --- | --- | --- | --- |
| **NLU Intents** (`intent_report.json`) | Accuracy / Weighted F1 | **100.0% / 1.00** | 111 examples, 7 intents *(in-sample — see §5)* |
| **DIETClassifier Entities** (`DIETClassifier_report.json`) | Accuracy / Micro F1 | **100.0% / 1.00** | 121 entity spans, 5 entities *(in-sample)* |
| **RegexEntityExtractor** (`RegexEntityExtractor_report.json`) | F1 on regex/lookup entities | **1.00** | `shoe_model`, `shoe_size`, `order_code` (65 spans) |
| **Core Actions** (`story_report.json`) | Action Accuracy / Weighted F1 | **95.24% / 0.96** | 40 / 42 actions predicted correctly |
| **Core Conversations** (`story_report.json`) | Story Pass Rate | **60.0% (3 / 5)** | Both failures share 1 root cause (see §4) |

---

## 2. NLU Evaluation (`docs/results/nlu/`)

### 2.1 Intent Classification

Evaluated across **111 examples** in `rasa/data/nlu.yml` (7 trainable intents):

| Intent | Precision | Recall | F1-Score | Support |
| --- | --- | --- | --- | --- |
| `affirm` | 1.00 | 1.00 | 1.00 | 14 |
| `deny` | 1.00 | 1.00 | 1.00 | 14 |
| `goodbye` | 1.00 | 1.00 | 1.00 | 10 |
| `greet` | 1.00 | 1.00 | 1.00 | 10 |
| `inform` | 1.00 | 1.00 | 1.00 | 32 |
| `order_shoe` | 1.00 | 1.00 | 1.00 | 16 |
| `request_return` | 1.00 | 1.00 | 1.00 | 15 |
| **Weighted / Macro Avg** | **1.00** | **1.00** | **1.00** | **111** |

- **Confusion matrix:** [intent_confusion_matrix.png](results/nlu/intent_confusion_matrix.png)
- **Confidence histogram:** [intent_histogram.png](results/nlu/intent_histogram.png)

### 2.2 Entity Extraction

| Entity | Support | `DIETClassifier` F1 | `RegexEntityExtractor` F1 | Notes |
| --- | --- | --- | --- | --- |
| `shoe_model` | 36 | 1.00 | 1.00 | Covered by lookup table |
| `shoe_size` | 16 | 1.00 | 1.00 | Covered by regex pattern |
| `order_code` | 13 | 1.00 | 1.00 | Covered by regex pattern |
| `customer_name` | 18 | 1.00 | 0.00 | Free-text entity (DIET only, as designed) |
| `return_reason` | 38 | 1.00 | 0.00 | Free-text entity (DIET only, as designed) |
| **Micro Avg** | **121** | **1.00** | **0.6989** | Regex recall is 53.72% (65 / 121 spans) |

- **Charts:** [DIETClassifier_confusion_matrix.png](results/nlu/DIETClassifier_confusion_matrix.png), [RegexEntityExtractor_confusion_matrix.png](results/nlu/RegexEntityExtractor_confusion_matrix.png)
- **Note on `RegexEntityExtractor_errors.json`:** All 21 flagged entries are cases where free-text entities (`customer_name`, `return_reason`) are extracted by `DIETClassifier` only, while `RegexEntityExtractor` cleanly captures `shoe_model`, `shoe_size`, and `order_code`.

---

## 3. Core Dialogue Evaluation (`docs/results/core/`)

Evaluated against the 5 end-to-end stories in [rasa/tests/test_stories.yml](../rasa/tests/test_stories.yml):

| Metric | Value |
| --- | --- |
| Action Accuracy | **95.24%** (40 / 42 actions) |
| Macro Avg (P / R / F1) | 0.9556 / 0.9926 / **0.9627** |
| Weighted Avg (P / R / F1) | 0.9841 / 0.9524 / **0.9629** |
| Conversation Accuracy | **60.0%** (3 / 5 passed, 0 warnings) |

Only two actions scored below `1.00`:

| Action | Precision | Recall | F1-Score | Support |
| --- | --- | --- | --- | --- |
| `action_listen` | 1.0000 | 0.8889 | 0.9412 | 18 |
| `utter_default` | 0.3333 | 1.0000 | 0.5000 | 1 |

All other 13 actions (`order_form`, `return_form`, `action_create_order`, `action_create_return`, `action_deactivate_loop`, `action_reset_order_slots`, `action_reset_return_slots`, `utter_confirm_order`, `utter_confirm_return`, `utter_order_cancelled`, `utter_return_cancelled`, `utter_greet`, `utter_goodbye`) achieved **1.00 F1**.

- **Confusion matrix:** [story_confusion_matrix.png](results/core/story_confusion_matrix.png)
- **Errors:** [failed_test_stories.yml](results/core/failed_test_stories.yml)
- *Note:* `TEDPolicy_report.json` shows `0.00` entity F1 (12 spans) because Rasa Core policy evaluation does not run NLU entity extraction on those dialogue turns.

---

## 4. Root Cause Analysis of Failed Test Stories

Both failing stories in [failed_test_stories.yml](results/core/failed_test_stories.yml) failed on the **exact same single transition**:

1. `E2E order shoe happy path`:
   - After `action_create_order` → `slot_was_set: pending_confirmation: none`
   - Expected: `action_listen` — **Predicted: `utter_default`**
2. `E2E return happy path`:
   - After `action_create_return` → `slot_was_set: pending_confirmation: none`
   - Expected: `action_listen` — **Predicted: `utter_default`**

**Cause:** In [rasa/data/rules.yml](../rasa/data/rules.yml), the confirmation rules stop at `action_create_order` / `action_create_return` without modeling the trailing `slot_was_set: pending_confirmation: none` → `action_listen` step. As a result, `RulePolicy` falls back to `utter_default` instead of yielding control back to the user.

---

## 5. Limitations & Recommended Next Steps

1. **In-sample NLU test:** `rasa test nlu --nlu data/nlu.yml` evaluated on the training set itself, which inflates scores to `1.00`. Re-run with 5-fold cross-validation for realistic generalization metrics:
   ```cmd
   cd rasa
   uv run rasa test nlu --nlu data\nlu.yml --cross-validation --folds 5 --out ..\docs\results\nlu_cv
   ```
2. **Fix the 2 failing core stories:** Update the confirmation rules in [rasa/data/rules.yml](../rasa/data/rules.yml) to include `slot_was_set: [{pending_confirmation: none}]` and `action_listen` (and retrain + re-run `rasa test core`).
3. **Expand NLU data for production:** Add unseen paraphrases, typos, and out-of-scope utterances to properly tune `FallbackClassifier` (`threshold: 0.45`).
4. **Deduplicate overlapping entity extractors:** Consider dropping `shoe_model` / `shoe_size` / `order_code` redundancy only if duplicate extractor outputs cause downstream slot issues (currently benign with `from_entity`).
