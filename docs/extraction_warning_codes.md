# Extraction warning codes

The CV extraction writes its warnings as English sentences. The demo workbench (`/api/v1`) shows them as they are. In the candidate and recruiter spaces (`/api/v2`), each warning also carries a **stable code** and **parameters**, so the interface explains it in French, English or Arabic, in plain words.

## Contract

`GET /api/v2/me/cv/versions/{id}` (and the upload response) and `GET /api/v2/orgs/{org}/jobs/{job}/review-queue` return, next to the unchanged `warnings` list:

```json
"warning_details": [
  { "code": "extraction_partial", "params": {}, "message": "Deterministic extraction is partial; …" },
  { "code": "field_not_identified", "params": { "field": "linkedin_url" }, "message": "linkedin_url could not be reliably identified." }
]
```

- **Same warnings, same order.** `message` is the original English sentence. The interface shows it as a fallback when it does not know the code, or a field or section name in the parameters.
- **Names only.** Parameters hold field or section names of the extraction (`field`, `section`), never a value read from the CV.
- **Unknown sentence.** A sentence that matches no template gets the code `unrecognized`, and the interface shows the sentence itself.

## Codes are read from the sentences

The extraction logic is unchanged and still writes its sentences, word for word: the recorded evaluations and every stored CV version (encrypted) hold them. `app/services/warning_codes.py` keeps one template per sentence, and `describe()` turns a sentence back into its code and parameters. Versions stored before the codes existed therefore get codes too.

| Code | Parameters | Origin |
|---|---|---|
| `pages_without_text` | — | `pdf.py` |
| `rotated_text_omitted`, `two_column_order` | — | `layout.py` |
| `extraction_partial`, `name_from_header`, `multiple_phone_numbers`, `language_not_identified`, `skills_from_dictionary` | — | `extraction.py` |
| `multiple_contact_values_first_kept`, `multiple_contact_values` | `field` | `extraction.py` |
| `field_not_identified` | `field` | `extraction.py` |
| `incomplete_entry_omitted`, `section_text_unmapped` | `section` | `extraction.py` |
| `invalid_value_omitted`, `ambiguous_value` | `section`, `field` | `extraction.py`, `records.py` |
| `unrecognized_month`, `unrecognized_date`, `ambiguous_date_ranges`, `description_truncated`, `entry_from_source_order` | `section` | `records.py` |
| `ambiguous_location`, `uncertain_employer_details`, `ambiguous_institution` | — | `records.py` |
| `model_assisted`, `model_unavailable` | — (the technical detail of a failure is not returned) | `llm.py`, demo only |

## Interface

`src/public/WarningSummary.tsx` is used by the candidate's CV review and by the recruiter's review queue.

- **Summary.** One visible sentence gives the number of points to check, for example « Vérifiez ces 3 points avant de valider ».
- **Details.** The detailed list is folded below it. It keeps the review colours of its container, never red.
- **Fields not found.** They are grouped into one line, at the place of the first one: « Nous n'avons pas trouvé votre lien LinkedIn, votre lien GitHub et vos certifications : ajoutez ces informations si besoin. »
  - The candidate reads « votre … ». The recruiter reads a neutral wording: « Le CV ne mentionne pas … ».
  - The list is joined with `Intl.ListFormat` in the interface language.
- **Translations.** They live under `extraction` in `src/i18n/{fr,en,ar}.ts`. A fallback line keeps `lang="en"` and `dir="ltr"`.

## Guards

- `tests/test_warning_codes.py` covers:
  - expected codes and parameters, and the round trip of every template;
  - a scan of the pipeline sources, so that a new warning sentence without a template fails;
  - the warnings of every fictional CV of the fixtures;
  - a cross-check that `fr.ts` translates every code, and every 4xx error code of `/api/v2`.
- The API tests check `warning_details` in the candidate space and in the review queue.
- `src/test/extractionWarnings.test.tsx` covers the three languages, both audiences, grouping and fallbacks.
- `candidate-smoke.mjs` (French), `recruiter-smoke.mjs` (French) and `rtl-smoke.mjs` (Arabic) fail if an English warning appears in the interface.

## Other server texts in the account spaces

- **API errors.** They already had stable codes. Any code an account page does not handle itself is now looked up in every translated namespace (`common.errors.codes`, `candidate.errors`, `candidate.blocked`, `applications.errors`, `recruiter.errors`) before the English `message` is used as a fallback. 14 codes of `/api/v2` had no translation and are now translated.
- **Parsing codes.** The interface translated `textless_pdf`, but the backend sends `no_extractable_text`, so the interface now translates `no_extractable_text`. `text_limit_exceeded` is translated too.
- **Evidence fields.** The CV field of a piece of evidence (`experience.0.description`) is shown as « Expérience n°1 · Description ». An unknown path stays as it is.
