"""
Business Research Agent
- Searches public web sources using DuckDuckGo
- Extracts readable page content
- Uses a local Ollama model to draft a cited one-page brief
- Flags claims that cannot be verified from retrieved sources
"""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
import textwrap
from dataclasses import dataclass, asdict
from datetime import datetime
from pathlib import Path
from typing import Any, Callable
from urllib.parse import urlparse

import requests
from bs4 import BeautifulSoup
from ddgs import DDGS
from dotenv import load_dotenv

load_dotenv()

OLLAMA_URL = os.getenv("OLLAMA_URL", "http://localhost:11434")
OLLAMA_MODEL = os.getenv("OLLAMA_MODEL", "qwen2.5:3b")
MAX_RESULTS = int(os.getenv("MAX_SEARCH_RESULTS", "8"))
MAX_PAGE_CHARS = int(os.getenv("MAX_PAGE_CHARS", "6500"))
REQUEST_TIMEOUT = int(os.getenv("REQUEST_TIMEOUT", "15"))
OUTPUT_DIR = Path(os.getenv("OUTPUT_DIR", "reports"))


@dataclass
class Source:
    source_id: str
    title: str
    url: str
    snippet: str
    page_text: str = ""
    retrieval_status: str = "snippet_only"


def clean_text(value: str) -> str:
    value = re.sub(r"\s+", " ", value or "")
    return value.strip()


def search_web(
    company: str,
    max_results: int = MAX_RESULTS,
    progress: Callable[[str, int], None] | None = None,
) -> list[Source]:
    """Search public sources using automatic backend selection."""

    queries = [
        f"{company} official website",
        f"{company} products and services",
        f"{company} target customers markets",
        f"{company} company profile news",
        f"{company} official social media",
    ]

    collected = []
    seen = set()
    errors = []

    print("\n[search] Using automatic search backend.")

    try:
        with DDGS(timeout=30) as ddgs:

            for query_index, query in enumerate(queries):

                if len(collected) >= max_results:
                    break

                if progress:
                    progress(f"Searching the web · query {query_index + 1} of {len(queries)}", 8 + query_index * 4)
                print(f"\n[search] Query: {query}")

                try:
                    results = list(
                        ddgs.text(
                            query,
                            max_results=5,
                            backend="auto"
                        )
                    )

                    if not results:
                        print("[search] No results for this query.")
                        continue

                    for item in results:

                        url = item.get("href") or item.get("url")

                        if not url or url in seen:
                            continue

                        if not url.startswith(("http://", "https://")):
                            continue

                        seen.add(url)

                        source = Source(
                            source_id=f"S{len(collected) + 1}",
                            title=clean_text(item.get("title", "")),
                            url=url,
                            snippet=clean_text(
                                item.get("body", item.get("snippet", ""))
                            )
                        )

                        collected.append(source)

                        print(f"[found] {url}")

                        if len(collected) >= max_results:
                            break

                except Exception as exc:
                    errors.append(f"{query}: {exc}")
                    print(f"[search warning] {exc}")

    except Exception as exc:
        raise RuntimeError(
            f"Search initialization failed: {exc}"
        ) from exc

    if not collected:
        raise RuntimeError(
            "No search results were retrieved.\n"
            "Check internet connectivity, search-provider availability "
            "and DDGS package compatibility.\n"
            + "\n".join(errors)
        )

    print(f"\n[search] Successfully retrieved {len(collected)} sources.")

    return collected





def extract_page(source: Source) -> Source:
    """Fetch a page and extract visible text; retain search snippet if blocked."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; BusinessResearchAgent/1.0)"}
    try:
        response = requests.get(source.url, headers=headers, timeout=REQUEST_TIMEOUT)
        response.raise_for_status()
        soup = BeautifulSoup(response.text, "html.parser")
        for tag in soup(["script", "style", "nav", "footer", "header", "noscript", "svg"]):
            tag.decompose()
        text = clean_text(soup.get_text(" ", strip=True))
        if text:
            source.page_text = text[:MAX_PAGE_CHARS]
            source.retrieval_status = "page_extracted"
    except Exception as exc:
        source.retrieval_status = f"snippet_only: {type(exc).__name__}"
    return source


def check_ollama() -> None:
    try:
        response = requests.get(f"{OLLAMA_URL.rstrip('/')}/api/tags", timeout=5)
        response.raise_for_status()
        models = [m.get("name", "") for m in response.json().get("models", [])]
        if not any(m == OLLAMA_MODEL or m.startswith(OLLAMA_MODEL + ":") for m in models):
            raise RuntimeError(
                f"Model '{OLLAMA_MODEL}' was not found in Ollama. "
                f"Available models: {', '.join(models) or 'none'}"
            )
    except requests.RequestException as exc:
        raise RuntimeError(
            f"Cannot connect to Ollama at {OLLAMA_URL}. Start Ollama and try again. "
            f"Details: {exc}"
        ) from exc



def call_ollama(prompt: str) -> str:

    print("\n[ollama] Connecting to local Qwen model...")
    print(f"[ollama] Model: {OLLAMA_MODEL}")
    print(f"[ollama] Prompt size: {len(prompt)} characters")

    payload = {
        "model": OLLAMA_MODEL,
        "prompt": prompt,
        "stream": False,

        # Force JSON-formatted output
        "format": "json",

        "keep_alive": "10m",

        "options": {
            "temperature": 0.1,
            "num_ctx": 8192,
            "num_predict": 1400
        }
    }

    try:
        response = requests.post(
            f"{OLLAMA_URL.rstrip('/')}/api/generate",
            json=payload,
            timeout=(10, 600)
        )

        response.raise_for_status()

        result = response.json().get("response", "").strip()

        if not result:
            raise RuntimeError("Ollama returned an empty response.")

        print("[ollama] JSON response generated.")
        print(f"[ollama] Response size: {len(result)} characters")

        return result

    except requests.Timeout:
        raise RuntimeError(
            "Qwen inference exceeded the 600-second timeout."
        )

    except requests.RequestException as exc:
        raise RuntimeError(f"Ollama API error: {exc}")




def build_research_context(sources: list[Source]) -> str:
    blocks = []
    for s in sources:
        body = s.page_text if s.page_text else s.snippet
        blocks.append(
            f"[{s.source_id}] TITLE: {s.title}\nURL: {s.url}\n"
            f"RETRIEVAL: {s.retrieval_status}\nCONTENT: {body[:MAX_PAGE_CHARS]}"
        )
    return "\n\n--- SOURCE ---\n\n".join(blocks)



def parse_json_response(raw: str) -> dict:

    if not raw or not raw.strip():
        raise ValueError("The model returned an empty response.")

    cleaned = raw.strip()

    # Remove Markdown code fences if present.
    cleaned = re.sub(
        r"^```(?:json)?\s*",
        "",
        cleaned,
        flags=re.IGNORECASE
    )

    cleaned = re.sub(r"\s*```$", "", cleaned)

    try:
        data = json.loads(cleaned)

    except json.JSONDecodeError:

        # Fallback: extract JSON object from surrounding text.
        start = cleaned.find("{")
        end = cleaned.rfind("}")

        if start == -1 or end == -1 or end <= start:
            raise ValueError(
                "No JSON object found in model response. "
                f"Response preview: {raw[:500]}"
            )

        try:
            data = json.loads(cleaned[start:end + 1])

        except json.JSONDecodeError as exc:
            raise ValueError(
                f"Invalid JSON returned by model: {exc}. "
                f"Response preview: {raw[:500]}"
            )

    if not isinstance(data, dict):
        raise ValueError("Expected a JSON object, not a JSON array or string.")

    return data



def generate_brief(company: str, sources: list[Source]) -> dict[str, Any]:

    context = build_research_context(sources)

    valid_ids = {s.source_id for s in sources}
    source_ids = ", ".join(f"[{sid}]" for sid in valid_ids)

    prompt = f"""
You are a professional business research analyst.

Research subject: {company}

YOUR TASK:
Analyze the provided public research sources and create a concise,
accurate, one-page business research brief.

EVIDENCE RULES:

1. Use ONLY information found in the provided source material.
2. Never use your prior knowledge as evidence.
3. Never invent company information, customers, products,
   social media accounts, partnerships, revenue or locations.
4. Distinguish verified facts from reasonable recommendations.
5. If information cannot be confirmed, explicitly identify it
   as unverified.
6. Every factual statement must include a source citation.
7. Use only the source IDs provided below.
8. Do not assume that a social media account belongs to the
   company unless the source establishes that connection.

OUTPUT REQUIREMENTS:

Return exactly ONE valid JSON object.

Do not return:
- Markdown formatting.
- Markdown code fences.
- Explanations outside the JSON object.
- Comments inside the JSON object.

Use double quotes for all JSON keys and string values.

REQUIRED JSON STRUCTURE:

{{
    "company_overview": "Two concise sentences describing the company, with source citations such as [S1].",

    "products_services": [
        "Product or service description with citation [S1]."
    ],

    "target_customers": [
        "Customer group supported by source evidence [S2]."
    ],

    "online_presence": [
        "Official website or verified social media presence with citation [S1]."
    ],

    "growth_ideas": [
        {{
            "idea": "Growth opportunity title",
            "reasoning": "Explain why this opportunity could help the company."
        }},
        {{
            "idea": "Growth opportunity title",
            "reasoning": "Explain why this opportunity could help the company."
        }},
        {{
            "idea": "Growth opportunity title",
            "reasoning": "Explain why this opportunity could help the company."
        }}
    ],

    "unverified": [
        "Important information that could not be confirmed using the available sources."
    ],

    "limitations": [
        "Limitations of the collected research."
    ]
}}

ADDITIONAL RULES:

- Provide exactly 3 growth ideas.
- Growth ideas must be practical and relevant to the company.
- Growth ideas are recommendations, not established company facts.
- Every factual statement in company_overview, products_services,
  target_customers and online_presence must contain valid citations.
- Only use these source IDs: {source_ids}
- Do not create or modify source IDs.
- If no reliable evidence exists for a section, clearly state
  that the information could not be verified.
- If the sources disagree, mention the disagreement in unverified.
- Keep the report concise enough for approximately one page.
- Use simple, professional business language.
- If no important unverified information exists, return an empty
  array for unverified.
- If no research limitation exists, return an empty array for limitations.

SOURCE MATERIAL:

{context}

Now generate the required JSON object.
"""

    print("\n[agent] Analyzing collected research...")
    print(f"[agent] Available sources: {len(sources)}")
    print("[agent] Requesting structured business brief...")

    # Generate response using local Ollama model.
    raw = call_ollama(prompt)

    print("[agent] Parsing model response...")

    data = parse_json_response(raw)

    # Validate the required JSON structure.
    required_keys = [
        "company_overview",
        "products_services",
        "target_customers",
        "online_presence",
        "growth_ideas",
        "unverified",
        "limitations"
    ]

    missing_keys = [
        key for key in required_keys if key not in data
    ]

    if missing_keys:
        raise ValueError(
            f"Model response is missing required fields: {missing_keys}"
        )

    # Ensure the expected field types.
    for field in [
        "products_services",
        "target_customers",
        "online_presence",
        "growth_ideas",
        "unverified",
        "limitations"
    ]:
        if not isinstance(data[field], list):
            raise ValueError(
                f"Invalid data type for '{field}'. Expected a list."
            )

    if not isinstance(data["company_overview"], str):
        raise ValueError(
            "company_overview must be a string."
        )

    # Validate citations in factual sections.
    factual_fields = [
        "company_overview",
        "products_services",
        "target_customers",
        "online_presence"
    ]

    unverified = list(data.get("unverified", []))

    for field in factual_fields:

        value = data.get(field)

        if isinstance(value, list):
            text_value = " ".join(str(item) for item in value)
        else:
            text_value = str(value or "")

        used_ids = set(
            re.findall(r"\[(S\d+)\]", text_value)
        )

        invalid_ids = used_ids - valid_ids

        if invalid_ids:
            unverified.append(
                f"{field}: Invalid source citation(s): "
                f"{', '.join(sorted(invalid_ids))}."
            )

        if text_value.strip() and not used_ids:
            unverified.append(
                f"{field}: No source citation was provided. "
                "This information requires manual verification."
            )

        if not text_value.strip():
            unverified.append(
                f"{field}: No information was provided by the model."
            )

    # Validate the three growth ideas.
    ideas = data.get("growth_ideas", [])

    validated_ideas = []

    for idea in ideas:

        if not isinstance(idea, dict):
            continue

        title = str(idea.get("idea", "")).strip()
        reasoning = str(idea.get("reasoning", "")).strip()

        if title and reasoning:
            validated_ideas.append({
                "idea": title,
                "reasoning": reasoning
            })

    data["growth_ideas"] = validated_ideas[:3]

    # Fill missing growth ideas rather than inventing unsupported facts.
    while len(data["growth_ideas"]) < 3:

        data["growth_ideas"].append({
            "idea": "Further market research",
            "reasoning": (
                "Conduct additional market research to identify "
                "another company-specific growth opportunity."
            )
        })

    # Remove duplicate unverified messages.
    data["unverified"] = list(
        dict.fromkeys(unverified)
    )

    data["limitations"] = list(
        dict.fromkeys(data.get("limitations", []))
    )

    print("[agent] Business brief generated successfully.")
    print("[agent] Citation ID validation completed.")

    return data



def render_markdown(company: str, data: dict[str, Any], sources: list[Source]) -> str:
    def as_bullets(items: Any) -> str:
        if isinstance(items, str):
            items = [items]
        return "\n".join(f"- {item}" for item in (items or [])) or "- Not verified from the sources reviewed."

    lines = [
        f"# Business Research Brief: {company}",
        f"*Prepared: {datetime.now().strftime('%d %B %Y')} | Research model: {OLLAMA_MODEL}*",
        "",
        "## Company overview",
        str(data.get("company_overview", "Not verified from the sources reviewed.")),
        "",
        "## Products and services",
        as_bullets(data.get("products_services")),
        "",
        "## Target customers",
        as_bullets(data.get("target_customers")),
        "",
        "## Online presence",
        as_bullets(data.get("online_presence")),
        "",
        "## Three growth ideas",
    ]
    for index, idea in enumerate(data.get("growth_ideas", [])[:3], 1):
        if isinstance(idea, dict):
            lines.append(f"{index}. **{idea.get('idea', 'Growth idea')}** — {idea.get('reasoning', '')}")
        else:
            lines.append(f"{index}. {idea}")
    lines += ["", "## Unverified points"]
    lines += as_bullets(data.get("unverified")).splitlines()
    if data.get("limitations"):
        lines += ["", "## Research limitations", as_bullets(data["limitations"])]
    lines += ["", "## Sources"]
    for s in sources:
        lines.append(f"- **[{s.source_id}]** [{s.title}]({s.url}) — {s.retrieval_status}.")
    lines += [
        "",
        "---",
        "*Verification note: citations identify the public sources retrieved for this brief. "
        "A citation indicates where supporting material was found; it does not independently "
        "guarantee that the source itself is accurate or that every claim has been audited.*",
    ]
    return "\n".join(lines)


def run_research(
    company: str,
    progress: Callable[[str, int], None] | None = None,
) -> tuple[Path, dict[str, Any], list[Source]]:
    print(f"[1/5] Searching public sources for: {company}")
    if progress:
        progress("Searching public sources", 5)
    sources = search_web(company, progress=progress)
    if not sources:
        raise RuntimeError("No public search results were returned. Try a more specific company name.")

    print(f"[2/5] Retrieved {len(sources)} search results.")
    print("[3/5] Extracting source pages (blocked pages will fall back to snippets).")
    extracted_sources = []
    for index, source in enumerate(sources):
        if progress:
            progress(f"Reading source {index + 1} of {len(sources)}", 30 + int(index / len(sources) * 20))
        extracted_sources.append(extract_page(source))
    sources = extracted_sources

    print("[4/5] Checking local Ollama model and generating the brief.")
    if progress:
        progress("Analyzing evidence with your local AI model", 55)
    check_ollama()
    data = generate_brief(company, sources)

    print("[5/5] Saving report.")
    if progress:
        progress("Preparing your business brief", 92)
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)
    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", company).strip("_").lower() or "company"
    output_path = OUTPUT_DIR / f"{safe_name}_business_brief.md"
    output_path.write_text(render_markdown(company, data, sources), encoding="utf-8")
    if progress:
        progress("Research complete", 100)
    return output_path, data, sources


def run(company: str) -> Path:
    output_path, _, _ = run_research(company)
    return output_path


def main() -> None:
    parser = argparse.ArgumentParser(description="Create a cited one-page business research brief.")
    parser.add_argument("company", nargs="*", help="Company name to research")
    args = parser.parse_args()
    company = " ".join(args.company).strip()
    if not company:
        company = input("Enter a company name: ").strip()
    if not company:
        raise SystemExit("A company name is required.")
    try:
        output = run(company)
        print(f"\nResearch brief saved to: {output.resolve()}")
    except Exception as exc:
        print(f"\n[error] {exc}", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
