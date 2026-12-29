# ✨ SSPEC HORIZON: Possibility Pathfinder ✨

**SSPEC Horizon** is an advanced, AI-driven project architecture and speculation engine. Designed for complex planning, innovation, and mass collaboration, it replaces traditional linear planning with an autonomous, self-healing "System Physics" ecosystem.

## 🚀 The Vision
Traditional project management tools track what you *already know*. SSPEC Horizon helps you discover what you *don't know*. 

By mapping **System Physics** (Constraints, Budget, Scale, Horizon) into an actionable data model, the platform allows users to generate dynamic **Conditions of Satisfaction (COS)** and dive deep into atomic **Conceptual Entities (CE)**—all guided by an advanced, contextually-aware Artificial Intelligence.

## 🧠 Core Features

### 1. Autonomous Speculation
Using the **Google Gemini API**, the system drafts complex narratives, extracts required prerequisites, and identifies stakeholders with a single click via our "Progressive Disclosure" UI.

### 2. Bicameral Governance AI
SSPEC Horizon introduces a groundbreaking dual-AI feedback loop to ensure your project logic doesn't collapse under its own weight:
- 🛑 **The Ombud (The Brake):** Constantly monitors the system for constraint violations and logic failures (e.g., impossible budgets, failing criteria).
- 💡 **The Advocate (The Accelerator):** When integrity is compromised, the Advocate synthesizes the context and proposes actionable, programmatic resolutions (with measured downstream impact) that users can instantly **Align & Implement**.

### 3. Logic & Criteria Mapping
Forget flat text. Every Conceptual Entity allows users to define explicit logic rules (Thresholds, Gates, Constraints, Conditionals, and Benchmarks) that dynamically control the state of the parent project.

### 4. Interactive Constellation Views
Visualize the interconnected dependencies of your stakeholders, prerequisites, and resources with interactive, dynamic node graphs (powered by Vis.js).

---

## 🛠️ Technology Stack

- **Frontend:** HTML5, Vanilla JavaScript, CSS3 (Bespoke Glassmorphism & Micro-animations), Bootstrap 5, Vis.js
- **Backend:** Python, Flask, SQLAlchemy
- **AI Integration:** Google Gemini API (`google-genai`)
- **Database:** SQLite by default (no setup); PostgreSQL when `SQLALCHEMY_DATABASE_URI` is set
- **Versioning:** Automated Git-Hash Tracking

---

## ⚙️ Setup & Installation

**1. Clone the Repository**
```bash
git clone https://github.com/brothercast/PossParse.git
cd PossParse
```

**2. Install Dependencies**
```bash
pip install -r requirements.txt
```

**3. Configure Environment Variables**
Create a `.env` file in the root directory:
```env
GOOGLE_GEMINI_API=your_gemini_api_key_here
# Use current model names from the Gemini API model list
GEMINI_MODEL_NAME=
GEMINI_THINKING_MODEL_NAME=
GEMINI_IMAGE_MODEL_NAME=
SECRET_KEY=a_long_random_string
FLASK_DEBUG=1   # local development only; also enables the /debug sample-data route

# Optional. Without it, data is kept in a local SQLite file (instance/sspec.db).
# SQLALCHEMY_DATABASE_URI=postgresql://user:pass@localhost/sspec
```

**4. Run the Engine**
```bash
python app.py
```
*Access the application at `http://localhost:5000`.*

A new database is created automatically on first run. To bring an existing
PostgreSQL database up to date after pulling changes:
```bash
flask db upgrade
```
If that database has never been tracked by migrations (no `alembic_version`
table), tell it where it stands first: `flask db stamp 4948e08e3637`.

PDF export additionally needs the `wkhtmltopdf` program installed.

Evidence files attached to a condition are stored in `instance/evidence`
(set `SSPEC_EVIDENCE_DIR` to keep them elsewhere).

**5. Run the Tests**
```bash
pip install pytest
pytest tests
```
The tests use a temporary database and a stand-in for Gemini, so they need no API key.

---

## 📜 License
This project is licensed under the MIT License. See the `LICENSE` file for details.
