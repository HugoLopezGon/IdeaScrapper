"""Static knowledge used by generators and evaluators.

The technology catalog is deliberately broad (§2): it is the *search space*,
not a filter. Founder skills only affect gap/learning estimates.
"""
from __future__ import annotations

from dataclasses import dataclass, field

SECTORS: dict[str, list[str]] = {
    "smb_operations": ["invoice", "inventory", "small business", "shop", "store", "booking", "appointment", "restaurant"],
    "accounting_finance": ["accounting", "bookkeeping", "tax", "reconcil", "expense", "payroll", "finance", "budget"],
    "legal_compliance": ["contract", "compliance", "gdpr", "legal", "regulation", "audit", "policy", "lawyer"],
    "health": ["clinic", "patient", "health", "doctor", "therapy", "medical", "nurse", "pharmacy"],
    "education": ["student", "teacher", "course", "school", "learning", "exam", "tutor"],
    "devtools": ["api", "deploy", "ci", "debug", "github", "logs", "kubernetes", "terraform", "developer", "code review"],
    "data_engineering": ["pipeline", "etl", "warehouse", "dbt", "data quality", "schema", "spreadsheet", "csv", "dashboard"],
    "ecommerce": ["shopify", "ecommerce", "product listing", "orders", "returns", "marketplace", "amazon seller"],
    "logistics": ["shipping", "delivery", "fleet", "route", "warehouse picking", "freight", "logistics"],
    "real_estate": ["tenant", "landlord", "property", "rent", "lease", "real estate"],
    "manufacturing": ["factory", "machine", "maintenance", "quality control", "production line", "sensor"],
    "agriculture": ["farm", "crop", "irrigation", "livestock", "harvest"],
    "energy": ["solar", "energy", "electricity", "battery", "grid", "heating"],
    "hr_recruiting": ["hiring", "recruit", "candidate", "onboarding", "employee", "interview"],
    "marketing_sales": ["leads", "crm", "outreach", "seo", "newsletter", "sales", "ads", "content"],
    "customer_support": ["support ticket", "helpdesk", "customer support", "faq", "zendesk", "churn"],
    "freelance_creators": ["freelance", "client", "creator", "youtube", "podcast", "portfolio", "proposal"],
    "public_sector_ngo": ["grant", "nonprofit", "volunteer", "municipal", "citizen", "public tender"],
}

PAIN_MARKERS = [
    "i wish", "is there a tool", "is there any tool", "is there a way", "frustrat", "manually", "spend hours",
    "pain", "tedious", "nightmare", "hate", "struggl", "takes forever", "error-prone", "copy paste", "copy-paste",
    "no good solution", "looking for a tool", "how do you handle", "how do you manage", "annoying", "waste of time",
    "spreadsheet hell", "keeps breaking",
]

WILLINGNESS_MARKERS = [
    "would pay", "happy to pay", "we pay", "paying for", "subscription", "pricing", "budget for", "expensive",
    "cost us", "per month", "license", "invoice", "contract value",
]


@dataclass(frozen=True)
class Tech:
    key: str
    label: str
    skills: tuple[str, ...]
    difficulty: float          # 0..10 learning difficulty from scratch
    depth: float               # 0..10 engineering depth it brings
    career: dict[str, float]   # relevance per target role 0..10
    learn_weeks: float         # from zero, part-time
    monthly_cost_eur: float    # typical MVP running cost
    data_dependency: float = 0.0  # 0..10 need for hard-to-get data
    resources: tuple[str, ...] = field(default_factory=tuple)


def _c(fde: float, ai: float, applied: float) -> dict[str, float]:
    return {"forward_deployed_engineer": fde, "ai_engineer": ai, "applied_ai_engineer": applied}


TECHNOLOGIES: dict[str, Tech] = {t.key: t for t in [
    Tech("crud_web", "Full-stack web app", ("html_css", "javascript", "rest_apis", "sql"), 3, 3, _c(6, 2, 3), 2, 0,
         resources=("MDN Web Docs", "The Odin Project", "FastAPI tutorial")),
    Tech("automation_scripts", "Workflow automation / integrations", ("python", "rest_apis"), 2, 2, _c(7, 2, 3), 1, 0,
         resources=("Automate the Boring Stuff (free online)", "Zapier/Make public API docs")),
    Tech("llm_structured", "LLM extraction & structured outputs", ("llm_prompting", "python", "evals"), 3, 5, _c(8, 8, 9), 2, 3,
         resources=("Anthropic docs: structured outputs", "Anthropic prompt engineering guide", "Hamel Husain: Your AI product needs evals")),
    Tech("rag", "RAG over domain documents", ("llm_prompting", "embeddings", "vector_search", "evals"), 5, 6, _c(8, 9, 9), 3, 3,
         resources=("Anthropic contextual retrieval post", "pgvector README", "RAGAS docs")),
    Tech("graphrag", "GraphRAG / knowledge graphs", ("knowledge_graphs", "embeddings", "graph_algorithms", "llm_prompting"), 7, 8, _c(7, 9, 9), 6, 3, 2,
         resources=("Microsoft GraphRAG paper & repo", "Neo4j GraphAcademy (free)", "Stanford CS224W lectures")),
    Tech("multi_agent", "Multi-agent / agentic workflows", ("agent_design", "tool_calling", "evals", "observability"), 6, 8, _c(9, 9, 8), 4, 5,
         resources=("Anthropic: Building effective agents", "Anthropic tool use docs", "OpenTelemetry docs")),
    Tech("mcp", "Model Context Protocol servers", ("tool_calling", "rest_apis", "auth"), 4, 6, _c(9, 8, 7), 2, 0,
         resources=("modelcontextprotocol.io spec", "MCP Python SDK examples")),
    Tech("fine_tuning", "Fine-tuning small open models", ("deep_learning", "pytorch", "data_curation", "evals"), 7, 8, _c(4, 8, 8), 6, 15, 6,
         resources=("Hugging Face course (free)", "fast.ai Practical Deep Learning", "Unsloth notebooks")),
    Tech("computer_vision", "Computer vision", ("deep_learning", "pytorch", "image_processing"), 7, 8, _c(5, 7, 8), 6, 5, 6,
         resources=("fast.ai", "Stanford CS231n notes", "Roboflow blog")),
    Tech("multimodal", "Multimodal LLM pipelines (docs, images, audio)", ("llm_prompting", "image_processing", "evals"), 5, 6, _c(8, 8, 9), 3, 4, 3,
         resources=("Anthropic vision docs", "Whisper repo")),
    Tech("rl", "Reinforcement learning", ("rl_theory", "pytorch", "simulation"), 9, 9, _c(3, 7, 7), 10, 5, 5,
         resources=("Sutton & Barto (free PDF)", "Spinning Up in Deep RL", "Gymnasium docs")),
    Tech("optimization", "Mathematical optimization (LP/MIP/CP)", ("operations_research", "python"), 6, 8, _c(7, 5, 8), 4, 0, 4,
         resources=("Google OR-Tools guides", "PuLP docs", "MIT 15.053 OCW")),
    Tech("probabilistic", "Probabilistic / Bayesian modelling", ("statistics", "pymc"), 7, 7, _c(5, 6, 8), 5, 0, 4,
         resources=("Statistical Rethinking lectures", "PyMC examples", "Bayesian Methods for Hackers")),
    Tech("forecasting", "Time-series forecasting", ("statistics", "data_analysis", "python"), 5, 6, _c(6, 5, 8), 3, 0, 5,
         resources=("Forecasting: Principles and Practice (free)", "Nixtla docs")),
    Tech("recsys", "Recommendation systems", ("ml_basics", "embeddings", "data_analysis"), 6, 7, _c(5, 7, 8), 4, 2, 6,
         resources=("Google Recommendation Systems course", "Microsoft recommenders repo")),
    Tech("streaming", "Streaming / event-driven architecture", ("distributed_systems", "message_queues", "python"), 6, 8, _c(8, 6, 5), 4, 5,
         resources=("Designing Data-Intensive Applications (library)", "Redpanda University", "NATS docs")),
    Tech("data_platform", "Data engineering platform (ELT, dbt, quality)", ("sql", "data_modeling", "orchestration"), 5, 7, _c(9, 5, 6), 3, 0, 3,
         resources=("dbt Learn (free)", "DuckDB docs", "Data Engineering Zoomcamp")),
    Tech("mlops", "MLOps / LLMOps (evals, monitoring, deployment)", ("evals", "observability", "ci_cd", "cloud"), 6, 8, _c(9, 9, 7), 4, 5,
         resources=("Made With ML (free)", "Full Stack Deep Learning", "MLOps Zoomcamp")),
    Tech("cloud_serverless", "Cloud / serverless engineering", ("cloud", "ci_cd", "auth"), 4, 5, _c(8, 5, 4), 2, 3,
         resources=("Cloudflare Workers docs", "AWS free tier tutorials")),
    Tech("edge", "Edge computing / on-device inference", ("embedded", "model_optimization", "python"), 7, 8, _c(6, 6, 7), 6, 10, 3,
         resources=("TinyML (Harvard edX audit)", "ONNX Runtime docs")),
    Tech("simulation", "Simulation / digital twins", ("simulation", "statistics", "python"), 7, 8, _c(6, 5, 8), 5, 0, 5,
         resources=("SimPy docs", "Agent-based modelling with Mesa")),
    Tech("evolutionary", "Evolutionary / quality-diversity algorithms", ("optimization_heuristics", "python"), 5, 7, _c(4, 6, 7), 3, 0,
         resources=("pyribs (MAP-Elites) tutorials", "DEAP docs")),
    Tech("browser_extension", "Browser extension", ("javascript", "html_css"), 3, 3, _c(6, 3, 3), 1, 0,
         resources=("Chrome extensions docs",)),
    Tech("scraping", "Ethical web data collection", ("python", "html_css"), 3, 3, _c(6, 3, 5), 1, 0, 4,
         resources=("Scrapy docs", "robots.txt & ToS checklists")),
]}

# Generic skill difficulty when learning from zero (0..10).
SKILL_DIFFICULTY: dict[str, float] = {
    "python": 3, "sql": 3, "javascript": 3, "html_css": 2, "rest_apis": 3, "auth": 5, "cloud": 5, "ci_cd": 4,
    "llm_prompting": 3, "evals": 5, "embeddings": 4, "vector_search": 4, "knowledge_graphs": 6, "graph_algorithms": 6,
    "agent_design": 6, "tool_calling": 4, "observability": 5, "deep_learning": 7, "pytorch": 6, "data_curation": 4,
    "image_processing": 5, "rl_theory": 9, "simulation": 6, "operations_research": 7, "statistics": 6, "pymc": 7,
    "data_analysis": 3, "ml_basics": 5, "distributed_systems": 7, "message_queues": 5, "data_modeling": 5,
    "orchestration": 4, "embedded": 7, "model_optimization": 7, "optimization_heuristics": 5,
}

# Cross-industry solution patterns for analogical transfer (§4).
SOLUTION_PATTERNS: list[dict[str, str]] = [
    {"origin": "aviation", "pattern": "pre-flight checklists with anomaly flags", "techs": "llm_structured,automation_scripts"},
    {"origin": "finance", "pattern": "real-time anomaly / fraud detection on event streams", "techs": "streaming,probabilistic"},
    {"origin": "logistics", "pattern": "route & schedule optimisation under constraints", "techs": "optimization"},
    {"origin": "e-commerce", "pattern": "personalised recommendations from behaviour", "techs": "recsys"},
    {"origin": "manufacturing", "pattern": "digital twin to test changes before applying them", "techs": "simulation"},
    {"origin": "medicine", "pattern": "triage: prioritise by severity with explainable rules", "techs": "llm_structured,probabilistic"},
    {"origin": "law", "pattern": "clause-level comparison against a reference playbook", "techs": "rag,llm_structured"},
    {"origin": "software", "pattern": "continuous integration: every change auto-checked", "techs": "mlops,automation_scripts"},
    {"origin": "intelligence analysis", "pattern": "entity graph linking scattered evidence", "techs": "graphrag"},
    {"origin": "gaming", "pattern": "adaptive difficulty driven by player telemetry", "techs": "rl,recsys"},
    {"origin": "energy", "pattern": "demand forecasting with peak shaving", "techs": "forecasting,optimization"},
    {"origin": "customer support", "pattern": "agent that resolves tier-1 issues with tool access", "techs": "multi_agent,mcp"},
    {"origin": "insurance", "pattern": "risk pricing from probabilistic models", "techs": "probabilistic"},
    {"origin": "quality control", "pattern": "visual inspection of defects", "techs": "computer_vision"},
    {"origin": "journalism", "pattern": "automated monitoring of sources and change alerts", "techs": "scraping,llm_structured"},
    {"origin": "biology", "pattern": "evolutionary search of a design space", "techs": "evolutionary"},
    {"origin": "air traffic", "pattern": "event-driven coordination of many independent actors", "techs": "streaming,multi_agent"},
    {"origin": "retail", "pattern": "shelf/stock monitoring from cheap cameras at the edge", "techs": "edge,computer_vision"},
]

# Concepts for stochastic combination / lateral thinking.
CONCEPTS: list[str] = [
    "copilot for a regulated workflow", "marketplace", "audit trail", "simulation sandbox", "benchmark / leaderboard",
    "open dataset", "API for an unstructured process", "compliance autopilot", "agent with human approval gates",
    "negotiation assistant", "digital twin", "early-warning system", "explainable scoring", "self-serve data room",
    "voice-first interface", "WhatsApp-native tool", "offline-first mobile", "community-sourced knowledge graph",
    "pay-per-outcome pricing", "embedded widget", "migration tool", "synthetic data generator", "red-teaming service",
    "evaluation harness", "MCP server for a vertical SaaS", "document-to-database converter",
]

# Counterfactual levers (§4 razonamiento contrafactual).
COUNTERFACTUALS: list[str] = [
    "What if this task cost nothing to do 1000 times a day?",
    "What if the expert were available 24/7 inside the user's existing tool?",
    "What if the data already scattered in emails/PDFs were a queryable database?",
    "What if the decision could be simulated before being taken?",
    "What if compliance were checked continuously instead of yearly?",
    "What if the customer paid only when the outcome is achieved?",
    "What if the workflow ran from a phone with no laptop?",
    "What if a small team had the analytics of a large enterprise?",
]
