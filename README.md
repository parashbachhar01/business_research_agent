# Business Research Agent

A small, local-first research agent that takes a company name, searches public web sources, extracts page content, and uses **Ollama Qwen2.5:3b** to produce a concise business brief.

## What it does

1. Searches the public web for the company's official website, products/services, customers/markets, news and online channels.
2. Collects source titles, URLs and snippets.
3. Attempts to extract readable text from each page. If a page blocks access, its search snippet is retained and marked as snippet-only.
4. Sends the collected evidence to the local Ollama model.
5. Generates a Markdown brief containing:
   - Company overview
   - Products and services
   - Target customers
   - Online presence
   - Exactly three growth ideas
   - Unverified points and research limitations
   - Clickable source links with source IDs

The model is instructed to use only retrieved evidence. The code also checks that citations refer to retrieved source IDs and flags factual sections that have no citations.


## Key Features

- **Company-independent research:** Research different companies using their names as input.
- **Local AI processing:** Uses Ollama with Qwen2.5:3b instead of cloud-based AI APIs.
- **Automated web research:** Searches multiple public sources.
- **Source extraction:** Extracts readable webpage content and retains search snippets when extraction fails.
- **Structured reporting:** Generates a consistent Markdown business brief.
- **Citation tracking:** Assigns source IDs and validates citation references.
- **Transparency:** Identifies unverified information and research limitations.
- **Customizable configuration:** Supports environment variables through `.env`.



## Requirements

- Python 3.10+
- Ollama installed and running
- `qwen2.5:3b` available locally
- Internet access for public web research

## Setup (Windows PowerShell)

```powershell
cd business_research_agent

py -3 -m venv .venv
.\.venv\Scripts\Activate.ps1

pip install -r requirements.txt

ollama pull qwen2.5:3b
ollama serve
```

If Ollama is already running in the background, do not start a second `ollama serve` process.

Copy `.env.example` to `.env` if you want to customize settings. The defaults already use `qwen2.5:3b`.

## Run

### Web app

Start the local web interface:

```powershell
python app.py
```

Open [http://127.0.0.1:5000](http://127.0.0.1:5000), enter a company name, and select **Research**. The page shows progress while public sources are collected and the local Ollama model prepares the brief. Results include the overview, products and customers, growth ideas, research notes, source links, and a downloadable Markdown report.

The frontend HTML, CSS, and JavaScript are kept together in `index.html`.

The web app uses the same Ollama and internet requirements as the command-line workflow below.

### Command line

```powershell
python main.py "Daraz"
```

Or run interactively:

```powershell
python main.py
```

The generated report is saved under:

```text
reports/daraz_business_brief.md
```



## Example Usage

Research different companies by changing the company name:

```powershell
python main.py "Daraz"
python main.py "Amazon"
python main.py "Foodmandu"
python main.py "Tesla"
python main.py "Microsoft"



### 3. Add project structure

This helps developers understand the repository.

```markdown
## Project Structure

```text
business_research_agent/
│
├── main.py              # Main research agent and workflow
├── requirements.txt    # Python dependencies
├── .env.example        # Example environment configuration
├── .gitignore          # Files excluded from Git
├── README.md           # Project documentation
│
└── reports/             # Generated business research reports



### 4. Add configuration

```markdown
## Configuration

The agent supports environment-based configuration through a `.env` file.

| Variable | Default | Description |
|---|---|---|
| OLLAMA_URL | http://localhost:11434 | Local Ollama API address |
| OLLAMA_MODEL | qwen2.5:3b | Local AI model |
| MAX_SEARCH_RESULTS | 8 | Maximum number of collected sources |
| MAX_PAGE_CHARS | 6500 | Maximum extracted characters per page |
| REQUEST_TIMEOUT | 15 | HTTP request timeout in seconds |
| OUTPUT_DIR | reports | Report output directory |


## Architecture

```text
Company name
    |
    v
Research Agent (DuckDuckGo search)
    |
    v
Source collection (title, URL, snippet)
    |
    v
Page extraction (Requests + BeautifulSoup)
    |
    v
Evidence context with source IDs [S1], [S2], ...
    |
    v
Local LLM (Ollama / Qwen2.5:3b)
    |
    v
Citation ID checks + unverified-point checks
    |
    v
One-page Markdown business brief
```

## Important limitations

- Search results and web pages can be incomplete, outdated, promotional or inaccurate.
- Some websites block automated page access. Those sources are marked `snippet_only`.
- Citation-ID validation confirms that a cited source was retrieved; it does **not** prove that the source fully supports the exact claim. Human review is still needed before using the brief for important decisions.
- Growth ideas are recommendations generated from the available evidence, not verified company plans.
- This starter project uses a simple sequential agent workflow rather than a multi-agent framework. It is easier to inspect, debug and run locally.


## Future Improvements

- Source credibility and reliability scoring.
- Duplicate source detection.
- Improved handling of inaccessible websites.
- Research comparison between multiple companies.
- PDF report generation.
- More advanced agent planning and evaluation.



## Troubleshooting

### Cannot connect to Ollama

Open another PowerShell terminal and run:

```powershell
ollama list
ollama serve
```

Check that this URL responds:

```text
http://localhost:11434/api/tags
```

### Model not found

```powershell
ollama pull qwen2.5:3b
ollama list
```

Make sure `.env` contains:

```env
OLLAMA_MODEL=qwen2.5:3b
```

### No search results

Check your internet connection, update the search dependency, and retry:

```powershell
pip install --upgrade ddgs
```

### PowerShell blocks virtual environment activation

You can run the environment's Python directly:

```powershell
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe main.py "Daraz"
```
