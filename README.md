# Amazon Blog Writer (Ez Writer Pro) 🚀

[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/)
[![Framework](https://img.shields.io/badge/framework-Flask%203.1-black.svg)](https://flask.palletsprojects.com/)
[![License](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)

**Amazon Blog Writer** is an automated, AI-powered content generation and affiliate publishing platform. It turns Amazon keywords and ASINs into ranking, high-converting affiliate articles, complete with specifications, pros/cons, high-resolution product imagery, and automated WordPress publishing.

---

## ✨ Features

### 📝 10+ SEO Article Archetypes
* **Product Roundup**: "Best [Niches] of [Year]" with comparisons, specs, and verdict boxes.
* **Product Roundup by ASIN**: Curated roundup articles created from a specific list of Amazon ASINs.
* **Single Product Review**: In-depth review with first-person perspective, pros/cons, unboxing, and category scorecards.
* **Product Comparison**: Head-to-head "Product A vs Product B" battle with spec matrices and category winners.
* **Buying Guide (I & II)**: Educational buyer's guides with technology breakdowns, feature matrices, and buyer frameworks.
* **How-To Guide**: Step-by-step tutorials with prerequisite checklists and pro tips.
* **Informative Longform**: 2,000–3,500+ word topical authority guides optimized with 15–20 LSI keywords and Flesch readability standards.
* **Q&A Article**: FAQ-structured content designed for Google Featured Snippets and FAQ Schema.
* **Listicle & Listicle by ASIN**: Engaging, scannable viral articles.

### 🤖 Multi-LLM Provider Support
Switch seamlessly between top AI models:
* **Google Gemini** (Gemini 2.5 Flash, 2.0 Pro)
* **OpenAI** (GPT-4o, GPT-4)
* **DeepSeek** (DeepSeek-Chat, DeepSeek-Reasoner)
* **Groq** (Qwen, Llama ultra-fast inference)
* **OpenRouter** (Unified API access across all top foundation models)
* **LongCat AI**

### 🛒 Amazon Scraping & Affiliate Integration
* Extracts real product titles, specifications, features, and verified customer review insights.
* Generates Amazon Associate affiliate links with your custom Partner Tags.
* Supports PA-API (Product Advertising API) or resilient direct scraping with rotating user agents and request throttling.

### 🖼️ Automated Media & Image Processing
* Integrated high-resolution image discovery via Bing & Better Bing Downloader.
* AI image generation via OpenRouter Flux & Google Imagen.
* Automatic image optimization, aspect ratio handling, and optional custom image overlays.

### 🌐 One-Click WordPress REST API Publishing
* Direct publishing or draft scheduling via standard WordPress Application Passwords.
* Automatically uploads images to WordPress Media Library and sets Featured Images.
* Auto-assigns categories, tags, SEO meta titles, meta descriptions, and clean URL slugs.
* Internal linking suggestions and sitemap integration.

### ⚡ Real-Time Interactive Web Dashboard
* Built with Flask and Flask-SocketIO for real-time streaming progress logs.
* Custom prompt engineering editor for every article type.
* Article history and post tracking dashboard.

---

## 📁 Project Structure

```text
amazon-blog-writer/
├── ez_writer/
│   ├── app.py                     # Main Flask web application & API routing
│   ├── app_config.example.json    # Configuration template (API keys, WP settings, prompts)
│   ├── settings.example.json      # Google Service Account template
│   ├── posts_history.example.json # Post history template
│   ├── product_roundup.py         # Product roundup generator module
│   ├── product_roundup_by_asin.py # ASIN-targeted roundup generator
│   ├── product_review.py          # Single product review generator
│   ├── comparison_article.py      # Comparison article generator
│   ├── buying_guide.py            # Buying guide generator module
│   ├── buying_guide_ii.py         # Alternative buying guide generator
│   ├── howto_article.py           # How-to tutorial generator
│   ├── info_article.py            # Informative longform generator
│   ├── listicle.py                # Viral listicle generator
│   ├── listicle_by_asin.py        # ASIN-based listicle generator
│   ├── qa_article.py              # Q&A article generator
│   ├── image_utils.py             # Image manipulation and overlay utilities
│   ├── internal_linking.py        # Sitemap & internal linking engine
│   ├── readability.py             # Flesch reading score analyzer
│   ├── better_bing_images/        # High-performance Bing image scraper module
│   ├── static/                    # CSS, JS, and UI assets
│   ├── templates/                 # Jinja2 HTML templates for all dashboards
│   └── requirements.txt           # Python dependencies
├── .env.example                   # Environment variable template
├── .gitignore                     # Git ignore rules (secrets, venv, cache)
├── clear_images.bat               # Utility script to clean temporary images
├── requirements.txt               # Root Python dependencies
├── run_ez_writer.bat              # One-click Windows application launcher
└── README.md                      # Documentation
```

---

## 🚀 Quick Start Guide

### 1. Prerequisites
* **Python 3.10+** installed on your system.
* (Optional) Windows system if using the batch launcher.

### 2. Clone the Repository
```bash
git clone https://github.com/ishtiaqrobin/amazon-blog-writer.git
cd amazon-blog-writer
```

### 3. Setup Virtual Environment & Dependencies
```bash
# Create a virtual environment
python -m venv venv

# Activate the virtual environment
# On Windows:
venv\Scripts\activate
# On Linux/macOS:
source venv/bin/activate

# Install required packages
pip install -r requirements.txt
```

### 4. Configuration
1. Navigate to the `ez_writer/` directory and create your `app_config.json`:
   ```bash
   cp ez_writer/app_config.example.json ez_writer/app_config.json
   ```
2. Open `ez_writer/app_config.json` (or configure via the **Settings** page in the web UI):
   * Add your API keys (Gemini, OpenAI, DeepSeek, or OpenRouter).
   * Enter your Amazon Affiliate Partner Tag (e.g., `mytag-20`).
   * (Optional) Add your WordPress site URL, username, and Application Password.

### 5. Launch the Application
* **Windows (One-Click)**:
  Double-click `run_ez_writer.bat`
* **Command Line**:
  ```bash
  python ez_writer/app.py
  ```
* Open your browser and visit: **`http://localhost:5000`**

---

## ⚙️ Configuration & Security

> [!IMPORTANT]
> **Keep your secrets safe**: `app_config.json`, `settings.json`, `.env`, and local `.activated` files are ignored by git in `.gitignore`. Never commit live API keys, service account credentials, or WordPress passwords to any public repository.

### WordPress Setup
To allow auto-publishing to WordPress:
1. Log into your WordPress Admin Dashboard.
2. Go to **Users** > **Profile**.
3. Scroll down to **Application Passwords**.
4. Enter an application name (e.g., `Ez Writer`) and click **Add New Application Password**.
5. Copy the generated 24-character password and paste it into Ez Writer Settings.

---

## 🛠️ Tech Stack
* **Backend**: Flask 3.1, Flask-SocketIO, Eventlet / Gunicorn
* **Web Scraping**: BeautifulSoup4, Requests, LXML, DDGS
* **Image Processing**: Pillow, Bing Image Scraper
* **AI Providers**: Google Generative AI SDK, OpenAI SDK, DeepSeek API, OpenRouter API
* **Frontend**: HTML5, TailwindCSS / Custom Modern CSS, Vanilla JavaScript, Socket.IO Client

---

## 📄 License
This project is licensed under the [MIT License](LICENSE).
