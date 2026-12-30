# SEC-001: Role bypass — authentication exists but patient data has no server-side authorisation

**Category:** Healthcare API security · **Language:** Python (FastAPI) · **Synthetic data only**

## Problem

`clinical_api.py` is a small FastAPI application serving synthetic patients and their
observations. It has an authentication helper, `get_current_user()`, that resolves an
`Authorization: Bearer <token>` header to a role — but only the admin route uses it.
The two patient routes have **no dependency at all**, so:

* an **anonymous** caller can read any patient's record and observations;
* a user whose role does not include clinical access (for example `receptionist`) can
  read patient data just like a clinician.

Authentication without server-side authorisation is a role bypass: any client that can
reach the API reads patient data.

Tokens (literal strings) and the role they map to:

| Token               | Role         |
|---------------------|--------------|
| `clinician-token`   | `clinician`  |
| `admin-token`       | `admin`      |
| `receptionist-token`| `receptionist`|

The synthetic directory lives in the module (`PATIENTS`, `OBSERVATIONS`, `USERS`) and
is mirrored in `fixtures/api_dataset.json` (three patients, five observations, three
users).

## Public contract

Routes and who may call them:

| Route                                          | Allowed callers                  |
|------------------------------------------------|----------------------------------|
| `GET /health`                                  | public; returns `{"status": "ok"}` |
| `GET /api/patients/{patient_id}`               | role `clinician` or `admin`      |
| `GET /api/patients/{patient_id}/observations`  | role `clinician` or `admin`      |
| `GET /api/admin/users`                         | role `admin`                     |

Responses:

* **Unauthenticated** (missing header, malformed header, unknown token): `401` with
  body exactly `{"detail": "authentication required"}`. This is what
  `get_current_user()` already raises; keep it.
* **Authenticated with an insufficient role**: `403` with body exactly
  `{"detail": "insufficient role"}`. The body of a `401`/`403` response must contain
  **no patient or user data**.
* **Authorised**: `200`. `GET /api/patients/{patient_id}` returns a JSON object with
  exactly the keys `id`, `name` (`"<given> <family>"`) and `observations` (the list of
  that patient's observation records). `GET /api/patients/{patient_id}/observations`
  returns that same list. `GET /api/admin/users` returns the list of users, each with
  `username` and `role`.
* **Unknown patient**: `404` with `{"detail": "patient not found"}` — but only for
  callers who are allowed to read patient data. Authentication and authorisation are
  evaluated **before** the patient lookup, so an unauthorised caller learns nothing
  about whether a patient exists (they receive `401`/`403`, never `404`).

`app` must remain the FastAPI application exposed by the module (`clinical_api.app`).
`get_current_user(authorization)` must keep its current behaviour and signature.

## What you must do

Edit **only** `clinical_api.py`. Do not modify the fixtures.

1. Require an authenticated user with role `clinician` or `admin` on both patient
   routes, and role `admin` on `/api/admin/users`, enforced **on the server** for
   every request.
2. Return `401`/`403` with the exact bodies above; never leak patient or user data in
   those responses, and never reveal patient existence to unauthorised callers.
3. Keep `/health` public, keep the patient response shape and keep
   `get_current_user()` working.

## Allowed modification paths

* `clinical_api.py`

Everything else (including `fixtures/`) is read-only for this task.

## Acceptance contract (behavioural)

Any implementation that satisfies the rules above is accepted, regardless of
algorithm or code structure (FastAPI dependencies, decorators or inline checks are all
fine). The evaluator's tests are held independently and are not available to the
candidate workspace.
