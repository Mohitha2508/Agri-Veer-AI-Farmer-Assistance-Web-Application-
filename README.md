# Agri Veer – AI-Powered Farmer Assistance and Smart Agriculture Platform

Agri Veer is a Django web application that helps farmers make better decisions with machine learning,
deep learning, historical mandi price data, live weather and a curated agricultural knowledge base.
It has eight integrated modules, a REST API with OpenAPI docs, private farmer history, PDF reports and an
admin dashboard.

> All AI and rule-based outputs are **advisory**. The app never fabricates predictions, accuracy numbers or
> live weather: if a trained model or the weather service is unavailable, it returns a clear error instead.

---

## 1. Project introduction

Agri Veer ("brave farmer") brings eight decision-support tools into one platform:

| Module | Technique | Status |
|---|---|---|
| Crop recommendation | Decision Tree vs Random Forest vs XGBoost, selected by 5-fold CV | Trained (XGBoost) |
| Plant disease detection | MobileNetV2 transfer learning (PyTorch), 10 classes | Trained |
| Market price forecasting | Linear Regression vs Random Forest vs XGBoost vs LSTM, time-based split | Trained (XGBoost) |
| Fertilizer recommendation | Transparent, configurable soil-test rules (no doses) | Ready |
| Weather assistance | Live Open-Meteo API + rule-based alerts | Ready (needs internet) |
| Smart irrigation | FAO-56 water balance rules | Ready |
| AI farming assistant | TF-IDF retrieval over a curated knowledge base, pluggable LLM provider | Ready |
| Farmer profile, history and reports | Django ORM, ReportLab PDF | Ready |

## 2. Problem statement

Small and marginal farmers often decide what to grow, how to treat a diseased crop, when to irrigate and when to
sell with little access to soil science, plant pathology or market intelligence. Advice is scattered across
extension leaflets, mandi boards and weather bulletins, and much of it is not personalised. Wrong decisions
waste inputs (fertilizer, water, pesticide) and lose income.

## 3. Project objectives

1. Recommend suitable crops from soil nutrients and climate using validated ML models.
2. Detect common tomato, potato and rice leaf diseases from a photo using deep learning.
3. Forecast weekly mandi prices with honest uncertainty ranges.
4. Give transparent, safe fertilizer and irrigation guidance.
5. Provide live, location-specific weather alerts and farming suggestions.
6. Answer farming questions from verified knowledge, admitting uncertainty when needed.
7. Keep each farmer's data private, auditable and exportable as PDF reports.

## 4. Existing system

* Advice comes from physical visits to Krishi Vigyan Kendras (KVKs), agri-input dealers or word of mouth.
* Mandi prices are published daily on AGMARKNET but give no forecast or comparison.
* Weather bulletins are regional rather than farm-specific, and not tied to field actions.
* Generic chatbots can "hallucinate" agronomic advice, including unsafe chemical doses.

## 5. Proposed system

A single web platform where a farmer registers, saves a farm profile and soil tests, and uses AI tools that:
* are trained and evaluated on documented public datasets, with measured metrics shown in the UI;
* explain their outputs (feature importances, typical crop ranges, rules triggered, water-balance terms);
* save every result to a private history, with search, filters, pagination and PDF export;
* fail safely, with no invented predictions or weather data.

## 6. Features

* **Landing page**: hero, features, how it works, benefits, call to action, footer.
* **Authentication**: email login, registration with password validation, PBKDF2 hashing, login lockout
  after repeated failures, session and token auth for the API, open-redirect protection.
* **Farmer profile**: name, phone, location (place search or GPS), coordinates, land area, preferred crops,
  soil type, notes, plus CRUD for soil test records.
* **Dashboard**: welcome, counts, live weather summary, recent activity and insights from your own data.
* **Crop recommendation**: N, P, K, pH, temperature, humidity, rainfall and optional soil type. Shows the
  recommended crop, model probability, alternatives, condition summary, input vs typical-range comparison,
  feature importances and extrapolation warnings.
* **Disease detection**: drag-and-drop upload with preview, client and server validation, prediction,
  confidence, top-3 classes, a low-confidence warning, symptoms, prevention, management and a disclaimer.
* **Price forecasting**: crop and market selectors, 1–12 week horizon, actual vs predicted chart with an 80%
  range, trend, year-on-year change, monthly seasonal profile, market comparison and model evaluation.
* **Fertilizer**: nutrient status (low/medium/high), crop-demand-based need, fertilizer categories,
  pH advice, soil improvement and general guidance. No doses.
* **Weather**: location search, current conditions, 7-day forecast, rain/heat/cold/wind/disease alerts,
  farming suggestions and chart.
* **Irrigation**: crop, growth stage, soil type and moisture, optional live forecast (rain and ET0),
  priority, net and gross water depth, litres per acre, explanation and tips.
* **AI assistant**: chat interface, history, suggested questions, grounded answers with sources, and an
  explicit "not found" fallback.
* **History**: all records across modules with type filter, text search, date range, pagination, detail
  view and delete.
* **Reports**: PDF built from the farmer's saved records (latest or chosen), with charts and disclaimers.
* **Admin dashboard**: farmer management (search, activate/deactivate), usage analytics, model information
  and dataset information. Django admin is also available.
* **REST API** with a consistent JSON envelope, plus Swagger UI and ReDoc.

## 7. System architecture

```
 Browser (Bootstrap 5 + Chart.js + vanilla JS)
        │  HTML pages (Django templates)      │  fetch() → JSON
        ▼                                      ▼
 ┌──────────────────────── Django 4.2 ─────────────────────────────┐
 │ apps/<module>/views.py (pages)   apps/<module>/api_views.py (DRF)│
 │      │ serializers (validation) · permissions · throttling       │
 │      ▼                                                           │
 │ services/  (framework-light business logic)                      │
 │   crop_service ── model_registry (thread-safe lazy model cache)  │
 │   disease_service ── disease_model (MobileNetV2, CPU/GPU detect) │
 │   price_service ── price_features (shared train/infer features)  │
 │   fertilizer_service / irrigation_service ← knowledge/*.json rules│
 │   weather_service ── Open-Meteo (timeouts, validation, cache)    │
 │   assistant_service ── RetrievalProvider | LLMProvider (pluggable)│
 │   report_service ── ReportLab + matplotlib                       │
 └──────────────────────────────┬──────────────────────────────────┘
                                ▼
         PostgreSQL (production) / SQLite (local fallback) · media/ (private files)
         ml_models/ (trained artefacts + metadata.json)
```

Training scripts in `scripts/` write artefacts and a `metadata.json` (metrics, versions, dataset stats) to
`ml_models/<module>/`. The web app reads that metadata, so every metric in the UI is a measured value.

### Project structure

```
AgriVeer/
├── manage.py  requirements.txt  README.md  .env.example  .gitignore  pytest.ini
├── config/            settings.py, urls.py, wsgi.py, asgi.py
├── apps/
│   ├── core/          landing, admin dashboard, JSON envelope, exception handler, stats, seed_demo command
│   ├── accounts/      custom User (email login), register/login/logout (web + API), lockout
│   ├── farmers/       FarmerProfile, SoilRecord, dashboard, history registry, profile/history APIs
│   ├── crop_recommendation/  disease_detection/  price_forecasting/
│   ├── fertilizer/    weather/    irrigation/    assistant/    reports/
├── services/          crop, disease, price, fertilizer, weather, irrigation, assistant, report services
├── knowledge/         diseases.json, fertilizer_rules.json, irrigation_rules.json, agri_kb.json
├── ml_models/         crop_recommendation/, disease_detection/, price_forecasting/ (artefacts + metadata)
├── datasets/          crop/, disease/images/, market_prices/raw/ (downloaded, git-ignored)
├── scripts/           download_datasets.py, train_crop_model.py, train_disease_model.py,
│                      train_price_model.py, evaluate_models.py
├── templates/         base + 15 page templates + partials
├── static/            css/app.css, js/app.js, images/logo.svg
└── tests/             127 pytest tests
```

## 8. Technology stack

| Layer | Technology |
|---|---|
| Backend | Python 3.13, Django 4.2 LTS, Django REST Framework 3.14, django-filter, drf-spectacular |
| Frontend | HTML5, CSS3 (custom design system), Bootstrap 5.3, Bootstrap Icons, Chart.js 4, vanilla JS |
| ML | scikit-learn 1.7, XGBoost 3.0, pandas, NumPy |
| Deep learning | PyTorch 2.11 + torchvision (MobileNetV2, ImageNet weights) |
| Database | PostgreSQL (via `POSTGRES_*` env vars); SQLite fallback for local demo and tests |
| Storage | Local private media (`media/`), streamed only through owner-checked views |
| External data | Open-Meteo forecast and geocoding APIs, AGMARKNET mandi data |
| Reports | ReportLab, matplotlib |
| Testing | pytest, pytest-django, Django test client, unittest.mock |

**Why PostgreSQL rather than Firebase?** The brief allowed either, used consistently. Relational data with
per-user foreign keys, indexes, filtering and transactions fits the Django ORM, and keeps every secret on the
server. No Firebase credentials exist anywhere in the frontend. See section 17 for how Firebase could be added.

## 9. Database architecture

All private records inherit from the abstract `UserRecord` (`user` FK + indexed `created_at`). Each table has a
composite index on `(user, -created_at)` for fast per-farmer history queries.

| Model (app) | Purpose | Key fields |
|---|---|---|
| `User` (accounts) | Farmer / admin account | email (unique, login), full_name, password hash, is_staff |
| `FarmerProfile` (farmers) | 1-to-1 profile | phone, location_name, latitude, longitude, land_area_acres, preferred_crops, soil_type |
| `SoilRecord` (farmers) | Soil tests | label, N, P, K, pH, organic_carbon, soil_type, tested_on |
| `CropRecommendation` | Crop history | 7 inputs, soil_type, recommended_crop, confidence, alternatives (JSON), explanation (JSON), model |
| `DiseaseDetection` | Disease history | image (random UUID name), predicted_class, confidence, is_uncertain, top_predictions |
| `PriceForecast` | Saved forecasts | commodity, market, horizon, last actual, predicted price, trend, forecast/history (JSON), metrics |
| `FertilizerRecommendation` | Fertilizer history | crop, stage, soil, N/P/K/pH, full result (JSON) |
| `WeatherRecord` | Weather snapshots | lat/lon, location, current/daily/alerts (JSON), fetched_at |
| `IrrigationRecommendation` | Irrigation history | crop, soil, stage, moisture, temp, rain, priority, net mm, result |
| `ChatMessage` | Assistant history | role, content, grounded, confidence, sources |
| `SavedReport` | PDF reports | title, file, includes (IDs used), notes |

**Access control:** every query is filtered by `user=request.user`. Requests for someone else's record return
404, so they don't reveal that the record exists. Leaf images and PDFs are never served from a public `/media/` URL.

## 10. ML algorithms

### Crop recommendation (`scripts/train_crop_model.py`)
* Validation: required columns, numeric coercion, plausibility bounds (out-of-range values → missing →
  median imputation), de-duplication.
* EDA: class distribution, describe(), correlation matrix and histograms (`ml_models/crop_recommendation/eda/`).
* Stratified 80/20 train/test split (seed 42). Tree models are scale-invariant, so no scaling is applied.
* Candidates: Decision Tree, Random Forest (300 trees), XGBoost (300 trees). **Selection uses mean 5-fold
  stratified CV macro-F1 on the training split only.** The test split is used once, after selection.
* Explanation: global feature importances plus each input vs the 10th–90th percentile range of the
  recommended crop in the training data. Warnings appear for inputs outside the training range.

**Measured results** (2,200 rows, 22 crops, 440-row test split):

| Model | CV macro-F1 (mean ± std) | Test accuracy (macro-F1) |
|---|---|---|
| Decision Tree | 0.9858 ± 0.0051 | 0.9795 (0.9794) |
| Random Forest | 0.9937 ± 0.0056 | 0.9932 (0.9932) |
| **XGBoost (selected)** | **0.9937 ± 0.0028** | **0.9909 (0.9908)** |

Random Forest and XGBoost tie on mean CV F1 to 4 decimals. The documented tie-break (accuracy, then lower CV
variance) selects XGBoost. On the held-out test split Random Forest happened to score 1 more correct row out
of 440. Selecting on the test set would be leakage, so the CV-based choice is kept and both numbers are reported.

### Price forecasting (`scripts/train_price_model.py`)
* Data: AGMARKNET daily records → cleaned (positive modal price, modal within [min, max], robust per-series
  outlier removal with |z| > 5 on log price, market names unified across the AGMARKNET 2.0 renaming,
  e.g. "Durg APMC" → "Durg") → weekly median modal price per (commodity, market). Gaps of up to 4 weeks are
  interpolated in log space. Series need at least 104 observed weeks.
* Target: next-week **log return**. Features (all from weeks ≤ t-1): 4 lagged returns, deviation from
  4/13/52-week means, 13-week volatility, year-on-year change, week-of-year sin/cos, cropping season
  (Kharif/Rabi/Zaid) and commodity one-hot.
* **Time-based split, no shuffling**: train < 2023-01-02 ≤ validation < 2024-07-01 ≤ test (to 2026-07-20).
* Candidates: naive "no change" baseline, Linear Regression, Random Forest, XGBoost and LSTM (PyTorch,
  26-week sequences + static features, early stopping on validation).
* **Selection metric:** mean validation MAE of recursive 1–12 week forecasts, because the app forecasts
  several weeks ahead. The selected model is refit on train+validation and evaluated once on test.
* Prediction range: per-horizon 10th–90th percentiles of validation log errors. Coverage is checked on test.
* Market arrivals are not in the dataset, so they are not used. This is documented as a limitation.

**Measured results** (84 weekly series, 13 commodities, 68,997 weekly rows; MAE in Rs/quintal):

| Model | Validation MAE, 1 week | Validation mean MAE, 1–12 weeks |
|---|---|---|
| Naive (no change) | 152.5 | 347.7 |
| Linear Regression | 155.8 | 318.7 |
| Random Forest | 154.4 | 292.2 |
| **XGBoost (selected)** | 152.9 | **291.1** |
| LSTM | 153.0 | 339.1 |

Test set (4,097 one-step rows):

| Horizon | XGBoost MAE | XGBoost MAPE | Naive MAE | 80% range coverage |
|---|---|---|---|---|
| 1 week | 151.2 | 7.0% | 151.4 | 86.9% |
| 4 weeks | 253.5 | 12.5% | 267.7 | 85.8% |
| 8 weeks | 312.8 | 16.7% | 365.5 | 84.0% |
| 12 weeks | 351.2 | 19.7% | 425.1 | 80.4% |

**How to read this:** one week ahead, weekly mandi prices behave almost like a random walk, so the model only
ties the naive baseline (one-step test MAE 152.4 vs 150.5; RMSE 287.9 vs 296.7). Its value is at 4–12 week
horizons, where it beats the baseline by 5–17%. The LSTM did not beat the tree models on this data.

## 11. Deep learning architecture (`scripts/train_disease_model.py`)

* **Backbone:** torchvision MobileNetV2 with ImageNet weights. The classifier is replaced by
  Dropout(0.2) → Linear(1280 → 10).
* **Preprocessing:** resize 256 → centre-crop 224 → tensor → ImageNet normalisation (shared by training and
  inference in `services/disease_model.py`).
* **Augmentation:** RandomResizedCrop(0.6–1.0), horizontal and vertical flips, ±20° rotation, colour jitter.
* **Training:** stratified 70/15/15 split. Phase 1 trains the head with a frozen backbone (AdamW, lr 1e-3,
  4 epochs). Phase 2 fine-tunes the last 5 feature blocks (lr 1e-4, up to 10 epochs, cosine schedule, early
  stopping on validation accuracy). Loss is class-weighted cross-entropy with label smoothing 0.05, because
  `Potato___healthy` has only 152 images.
* **Inference:** model loaded once per process (thread-safe cache), CPU/GPU auto-detected (`ML_DEVICE`),
  softmax confidence. Below 60% (`DISEASE_MIN_CONFIDENCE`) the result is flagged as uncertain.
* **Measured results** (CPU, about 9 minutes): best validation accuracy 0.9799; **test accuracy 0.9642,
  macro-F1 0.9640** on 698 held-out images. Per-class test F1 ranges from 0.904 (tomato late blight) to
  1.000 (healthy tomato). The confusion matrix is in `ml_models/disease_detection/confusion_matrix.png`.

## 12. Dataset information

| Dataset | Content | Size used | Licence / source |
|---|---|---|---|
| Crop Recommendation | N, P, K, temperature, humidity, pH, rainfall, label | 2,200 rows, 22 crops | Public dataset widely used for crop recommendation; HuggingFace mirror `Samarth-27/Crop-Recommendation-Parameters` |
| PlantVillage (colour) | Tomato healthy / early blight / late blight / leaf mould; potato healthy / early blight / late blight | 3,152 images (500 per class, 152 potato healthy) | Hughes & Salathé (2015), CC BY-SA 3.0; mirror `leoho36/plant_village_dataset` |
| Rice leaf disease (India) | Leaf blast, brown spot, bacterial blight | 1,500 images (500 per class) | CC BY 4.0; `Project-AgML/rice_leaf_disease_classification_india` |
| AGMARKNET mandi prices | Daily min/max/modal price per commodity, market and date, 5 Chhattisgarh districts, 2003–2026 | 413,433 raw → 271,651 clean rows | Govt. of India (GODL-India); raw exports mirrored at `GOVIND376/AGMARKNET-EDA-PROJECT` |

The 10 disease classes are configurable: any `datasets/disease/images/<ClassName>/` folder is picked up, and
`knowledge/diseases.json` supplies the advisory text. There is **no healthy-rice class** (see Limitations).

## 13. Model training instructions (Windows PowerShell)

```powershell
.\.venv\Scripts\Activate.ps1
python scripts/download_datasets.py --all --per-class 500   # crop CSV, AGMARKNET CSVs, ~4.6k leaf images
python scripts/train_crop_model.py                          # ~30 s
python scripts/train_price_model.py                         # ~40 s (includes LSTM)
python scripts/train_disease_model.py --epochs-head 4 --epochs-finetune 10   # ~9 min on a 16-core CPU
python scripts/evaluate_models.py                           # re-scores saved models and checks stored metrics
```

For an NVIDIA GPU, install a CUDA build of PyTorch from pytorch.org. Training and inference then use it
automatically (`ML_DEVICE=auto`).

## 14. Installation instructions (Windows PowerShell)

```powershell
cd D:\AgriVeer
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
Copy-Item .env.example .env
python -c "from django.core.management.utils import get_random_secret_key as g; print(g())"   # paste into DJANGO_SECRET_KEY
```

## 15. Environment configuration (`.env`)

| Variable | Purpose |
|---|---|
| `DJANGO_SECRET_KEY` | Required when `DJANGO_DEBUG=0` (never committed) |
| `DJANGO_DEBUG`, `DJANGO_ALLOWED_HOSTS`, `DJANGO_CSRF_TRUSTED_ORIGINS` | Deployment settings |
| `POSTGRES_DB`, `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_HOST`, `POSTGRES_PORT` | PostgreSQL. Leave `POSTGRES_DB` empty for SQLite |
| `ML_MODELS_DIR`, `ML_DEVICE`, `DISEASE_MIN_CONFIDENCE`, `DISEASE_MAX_UPLOAD_MB` | ML settings |
| `WEATHER_TIMEOUT_SECONDS`, `WEATHER_CACHE_SECONDS` | Open-Meteo timeout and cache TTL |
| `ASSISTANT_PROVIDER`, `ASSISTANT_MIN_SCORE`, `ASSISTANT_LLM_BACKEND` | Assistant provider |
| `THROTTLE_*` | API rate limits |
| `DEMO_FARMER_*`, `DEMO_ADMIN_*` | Optional demo accounts for `manage.py seed_demo` |

## 16. Django setup and running

```powershell
python manage.py migrate
python manage.py createsuperuser          # admin account (email + password)
python manage.py seed_demo                # optional: demo farmer + admin from .env
python manage.py runserver
```

Then open http://127.0.0.1:8000/. Swagger UI is at `/api/docs/`, ReDoc at `/api/redoc/`, and Django admin
at `/admin/`.

For production: set `DJANGO_DEBUG=0`, a real secret key, `POSTGRES_*`, run
`python manage.py collectstatic`, and serve behind HTTPS with a WSGI server.

### PostgreSQL

```powershell
pip install "psycopg[binary]"
# in .env: POSTGRES_DB=agriveer, POSTGRES_USER=..., POSTGRES_PASSWORD=..., POSTGRES_HOST=localhost
python manage.py migrate
```

## 17. Firebase configuration

Agri Veer uses PostgreSQL consistently and does **not** require Firebase. If you want Firebase Storage for leaf
images later:
1. Keep the service-account JSON **outside** the repository and point `GOOGLE_APPLICATION_CREDENTIALS` at it.
2. Add a Django storage backend (for example `django-storages` with GCS) and set it as the default storage.
   Models use `ImageField`/`FileField`, so no model changes are needed.
3. Keep images private and serve them through the existing owner-checked views. Never put service-account
   credentials in templates or JavaScript.

## 18. API documentation

All endpoints return `{"success": true, "data": ...}` or
`{"success": false, "error": {"code", "message", "details"}}`. Authentication uses a session cookie (browser) or
`Authorization: Token <key>` (from `/api/auth/login/`). Interactive docs are at `/api/docs/`.

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/auth/register/` · `/api/auth/login/` · `/api/auth/logout/` | Account and token |
| GET | `/api/auth/me/` | Current user |
| GET/PUT/PATCH | `/api/farmer/profile/` | Farmer profile |
| GET | `/api/farmer/dashboard/` | Counts and recent activity |
| GET | `/api/farmer/history/?type=&q=&date_from=&date_to=&page=` | Unified history (search, filter, paginate) |
| GET/DELETE | `/api/farmer/history/<type>/<id>/` | One private record |
| CRUD | `/api/farmer/soil-records/` | Soil tests (`?search=`, `?soil_type=`, `?ordering=`) |
| POST | `/api/crop/recommend/` · GET `/api/crop/model/` | Crop recommendation and model metrics |
| POST | `/api/disease/predict/` (multipart `image`) · GET `/api/disease/model/` | Disease detection |
| GET | `/api/price/options/` · POST `/api/price/forecast/` · GET `/api/price/model/` | Price forecasting |
| GET | `/api/fertilizer/options/` · POST `/api/fertilizer/recommend/` | Fertilizer advice |
| GET | `/api/weather/forecast/?lat=&lon=&save=1` · `/api/weather/locations/?q=` | Live weather and geocoding |
| GET | `/api/irrigation/options/` · POST `/api/irrigation/recommend/` | Irrigation advice |
| POST | `/api/assistant/chat/` · GET/DELETE `/api/assistant/history/` | Assistant |
| GET/POST | `/api/reports/` · GET/PATCH/DELETE `/api/reports/<id>/` · GET `/api/reports/<id>/download/` | PDF reports |
| GET | `/api/admin/stats/` (staff only) | Usage, model and dataset information |

Example:

```powershell
$t = (Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/auth/login/ -ContentType application/json `
      -Body '{"email":"you@example.com","password":"..."}').data.token
Invoke-RestMethod -Method Post http://127.0.0.1:8000/api/crop/recommend/ -Headers @{Authorization="Token $t"} `
  -ContentType application/json -Body '{"nitrogen":90,"phosphorus":42,"potassium":43,"ph":6.5,"temperature":21,"humidity":82,"rainfall":203}'
```

### Security measures
* Secrets only from environment variables. The app refuses to start without `DJANGO_SECRET_KEY` when DEBUG is off.
* Passwords use Django's PBKDF2 hashing and validators. Login lockout is 5 failures per email+IP for 15 minutes.
* CSRF protection, `X-Frame-Options: DENY`, nosniff, same-origin referrer policy, and secure cookies when not DEBUG.
* DRF throttling (anon, user, auth, ML, weather and assistant scopes).
* Upload checks: size limit, PIL verification, JPEG/PNG/WEBP only, dimension limits, decompression-bomb guard.
  Images are re-encoded (stripping EXIF/GPS) and stored under random UUID names.
* Per-user query scoping everywhere, private media, no personal data in URLs, XSS-safe rendering (`AV.esc`).
* Logging to the console and a rotating `logs/agriveer.log`. External API timeouts and caching are in place.

## 19. Testing

```powershell
python -m pytest            # 127 tests
python -m pytest --cov=apps --cov=services
```

The suite covers registration (web and API), weak or duplicate passwords, login, lockout, open-redirect
blocking, token revocation, profile validation, crop predictions with the trained model, invalid soil inputs,
missing-model behaviour (503, nothing saved), disease uploads (non-image, oversize, tiny, GIF), disease
response with a mocked model, private image serving, price feature leakage checks, chronological split,
MAPE/MAE/RMSE maths, the forecast API, mocked weather success, timeout, HTTP error, malformed payload and
caching, fertilizer rules (including a no-dose check), irrigation rules (including paddy and rain deferral),
assistant grounding and fallback, cross-user isolation, soil-record CRUD, history search/filter/pagination,
admin-only endpoints, PDF generation and ownership, and OpenAPI schema generation.

**Result of the latest run (2026-11-28): 127 passed in ~27 s, 88% line coverage of `apps/` + `services/`.**

## 20. Limitations

* **Crop dataset:** the public dataset is small and fairly synthetic-looking (very high, well-separated
  accuracy). Its N/P/K scale is not documented as kg/ha. It has no soil-type feature, so soil type is context only.
* **Disease model:** trained mostly on lab-style single-leaf photos. Accuracy on cluttered field photos will be
  lower. There is no healthy-rice class, so a healthy rice leaf will be misclassified as a disease (usually
  with lower confidence). Out-of-scope images always map to one of the 10 classes; the confidence threshold
  only mitigates this.
* **Price data:** five Chhattisgarh districts only. No arrival volumes. The latest data is the week of
  2026-07-20, so forecasts start from there, which the UI states clearly. One-week forecasts are no better
  than "no change". Not a guarantee.
* **Rules:** fertilizer and irrigation constants are typical published values, not calibrated for local
  conditions. Fertilizer advice intentionally gives no doses.
* **Assistant:** retrieval only covers the 47 curated entries plus disease information. Anything else gets an
  "unsure, consult an expert" reply.
* **Weather:** needs internet access to Open-Meteo. With no connection the page shows an error, never data.

## 21. Future enhancements

* IoT soil-moisture sensors via the `SoilMoistureSource` interface in `services/irrigation_service.py`.
* LLM answers grounded in the same retrieved passages (`ASSISTANT_PROVIDER=llm` + `ASSISTANT_LLM_BACKEND`).
* Automated daily AGMARKNET ingestion (data.gov.in API key) with scheduled retraining and drift monitoring.
* More disease classes (including healthy rice), field-photo augmentation, and an out-of-distribution detector.
* Regional languages (Hindi, Marathi, Tamil…) and voice input; offline-first PWA.
* Soil Health Card OCR import; calibrated, state-specific fertilizer schedules with agronomist review.
* Celery and Redis for background training and report generation; Redis cache for multi-process deployments.
