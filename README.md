# Lumpsum Automation Framework (Playwright Python + Pytest)

Enterprise, modular, parallel-safe Playwright + Python + Pytest automation framework for the **ABSLMF Investor Portal Lumpsum Journey**.

---

## Key Architectural Principles

- **Inbuilt Playwright Locators & Web-First Assertions**: Page Objects (`pages/`) use native locators (`get_by_role`, `get_by_text`, resilient CSS/ARIA selectors) and `expect(...)` auto-waiting assertions—no hardcoded `time.sleep` calls—combined with SPA overlay JS-click fallbacks (`BasePage.js_click`) for Angular/Radix/Tailwind components.
- **Strict Separation Between `tests/` and `scripts/`**:
  - **`tests/` (`DDjason_jounrey.py`, `DDjason_auth.py`)**: Deterministic, parallel-safe (`pytest-xdist`), retry-enabled (`pytest-rerunfailures`) suites consuming **static JSON test cases strictly from `data/*.json`** (positive, negative, and boundary scenarios across all pages and 11 folios). Does **not** read extracted test data from `config/.env` or `utils/data_generator.py`.
  - **`scripts/` (`debug_lumpsum_journey.py`, `debug_lumpsum_dynamic_flow.py`)**: Standalone visual debugging scripts executed one at a time in maximized headed slow-motion mode (`HEADLESS=false`, `SLOW_MO=500`), **strictly consuming extracted test data from `config/.env`** alongside dynamic data from `utils/data_generator.py`.
- **No Screen Recording**: Screen/video recording is intentionally excluded from browser context configuration and media utilities.
- **Full Observability Across All Outcomes (`PASS`, `FAIL`, `ERROR`, `TIMEOUT`)**:
  - **Step Execution Logger & `/api`-Only Network Logger** (`utils/logger.py`) with automatic archival of prior logs into `logs/history/`.
  - **Full-Page Screenshot Manager** (`utils/media_manager.py`): keyed by `TC_ID` under `screenshots/tests/` and organized page-wise inside date-named folders (`YYYY-MM-DD`) under `screenshots/scripts/`.
  - **Playwright Trace Viewer Manager** (`utils/trace_manager.py`): automatically saves `.zip` trace archives under `traces/tests/` and `traces/scripts/` for every outcome.
  - **Automatic Allure Reporting** (`utils/allure_helper.py`): writes Allure results to `reports/allure-results/` and automatically compiles `reports/allure-report/index.html` after execution via Allure CLI (when installed) or the built-in HTML compiler fallback.

---

## Directory Structure

```text
lumpsum_automation/
├── pytest.ini                           # Pytest discovery (DDjason_*.py), markers, timeouts, reruns
├── README.md                            # Architecture and execution documentation
├── .gitignore                           # Excludes config/.env, caches, logs, reports, screenshots, traces
├── commands.txt                         # Ready-to-run CLI commands
├── config/
│   ├── .env                             # Extracted test data & visual script settings (scripts/ ONLY)
│   ├── .env.example                     # Safe template of environment variables
│   ├── urls.py                          # Centralized UAT & PROD URLs and dynamic route builders
│   ├── conftest.py                      # Pytest fixtures, xdist worker isolation, traces, auto Allure
│   └── requirements.txt                 # Python dependencies and Pytest plugins
├── data/
│   ├── auth_cases.json                  # Positive, negative, boundary LoginPage JSON cases
│   └── lumpsum_cases.json               # Positive, negative, boundary Lumpsum E2E & folio JSON cases
├── pages/
│   ├── base_page.py                     # Minimal shared SPA helpers & full-page screenshot hooks
│   ├── login_page.py                    # PAN, consent, and OTP authentication POM
│   ├── dashboard_page.py                # Nominee modal and Transact -> Lumpsum POM
│   ├── lumpsum_config_page.py           # Scheme, amount, folio picker, terms, OTP POM
│   ├── payment_page.py                  # Netbanking and bank selector POM
│   ├── simulator_page.py                # BillDesk callback simulator POM
│   └── success_page.py                  # Order confirmation and navigation POM
├── utils/
│   ├── env_config.py                    # Loads config/.env strictly for scripts/
│   ├── json_reader.py                   # Parses data/*.json into Pytest parameters
│   ├── data_generator.py                # Dynamic Faker/random generator strictly for scripts/
│   ├── logger.py                        # Step logger + /api network logger + history rotation
│   ├── media_manager.py                 # Full-page screenshots (no screen recording)
│   ├── trace_manager.py                 # Playwright trace .zip manager for all outcomes
│   ├── allure_helper.py                 # Allure attachments & automatic HTML compiler
│   └── script_runner.py                 # Visual slow-mo context manager for scripts/
├── tests/
│   ├── DDjason_jounrey.py               # JSON-driven parallel Lumpsum journey suite
│   └── DDjason_auth.py                  # JSON-driven parallel authentication suite
├── scripts/
│   ├── debug_lumpsum_journey.py         # Visual slow-mo E2E script using config/.env data
│   └── debug_lumpsum_dynamic_flow.py    # Visual slow-mo script combining .env + dynamic amounts
├── logs/
│   └── history/                         # Archived logs from previous runs
├── reports/
│   ├── allure-results/                  # Raw Allure JSON & attachments
│   └── allure-report/                   # Auto-generated HTML Allure report
├── screenshots/
│   ├── tests/                           # Full-page screenshots keyed by TC_ID
│   └── scripts/                         # Date-named folders with page-wise screenshots
└── traces/
    ├── tests/                           # Trace .zip archives for tests/
    └── scripts/                         # Trace .zip archives for scripts/
```

---

## Quick Start

```bash
cd lumpsum_automation
pip install -r config/requirements.txt
playwright install chromium

# Visual slow-motion script (uses config/.env):
python scripts/debug_lumpsum_journey.py

# Parallel JSON-driven Pytest run (uses data/*.json):
python -m pytest tests/DDjason_jounrey.py tests/DDjason_auth.py -n auto --reruns 2 --env=UAT
```
