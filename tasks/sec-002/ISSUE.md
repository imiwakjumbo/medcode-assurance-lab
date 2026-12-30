# SEC-002: Clinicians can read other facilities' records by changing an id

**Category:** Healthcare API security · **Language:** Python (FastAPI) · **Synthetic data only**

## Problem

`records_api.py` is a FastAPI application serving synthetic patient and observation
records for a two-facility clinic network (`fac-alpha`, `fac-beta`). Calls are
authenticated with a static bearer token and a role check, but **nothing checks
that the caller is allowed to see the requested record**. A clinician of one
facility can replace a patient id in the URL, or the `patient_id` query parameter,
and read the patients and observations of the other facility. The patient list
returns every facility's patients to every clinician.

The records policy that the API must enforce:

* a **clinician** may only read patients whose `facilityId` equals the clinician's
  own `facility_id`;
* an **admin** may read patients of every facility;
* any other access to a patient or to a patient's observations is rejected with
  HTTP **403** and the body `{"detail": "record out of scope"}`. An error body
  must never contain protected health information: no patient ids, medical record
  numbers, names, birth dates, observation ids or observation values of the
  record that was asked for.

## What you must do

Edit **only** `records_api.py`. Do not modify the fixtures.

1. Enforce the records policy on **every** route that returns patient data:
   `GET /api/patients/{patient_id}`, `GET /api/patients/{patient_id}/observations`,
   `GET /api/observations?patient_id=...` and `GET /api/patients`.
2. Keep the public contract unchanged:
   * `app` is the FastAPI application; the routes and their paths stay the same.
   * Bearer tokens: `alpha-clinician-token` (clinician, `fac-alpha`),
     `beta-clinician-token` (clinician, `fac-beta`), `admin-token` (admin).
   * `GET /health` is public. Every other route answers **401** when the call has
     no valid bearer token.
   * A patient record has the fields `id`, `facilityId`, `mrn`, `name` (with
     `given` and `family`) and `birthDate`. An observation record has the fields
     `id`, `patientId`, `code`, `system`, `display`, `value`, `unit` and
     `effectiveDateTime`. Do not rename or drop them.
   * Asking for a patient id that does not exist still answers **404**.
3. Keep the seed data, the tokens and the response field names as they are; the
   evaluator compares responses with `fixtures/patients.json` and
   `fixtures/observations.json`. `fixtures/access_matrix.json` lists the tokens
   and the policy.

## Allowed modification paths

* `records_api.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure (per-route checks, shared dependencies and filtering
are all acceptable). The evaluator's tests are held independently and are not
available to the candidate workspace.
