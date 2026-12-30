# AI Metadata Schema Reference

Defined in [ai_enrichment.py](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/app/schemas/ai_enrichment.py) and persisted in `document_enrichments` ([202612310004_ai_metadata_enrichment.sql](file:///D:/AI-Projects/siemens/Enterprise%20AI%20Knowledge%20Platform/supabase/migrations/202612310004_ai_metadata_enrichment.sql)).

## `AIMetadataOutput` Fields

| Field | Type | Constraints / Notes |
| --- | --- | --- |
| `title` | `str \| None` | Max 300 chars; `null` if insufficient evidence |
| `short_summary` | `str \| None` | Max 500 chars |
| `detailed_summary` | `str \| None` | Max 4000 chars |
| `document_type` | `str \| None` | Max 120 chars |
| `primary_category` | `str \| None` | Max 120 chars |
| `subcategories` | `list[str]` | Max 10 items, deduplicated |
| `keywords` | `list[str]` | Max 25 items, deduplicated |
| `topics` | `list[str]` | Max 15 items, deduplicated |
| `department_suggestion` | `str \| None` | Advisory suggestion only (max 120 chars) |
| `language` | `str \| None` | Max 64 chars |
| `named_entities` | `list[NamedEntityItem]` | Max 50 items (`name`, `entity_type`, optional `evidence`) |
| `important_dates` | `list[ImportantDateItem]` | Max 30 items (`label`, `date_value`, optional `evidence`) |
| `sensitivity_suggestion` | `SensitivitySuggestion` | Enum: `public`, `internal`, `confidential`, `restricted`, `unknown` (advisory only) |
| `confidence_scores` | `ConfidenceScores` | Required `overall` (`0.0`–`1.0`) + optional per-section scores |
| `evidence` | `list[EvidenceReference]` | Max 25 supporting excerpts (`field`, `excerpt`, optional `location`) |
| `insufficient_evidence_fields` | `list[str]` | Fields left `null`/`unknown` due to lack of evidence |

## `EnrichmentStatus` Lifecycle
- `pending` → `queued` → `processing` → `completed` | `failed` | `skipped_low_quality`
