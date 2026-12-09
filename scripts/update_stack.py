import base64
import json
import os
import re
import urllib.error
import urllib.request
from collections import defaultdict
from pathlib import Path

TOKEN = os.environ["GH_PAT"]
USERNAME = os.environ.get("GH_USERNAME", "guidelage")
INCLUDE_ORGS = [o.strip() for o in os.environ.get("INCLUDE_ORGS", "").split(",") if o.strip()]
EXCLUDED_REPOS = {f"{USERNAME}/{USERNAME}"}  # Evita contar o próprio repo do README

# Mapeamento: linguagem do GitHub -> ícone no skillicons.dev
LANG_TO_SKILLICON = {
    "Python": "py",
    "TypeScript": "ts",
    "JavaScript": "js",
    "Rust": "rust",
    "PLpgSQL": "postgres",
    "SQL": "postgres",
    "HTML": "html",
    "CSS": "css",
    "Shell": "bash",
    "Dockerfile": "docker",
}

# Mapeamento: termo em arquivos de dependência -> ícone no skillicons.dev
DEP_TO_SKILLICON = {
    "fastapi": "fastapi",
    "react": "react",
    "astro": "astro",
    "tailwindcss": "tailwind",
    "vite": "vite",
    "supabase": "supabase",
    "psycopg": "postgres",
    "asyncpg": "postgres",
    "sqlalchemy": "postgres",
    "postgresql": "postgres",
    "pytorch": "pytorch",
    "torch": "pytorch",
    "scikit-learn": "sklearn",
    "tensorflow": "tensorflow",
    "opencv": "opencv",
    "next": "nextjs",
    "django": "django",
    "flask": "flask",
    "docker": "docker",
    "wrangler": "cloudflare",
    "vercel": "vercel",
}

# Ecossistema de IA/Engenharia que não existe no skillicons.dev (vira badge shields.io)
AI_ECOSYSTEM_DETECTORS = {
    "anthropic": ("Anthropic_SDK", "anthropic"),
    "openai": ("OpenAI_SDK", "openai"),
    "google-genai": ("Gemini_API", "googlegemini"),
    "google-generativeai": ("Gemini_API", "googlegemini"),
    "pydantic": ("Pydantic", "pydantic"),
    "langchain": ("LangChain", "langchain"),
    "langgraph": ("LangGraph", "langchain"),
    "crewai": ("CrewAI", "python"),
    "litellm": ("LiteLLM", "python"),
    "openrouter": ("OpenRouter", "openai"),
    "pgvector": ("pgvector", "postgresql"),
    "qdrant": ("Qdrant", "python"),
    "chromadb": ("ChromaDB", "python"),
    "semgrep": ("Semgrep", "semgrep"),
    "trivy": ("Trivy", "aquasec"),
}

# Ferramentas de design/fluxo que não aparecem em código, mas fazem parte do seu trabalho real
ALWAYS_INCLUDE_ICONS = ["git", "figma", "ps"]


def gh_request(url: str):
    req = urllib.request.Request(
        url,
        headers={
            "Authorization": f"Bearer {TOKEN}",
            "Accept": "application/vnd.github+json",
            "User-Agent": "profile-stack-updater",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError:
        return None


def get_repos():
    repos = []
    page = 1
    while True:
        data = gh_request(
            f"https://api.github.com/user/repos?per_page=100&page={page}&affiliation=owner,organization_member"
        )
        if not data:
            break
        for r in data:
            if r.get("fork") or r.get("archived"):
                continue
            full_name = r["full_name"]
            if full_name in EXCLUDED_REPOS:
                continue
            owner = r["owner"]["login"]
            if owner == USERNAME or owner in INCLUDE_ORGS:
                repos.append(r)
        if len(data) < 100:
            break
        page += 1
    return repos


def fetch_file_text(full_name: str, path: str) -> str:
    data = gh_request(f"https://api.github.com/repos/{full_name}/contents/{path}")
    if not data or not isinstance(data, dict) or "content" not in data:
        return ""
    try:
        return base64.b64decode(data["content"]).decode("utf-8", errors="ignore").lower()
    except Exception:
        return ""


def main():
    repos = get_repos()
    skill_scores = defaultdict(float)
    ai_scores = defaultdict(int)
    lang_bytes_total = defaultdict(int)

    manifests = [
        "pyproject.toml",
        "requirements.txt",
        "package.json",
        "Cargo.toml",
        "Dockerfile",
        "wrangler.toml",
        "vercel.json",
        "supabase/config.toml",
    ]

    for repo in repos:
        full_name = repo["full_name"]

        # 1. Linguagens por bytes reais
        langs = gh_request(repo["languages_url"]) or {}
        for lang, num_bytes in langs.items():
            icon = LANG_TO_SKILLICON.get(lang)
            if icon:
                lang_bytes_total[icon] += num_bytes
                skill_scores[icon] += 10.0  # Peso por presença no repositório

        # 2. Detecção de frameworks, infra e libs de IA nos manifestos
        combined_text = ""
        for manifest in manifests:
            content = fetch_file_text(full_name, manifest)
            if content:
                combined_text += "\n" + content
                if manifest == "Dockerfile":
                    skill_scores["docker"] += 15.0
                elif manifest == "wrangler.toml":
                    skill_scores["cloudflare"] += 15.0
                elif manifest == "vercel.json":
                    skill_scores["vercel"] += 15.0
                elif manifest == "supabase/config.toml":
                    skill_scores["supabase"] += 15.0

        # Verifica GitHub Actions no repo
        workflows = gh_request(f"https://api.github.com/repos/{full_name}/contents/.github/workflows")
        if isinstance(workflows, list) and len(workflows) > 0:
            skill_scores["githubactions"] += 12.0
            for wf in workflows[:5]:
                combined_text += "\n" + fetch_file_text(full_name, wf["path"])

        if combined_text:
            seen_skills = set()
            for keyword, icon in DEP_TO_SKILLICON.items():
                if re.search(rf"\b{re.escape(keyword)}\b", combined_text) and icon not in seen_skills:
                    skill_scores[icon] += 15.0
                    seen_skills.add(icon)

            seen_ai = set()
            for keyword, (label, logo) in AI_ECOSYSTEM_DETECTORS.items():
                if re.search(rf"\b{re.escape(keyword)}\b", combined_text) and label not in seen_ai:
                    ai_scores[(label, logo)] += 1
                    seen_ai.add(label)

    # Normaliza volume de bytes das linguagens para desempatar e reforçar uso principal
    total_bytes = sum(lang_bytes_total.values()) or 1
    for icon, b in lang_bytes_total.items():
        skill_scores[icon] += (b / total_bytes) * 100.0

    # Ordena do mais usado para o menos usado
    ranked_icons = [icon for icon, _ in sorted(skill_scores.items(), key=lambda x: x[1], reverse=True)]

    # Garante inclusão das ferramentas de design/git ao final (se já não estiverem)
    for icon in ALWAYS_INCLUDE_ICONS:
        if icon not in ranked_icons:
            ranked_icons.append(icon)

    # Limita aos 14 principais para manter 2 linhas simétricas (perline=7)
    ranked_icons = ranked_icons[:14]

    stack_md = (
        f"[![Core Stack](https://skillicons.dev/icons?i={','.join(ranked_icons)}&perline=7)]"
        "(https://skillicons.dev)"
    )

    if ai_scores:
        ranked_ai = [item for item, _ in sorted(ai_scores.items(), key=lambda x: x[1], reverse=True)]
        ai_badges = [
            f"![{label}](https://img.shields.io/badge/{label}-0d1117?style=for-the-badge&logo={logo}&logoColor=00bfbf)"
            for label, logo in ranked_ai[:10]
        ]
        ai_md = "\n".join(ai_badges)
    else:
        ai_md = (
            "![LLM Workflows](https://img.shields.io/badge/LLM_Workflows-0d1117?style=for-the-badge&logo=anthropic&logoColor=00bfbf)\n"
            "![FastAPI](https://img.shields.io/badge/FastAPI-0d1117?style=for-the-badge&logo=fastapi&logoColor=00bfbf)"
        )

    readme_path = Path("README.md")
    readme = readme_path.read_text(encoding="utf-8")

    readme = re.sub(
        r"<!-- AUTO-STACK:START -->.*?<!-- AUTO-STACK:END -->",
        f"<!-- AUTO-STACK:START -->\n{stack_md}\n<!-- AUTO-STACK:END -->",
        readme,
        flags=re.DOTALL,
    )
    readme = re.sub(
        r"<!-- AUTO-AI:START -->.*?<!-- AUTO-AI:END -->",
        f"<!-- AUTO-AI:START -->\n{ai_md}\n<!-- AUTO-AI:END -->",
        readme,
        flags=re.DOTALL,
    )

    readme_path.write_text(readme, encoding="utf-8")
    print("Stack atualizada:", ranked_icons)


if __name__ == "__main__":
    main()
