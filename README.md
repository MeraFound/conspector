# Conspector

Conspector is a Python Telegram bot built with **aiogram 3** that turns typed text and PDF documents into realistic handwritten notebook pages. It also provides mathematical problem solving and pencil-styled plots.

The project combines custom TrueType handwriting fonts with notebook-page rendering and image analysis to create outputs that resemble writing on grid, lined, or user-provided notebook backgrounds.

## Features

- Convert typed text into handwritten notebook pages.
- Import PDF documents and render their content as handwritten pages.
- Use custom `.ttf` handwriting fonts.
- Render on grid and lined paper backgrounds.
- Process notebook images with Pillow and OpenCV while preserving page appearance.
- Solve supported mathematical expressions and equations with SymPy.
- Generate pencil-styled mathematical plots with Matplotlib.
- Deliver generated pages through a Telegram bot interface.


## Live Telegram Interface & Computer Vision Pipeline

| Voice-to-PDF Telegram Workflow | Perspective-Aware Ink Overlay (Before / After) | Notebook Grid & Geometry Benchmark (50+ Samples) |
| :---: | :---: | :---: |
| ![Telegram Chat Flow](assets/tg_chat_flow.jpg) | ![Perspective Ink Overlay](assets/perspective_rendering.png) | ![CV Geometry Evaluation](assets/cv_dataset_grid.png) |


## Tech Stack

| Component | Technology |
|---|---|
| Telegram bot | Python, aiogram 3 |
| PDF processing | PyMuPDF |
| Image rendering and processing | Pillow, OpenCV, NumPy |
| Mathematical solving | SymPy |
| Plotting | Matplotlib |
| Configuration | python-dotenv |
| HTTP/API integration | httpx |

## Project Structure

```text
Conspector/
├── bot.py                 # Telegram bot entry point
├── main.py                # Alternative application entry point
├── config.py              # Environment-based configuration
├── drawer.py              # Handwriting page renderer
├── content_parser.py      # Text/PDF content parsing
├── notebook_cv.py         # Notebook image analysis
├── cv_analyzer.py         # Image analysis interface
├── math_solver.py         # Mathematical solving
├── graph_engine.py        # Mathematical plotting
├── pencil.py              # Pencil-style rendering helpers
├── photo_ink.py           # Ink and image adjustments
├── data/
│   ├── fonts/             # Bundled handwriting font(s)
│   └── notebooks/         # Local notebook templates (not committed)
├── downloads/             # Generated output (not committed)
├── deploy/                # Optional deployment helpers
├── assets/                # Reference page assets
├── requirements.txt
├── .env.example
└── .gitignore
```

## Quick Start

### 1. Requirements

- Python 3.10 or newer
- A Telegram bot token from [@BotFather](https://t.me/BotFather)
- An OpenRouter API key only if you intend to use the optional LLM integration

### 2. Create and activate a virtual environment

```bash
python -m venv .venv

# Windows PowerShell
.venv\Scripts\Activate.ps1

# macOS / Linux
source .venv/bin/activate
```

### 3. Install dependencies

```bash
python -m pip install --upgrade pip
pip install -r requirements.txt
```

### 4. Configure environment variables

Copy `.env.example` to `.env` and set your own credentials:

```bash
# Windows
copy .env.example .env

# macOS / Linux
cp .env.example .env
```

At minimum, configure `BOT_TOKEN`. Set `PRIMARY_ADMIN_ID` to your Telegram numeric user ID if you need administrator access. Keep `.env` private; it is excluded by `.gitignore`.

### 5. Run the bot

Either entry point can be used:

```bash
python main.py
```

or:

```bash
python bot.py
```

The bot creates its runtime data and output directories as needed. Do not commit database files, generated notebook images, downloaded user documents, or credentials.

## Configuration

Configuration is read from environment variables. See `.env.example` for the supported variable names and safe placeholder values. Optional integrations may require their own API credentials.

## Privacy and Security

- Never commit `.env`, bot tokens, API keys, user IDs, payment details, databases, logs, or generated user documents.
- Use your own credentials and administrator ID in a local `.env` file.
- Treat notebook uploads and generated files as private user data.

## License

This repository is distributed under the **MIT License**. See [LICENSE](LICENSE) for the full license text.
