# 🔍 TruthLens — Fake News Detection System

<div align="center">

![TruthLens Banner](https://img.shields.io/badge/TruthLens-Fake%20News%20Detector-6366f1?style=for-the-badge&logo=eye&logoColor=white)
![Python](https://img.shields.io/badge/Python-3.10+-3776AB?style=flat-square&logo=python&logoColor=white)
![Streamlit](https://img.shields.io/badge/Streamlit-1.29-FF4B4B?style=flat-square&logo=streamlit&logoColor=white)
![HuggingFace](https://img.shields.io/badge/HuggingFace-Transformers-FFD21E?style=flat-square&logo=huggingface&logoColor=black)
![License](https://img.shields.io/badge/License-MIT-green?style=flat-square)

**An end-to-end, production-ready fake news classification system with explainable AI.**

</div>

---

## 📋 Table of Contents

- [Overview](#-overview)
- [Features](#-features)
-  News confidence score visualization
- Responsive user interface
- [Tech Stack](#️-tech-stack)
-  Pandas for data processing
- [Project Structure](#-project-structure)
- [Setup Instructions](#-setup-instructions)
- [Usage](#-usage)
- [Models](#-models)
- [Explainability](#-explainability)
- [Advanced Features](#-advanced-features)
- [Future Improvements](#-future-improvements)
- - [ ] Add user authentication

---

## 🌟 Overview

TruthLens is a full-stack fake news detection system that classifies news articles as **REAL** or **FAKE** using both traditional machine learning (TF-IDF + Logistic Regression) and state-of-the-art deep learning (BERT). The system includes a beautiful Streamlit web UI, explainable AI (LIME), live news scanning via NewsAPI, URL-based article extraction, multilingual support (Hindi), and a prediction history dashboard.

---

## ✨ Features

| Feature | Status |
|---------|--------|
| 📝 Text classification (Real/Fake) | ✅ |
| 🤖 Basic Model: TF-IDF + Logistic Regression | ✅ |
| 🧠 Advanced Model: BERT fine-tuned | ✅ |
| 🔍 LIME explainability (word highlighting) | ✅ |
| 📊 Confidence gauge + probability visualization | ✅ |
| 🔗 URL → article extraction → classify | ✅ |
| 📡 Live news scanning (NewsAPI) | ✅ |
| 🌐 Hindi → English translation | ✅ |
| 📜 Prediction history with CSV export | ✅ |
| 📊 Model comparison dashboard | ✅ |

---

## 🛠️ Tech Stack

**Backend / ML**
- Python 3.10+
- Scikit-learn (Logistic Regression, TF-IDF)
- HuggingFace Transformers (BERT)
- PyTorch
- NLTK (text preprocessing)
- LIME (explainability)
- Newspaper3k (article extraction)

**Frontend**
- Streamlit
- Plotly (interactive charts)

**Data**
- [Kaggle: Fake and Real News Dataset](https://www.kaggle.com/datasets/clmentbisaillon/fake-and-real-news-dataset)
- [NewsAPI](https://newsapi.org/) (live headlines)

---

## 📂 Project Structure

```
TruthLens/
├── src/truthlens/            # Installable Python package
│   ├── config.py             # Paths (env-overridable) and app constants
│   ├── labels.py             # FAKE / REAL labels and UI colors
│   ├── validation.py         # User input checks
│   ├── ml/
│   │   ├── preprocessing.py  # Text cleaning
│   │   ├── training.py       # TF-IDF + LR training CLI
│   │   ├── predictor.py      # Inference wrapper
│   │   ├── explainability.py # Coefficient and LIME explanations
│   │   ├── evaluation.py     # Stored metrics and comparison table
│   │   └── model_store.py    # Loading and saving artifacts
│   ├── news/                 # Article parsing, URL and source credibility
│   ├── verification/         # Claim extraction and verdict pipeline
│   ├── enterprise/           # Sentiment, bias, reporting, storage
│   ├── services/             # History, translation, export
│   ├── api/                  # FastAPI app (/predict, /health)
│   └── auth/                 # JWT auth: models, repositories, routes
├── streamlit_app.py          # Streamlit UI entry point
├── alembic/                  # Database migrations for auth
├── tests/                    # pytest suite
├── docs/
├── pyproject.toml            # Package metadata, ruff and pytest config
└── requirements.txt          # Runtime deps for Streamlit Cloud
```

Trained models are written to `models/` (ignored by git). Override it with `TRUTHLENS_MODELS_DIR`.

---

## ⚙️ Setup Instructions

```bash
git clone https://github.com/vishal723694/TruthLens-AI-Powered-Fake-News-Detection-System.git
cd TruthLens-AI-Powered-Fake-News-Detection-System
python -m venv .venv && source .venv/bin/activate
pip install -e ".[api,ui,nlp,dev]"
```

Or run `./setup.sh`, which does the same and trains the starter model.

### Train the model

The built-in sample is tiny and only makes the app runnable. For real predictions, train on the
[Kaggle Fake and Real News dataset](https://www.kaggle.com/datasets/clmentbisaillon/fake-and-real-news-dataset):

```bash
python -m truthlens.ml.training --fake data/raw/Fake.csv --true data/raw/True.csv
# or any CSV with text,label columns (0 = FAKE, 1 = REAL)
python -m truthlens.ml.training --data data/news.csv
```

With 50 or more samples, 20% is held out and metrics are saved to `models/basic_metrics.json`.

### Run

```bash
streamlit run streamlit_app.py          # UI on http://localhost:8501
uvicorn truthlens.api.app:app --reload  # API docs on http://localhost:8000/docs
```

### Develop

```bash
pytest                 # tests
ruff check . && ruff format --check .   # lint and formatting
```

Set `ENVIRONMENT=production` and a strong `JWT_SECRET_KEY` before deploying the API. The built-in development secret is rejected in production.

---

## 🖥️ Usage

### Classify Text
1. Navigate to the **Classify Text** tab
2. Paste your news article
3. Select a model from the sidebar
4. Click **Analyze**
5. View prediction, confidence gauge, and probability breakdown

### Classify from URL
1. Go to the **URL Input** tab
2. Paste a news article URL
3. The app extracts the article and classifies it automatically

### Live News Scanning
1. Enter your [NewsAPI key](https://newsapi.org/) in the sidebar
2. Set a search query
3. Go to **Live News** tab and click **Fetch & Scan News**

### Explainability
- Check **Show Explanation (LIME)** before clicking Analyze
- The app highlights words that pushed the model toward FAKE or REAL
- Red = FAKE signal | Green = REAL signal

### Hindi Support
- Select **Hindi (हिंदी)** from the Language dropdown
- Paste Hindi text — it will be auto-translated before classification

---

## 🤖 Models

### Basic Model: TF-IDF + Logistic Regression

| Metric | Score |
|--------|-------|
| Accuracy | ~98.5% |
| Precision | ~98.4% |
| Recall | ~98.6% |
| F1-Score | ~98.5% |

### BERT Model (fine-tuned)

| Metric | Score |
|--------|-------|
| Accuracy | ~99.2% |
| Precision | ~99.1% |
| Recall | ~99.3% |
| F1-Score | ~99.2% |

> *Scores are approximate and depend on dataset and training run.*

---

## 🧠 Explainability

TruthLens uses **LIME (Local Interpretable Model-agnostic Explanations)** to explain individual predictions:

- Words highlighted in **green** push the model toward REAL
- Words highlighted in **red** push the model toward FAKE
- The sidebar shows the top contributing words for each class
- For faster results, a coefficient-based fallback is also available

---

## 🔥 Advanced Features

1. **URL Article Extraction** — `newspaper3k` fetches and parses full articles from any URL
2. **Live News Feed** — Scans real-time headlines from NewsAPI and classifies each
3. **Model Comparison Dashboard** — Side-by-side bar charts for all metrics
4. **Prediction History** — Full log with timestamps, exportable as CSV
5. **Multilingual Support** — Hindi → English via `deep-translator`
6. **Probability Visualization** — Stacked bar + gauge chart for confidence

---

## 🚀 Deployment

### Streamlit Cloud

1. Push repo to GitHub
2. Visit [share.streamlit.io](https://share.streamlit.io)
3. Connect your repo, set **streamlit_app.py** as entry point
4. Deploy!

### Render / Railway

```bash
# Procfile
web: streamlit run streamlit_app.py --server.port $PORT --server.address 0.0.0.0
```

---

## 🔮 Future Improvements

- [ ] Add SHAP explainability alongside LIME
- [ ] Implement RoBERTa / DeBERTa for higher accuracy
- [ ] Integrate fact-checking APIs (Google Fact Check)
- [ ] Browser extension for real-time detection
- [ ] REST API endpoint (FastAPI)
- [ ] Docker container for one-click deployment
- [ ] Support more languages beyond Hindi

---

## 📄 License

MIT License — see [LICENSE](LICENSE) for details.

---

## 🙏 Acknowledgements

- [Kaggle Dataset by Clément Bisaillon](https://www.kaggle.com/datasets/clmentbisaillon/fake-and-real-news-dataset)
- [HuggingFace Transformers](https://huggingface.co/transformers/)
- [LIME by Marco Ribeiro](https://github.com/marcotcr/lime)
- [Streamlit](https://streamlit.io/)
#
### Version
v1.0.1
## Installation

```bash
pip install -r requirements.txt
```
## License

This project is intended for educational and research purposes.
## Contributing

Contributions are welcome. Please open an issue first to discuss major changes before submitting a pull request.
## Support

If you find this project useful, consider giving it a ⭐ on GitHub.
