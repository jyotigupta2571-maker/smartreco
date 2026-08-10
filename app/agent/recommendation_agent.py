"""
SmartReco — Agentic Recommendation Engine
Built with LangGraph for structured reasoning workflow.
All LLM calls go through Mesh API (OpenAI-compatible).
"""
import os
import json
import logging
from typing import TypedDict, List, Optional, Annotated
from datetime import datetime, timedelta

from openai import OpenAI
from langgraph.graph import StateGraph, END

from app.vector_store import query_products

logger = logging.getLogger(__name__)

# ─── Mesh API client ────────────────────────────────────────────────────────
def get_mesh_client():
    return OpenAI(
        base_url="https://api.meshapi.ai/v1",
        api_key=os.environ["MESH_API_KEY"],
    )


MODEL = os.environ.get("MESH_MODEL", "openai/gpt-4o-mini")

# ─── LangSmith tracing (optional) ───────────────────────────────────────────
if os.environ.get("LANGSMITH_API_KEY"):
    os.environ["LANGCHAIN_TRACING_V2"] = "true"
    os.environ["LANGCHAIN_PROJECT"] = os.environ.get("LANGCHAIN_PROJECT", "smartreco")


# ─── Agent State ────────────────────────────────────────────────────────────
class AgentState(TypedDict):
    user_id: int
    user_name: str
    user_email: str
    events: List[dict]              # raw event dicts
    behavior_summary: str           # synthesized interests
    search_queries: List[str]       # extracted queries for retrieval
    retrieved_products: List[dict]  # from vector store
    retrieval_quality: str          # "good" | "poor"
    refined_query: Optional[str]    # fallback if retrieval was poor
    final_products: List[dict]      # products to recommend
    narrative: str                  # persuasive copy
    product_ids: List[int]          # IDs for DB storage


# ─── Node: Analyze Behavior ─────────────────────────────────────────────────
def analyze_behavior(state: AgentState) -> AgentState:
    """
    Summarize the user's recent activity into an interest profile.
    Extracts dominant topics, categories, and intent signals.
    """
    events = state["events"]
    if not events:
        state["behavior_summary"] = "No recent activity found."
        state["search_queries"] = ["popular courses"]
        return state

    # Build a compact activity log for the LLM
    event_lines = []
    for e in events[-40:]:  # last 40 events max
        line = f"- [{e['event_type']}]"
        if e.get("product_title"):
            line += f" product: '{e['product_title']}' (category: {e.get('category', 'N/A')})"
        if e.get("metadata"):
            meta = e["metadata"] if isinstance(e["metadata"], dict) else {}
            if meta.get("query"):
                line += f" query: '{meta['query']}'"
            if meta.get("category"):
                line += f" category: {meta['category']}"
            if meta.get("duration_seconds"):
                line += f" spent {meta['duration_seconds']}s"
        event_lines.append(line)

    activity_text = "\n".join(event_lines)

    prompt = f"""You are an expert at understanding user interests from behavioral signals.

User activity log (recent first):
{activity_text}

Tasks:
1. Write a concise 2-3 sentence profile of this user's interests and learning goals.
2. Extract 2-4 search queries (natural language) that best capture what this user wants to learn.
   These queries will be used to semantically search a course catalog.

Respond in JSON:
{{
  "interest_profile": "<2-3 sentences about their interests>",
  "search_queries": ["query1", "query2", "query3"]
}}"""

    client = get_mesh_client()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0.3,
    )

    try:
        result = json.loads(response.choices[0].message.content)
        state["behavior_summary"] = result.get("interest_profile", "General learner")
        state["search_queries"] = result.get("search_queries", ["popular courses"])
    except Exception as e:
        logger.error(f"analyze_behavior parse error: {e}")
        state["behavior_summary"] = "Active learner exploring various topics"
        state["search_queries"] = ["popular courses", "beginner programming"]

    return state


# ─── Node: Retrieve Products ─────────────────────────────────────────────────
def retrieve_products(state: AgentState) -> AgentState:
    """
    Use search queries to semantically retrieve relevant products from ChromaDB.
    Deduplicates and ranks by distance.
    """
    queries = state.get("search_queries") or ["popular courses"]
    refined = state.get("refined_query")
    if refined:
        queries = [refined] + queries[:2]

    seen_ids = set()
    all_results = []

    for q in queries:
        results = query_products(q, n_results=6)
        for r in results:
            if r["product_id"] not in seen_ids:
                seen_ids.add(r["product_id"])
                all_results.append(r)

    # Sort by distance (lower = more similar for cosine)
    all_results.sort(key=lambda x: x.get("distance", 1.0))

    state["retrieved_products"] = all_results[:8]
    return state


# ─── Node: Evaluate Retrieval Quality ────────────────────────────────────────
def evaluate_retrieval(state: AgentState) -> AgentState:
    """
    Check if retrieved products are sufficiently relevant.
    If all distances are > 0.7 (poor cosine similarity), mark for refinement.
    """
    products = state.get("retrieved_products", [])

    if not products:
        state["retrieval_quality"] = "poor"
        return state

    # Cosine distance: 0 = identical, 1 = orthogonal, 2 = opposite
    avg_distance = sum(p.get("distance", 1.0) for p in products) / len(products)
    state["retrieval_quality"] = "good" if avg_distance < 0.7 else "poor"
    return state


# ─── Node: Refine Query ──────────────────────────────────────────────────────
def refine_query(state: AgentState) -> AgentState:
    """
    If retrieval was poor, ask the LLM to suggest a better, broader query.
    """
    profile = state.get("behavior_summary", "")
    prompt = f"""A semantic search for a user with this interest profile returned poor results:
Profile: {profile}

Generate a single, broad, general search query that would find relevant online courses for this user.
Return only the query string, nothing else."""

    client = get_mesh_client()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        temperature=0.4,
        max_tokens=60,
    )
    state["refined_query"] = response.choices[0].message.content.strip().strip('"')
    return state


# ─── Node: Generate Recommendation ──────────────────────────────────────────
def generate_recommendation(state: AgentState) -> AgentState:
    """
    Generate a personalized, persuasive narrative + curated product list.
    """
    products = state.get("retrieved_products", [])
    profile = state.get("behavior_summary", "")
    name = state.get("user_name", "there")

    if not products:
        state["narrative"] = "Explore our catalog to discover courses tailored to your goals."
        state["final_products"] = []
        state["product_ids"] = []
        return state

    products_text = "\n".join([
        f"- {p['title']} (Category: {p['category']})"
        for p in products[:6]
    ])

    prompt = f"""You are a world-class educational content curator and copywriter.

User: {name}
Interest profile: {profile}

Available courses (pre-filtered for relevance):
{products_text}

Your task:
1. Write a SHORT, COMPELLING, personalized recommendation narrative (3-5 sentences).
   - Address the user by name ({name})
   - Reference their SPECIFIC interests
   - Create genuine urgency and excitement — this should MOTIVATE them to act
   - Do NOT be generic. Be specific to their interests.
2. Select the TOP 3-4 most relevant courses from the list above.

Respond in JSON:
{{
  "narrative": "<compelling 3-5 sentence narrative>",
  "recommended_titles": ["title1", "title2", "title3"]
}}"""

    client = get_mesh_client()
    response = client.chat.completions.create(
        model=MODEL,
        messages=[{"role": "user", "content": prompt}],
        response_format={"type": "json_object"},
        temperature=0.7,
    )

    try:
        result = json.loads(response.choices[0].message.content)
        narrative = result.get("narrative", "")
        recommended_titles = result.get("recommended_titles", [])

        # Match back to product dicts
        title_to_product = {p["title"]: p for p in products}
        final = []
        for title in recommended_titles:
            if title in title_to_product:
                final.append(title_to_product[title])
        if not final:
            final = products[:3]

        state["narrative"] = narrative
        state["final_products"] = final
        state["product_ids"] = [p["product_id"] for p in final]
    except Exception as e:
        logger.error(f"generate_recommendation parse error: {e}")
        state["narrative"] = f"Hi {name}! Based on your recent activity, here are courses perfectly matched to your learning journey."
        state["final_products"] = products[:3]
        state["product_ids"] = [p["product_id"] for p in products[:3]]

    return state


# ─── Routing function ────────────────────────────────────────────────────────
def should_refine(state: AgentState) -> str:
    if state.get("retrieval_quality") == "poor" and not state.get("refined_query"):
        return "refine"
    return "generate"


# ─── Build the LangGraph workflow ────────────────────────────────────────────
def build_agent():
    workflow = StateGraph(AgentState)

    workflow.add_node("analyze_behavior", analyze_behavior)
    workflow.add_node("retrieve_products", retrieve_products)
    workflow.add_node("evaluate_retrieval", evaluate_retrieval)
    workflow.add_node("refine_query", refine_query)
    workflow.add_node("generate_recommendation", generate_recommendation)

    workflow.set_entry_point("analyze_behavior")
    workflow.add_edge("analyze_behavior", "retrieve_products")
    workflow.add_edge("retrieve_products", "evaluate_retrieval")
    workflow.add_conditional_edges(
        "evaluate_retrieval",
        should_refine,
        {
            "refine": "refine_query",
            "generate": "generate_recommendation",
        },
    )
    workflow.add_edge("refine_query", "retrieve_products")
    workflow.add_edge("generate_recommendation", END)

    return workflow.compile()


_agent = None


def get_agent():
    global _agent
    if _agent is None:
        _agent = build_agent()
    return _agent


# ─── Public entry point ──────────────────────────────────────────────────────
def run_recommendation_agent(user, events: list) -> dict:
    """
    Run the full agentic workflow for a user.
    Returns {"narrative": str, "product_ids": [int], "model_used": str}
    """
    agent = get_agent()

    initial_state: AgentState = {
        "user_id": user.id,
        "user_name": user.name,
        "user_email": user.email,
        "events": events,
        "behavior_summary": "",
        "search_queries": [],
        "retrieved_products": [],
        "retrieval_quality": "",
        "refined_query": None,
        "final_products": [],
        "narrative": "",
        "product_ids": [],
    }

    result = agent.invoke(initial_state)

    return {
        "narrative": result["narrative"],
        "product_ids": result["product_ids"],
        "model_used": MODEL,
        "behavior_summary": result.get("behavior_summary", ""),
    }
