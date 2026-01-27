import json
import uuid
from typing import Any, Dict, List, Optional
from private_stuff import *
from private_stuff import get_connection




def rows_to_dicts(cur) -> List[Dict[str, Any]]:
    col_names = [desc[0] for desc in cur.description]
    return [dict(zip(col_names, row)) for row in cur.fetchall()]

def get_support_context_for_path(
    path: str,
    query_embedding: Optional[List[float]] = None,
    vector_limit: int = 5,
) -> Dict[str, Any]:
    """
    Given an LTREE path string (e.g. 'ProductA.Auth.Login.MFA'),
    return a JSON-serializable summary of relevant content:
      - knowledge_base_docs
      - curated_messages
      - kb_relationships (supersedes/clarifies/etc.)
      - similar_kb_by_vector (optional; when query_embedding is provided)
    """
    result: Dict[str, Any] = {
        "path": path,
        "knowledge_base_docs": [],
        "curated_messages": [],
        "kb_relationships": {},      # keyed by to_kb_id
        "similar_kb_by_vector": [],  # list of KB docs ranked by vector similarity
    }

    #with psycopg.connect(**DB_CONFIG) as conn:
    with get_connection().cursor() as cur:
        # 1) Base KB docs (on/under path, plus ancestors)
        kb_sql = """
            SELECT id,
                    source_type,
                    path::text,
                    title,
                    content,
                    is_active,
                    created_at
            FROM knowledge_base
            WHERE is_active = TRUE
                AND (path <@ %s::ltree OR path @> %s::ltree)
            ORDER BY path, created_at DESC
        """
        cur.execute(kb_sql, (path, path))
        kb_docs = rows_to_dicts(cur)
        result["knowledge_base_docs"] = kb_docs

        kb_ids = [row["id"] for row in kb_docs]

        # 2) Curated support messages relevant to path
        msg_sql = """
            SELECT id,
                    case_id,
                    author_type,
                    author_id,
                    created_at,
                    body,
                    is_curated,
                    path::text
            FROM support_message
            WHERE is_curated = TRUE
                AND path IS NOT NULL
                AND (path <@ %s::ltree OR %s::ltree <@ path)
            ORDER BY created_at DESC
        """
        cur.execute(msg_sql, (path, path))
        curated_msgs = rows_to_dicts(cur)
        result["curated_messages"] = curated_msgs

        # 3) Relationships for those KB docs (supersedes/clarifies/...)
        if kb_ids:
            rel_sql = """
                SELECT r.rel_type,
                        r.from_kb_id::text AS from_kb_id,
                        r.to_kb_id::text   AS to_kb_id,
                        kb_new.path::text  AS from_path,
                        kb_new.title       AS from_title,
                        kb_new.content     AS from_content
                FROM entity_relationships r
                JOIN knowledge_base kb_new
                    ON kb_new.id = r.from_kb_id
                WHERE r.to_kb_id = ANY(%s::uuid[])
            """
            cur.execute(rel_sql, (kb_ids,))
            rel_rows = rows_to_dicts(cur)

            rel_map: Dict[str, List[Dict[str, Any]]] = {}
            for row in rel_rows:
                to_kb_id = row["to_kb_id"]
                rel_map.setdefault(to_kb_id, []).append(row)

            result["kb_relationships"] = rel_map

        # 4) Optional: vector similarity search within this path
        if query_embedding is not None and vector_limit > 0:
            # CockroachDB vector syntax:
            #   embedding <-> (ARRAY[...]::FLOAT8[])::VECTOR(1536)
            sim_sql = """
                SELECT id,
                        source_type,
                        path::text,
                        title,
                        content
                        -- embedding <-> (%s::float8[])::vector(1536) AS distance
                FROM knowledge_base
                WHERE is_active = TRUE
                    AND (path <@ %s::ltree OR path @> %s::ltree)
                    -- AND embedding IS NOT NULL
                -- ORDER BY embedding <-> (%s::float8[])::vector(1536)
                LIMIT %s
            """
            cur.execute(
                sim_sql,
                (query_embedding, path, path, query_embedding, vector_limit),
            )
            similar_kb = rows_to_dicts(cur)
            result["similar_kb_by_vector"] = similar_kb

    return result

def get_support_context_for_case(
    case_id: str,
    query_embedding: Optional[List[float]] = None,
    vector_limit: int = 5,
) -> Dict[str, Any]:
    """
    Given a support_case.id (UUID as string), look up the case,
    derive its primary_path, and return the same context as
    get_support_context_for_path, plus case metadata.

    Raises ValueError if the case is not found.
    """
    # Validate/normalize UUID early
    try:
        case_uuid = uuid.UUID(case_id)
    except ValueError as exc:
        raise ValueError(f"Invalid case_id UUID: {case_id}") from exc

    case_row: Dict[str, Any] | None = None

    with get_connection() as conn:
        with conn.cursor() as cur:
            case_sql = """
                SELECT
                    id::text,
                    external_key,
                    title,
                    status,
                    primary_path::text AS primary_path,
                    summary,
                    details,
                    created_at,
                    resolved_at
                FROM support_case
                WHERE id = %s
            """
            cur.execute(case_sql, (str(case_uuid),))
            rows = rows_to_dicts(cur)

            if not rows:
                raise ValueError(f"support_case not found for id={case_id}")

            case_row = rows[0]

    primary_path = case_row["primary_path"]
    context = get_support_context_for_path(
        primary_path,
        query_embedding=query_embedding,
        vector_limit=vector_limit,
    )

    # Attach case metadata
    context["case"] = case_row
    return context

def build_llm_prompt_from_context(context: Dict[str, Any]) -> str:
    """
    Turn the context dict into a textual prompt suitable for sending to an LLM.
    You can customize structure/verbosity as needed.
    """
    case = context.get("case")
    path = context.get("path")
    kb_docs = context.get("knowledge_base_docs", []) or []
    curated = context.get("curated_messages", []) or []
    similar = context.get("similar_kb_by_vector", []) or []

    lines: List[str] = []

    # System / instructions
    lines.append(
        "You are a senior support engineer. "
        "Use the documentation and prior curated discussions to diagnose and propose a resolution."
    )
    lines.append("")
    lines.append(f"Target system path: {path}")
    lines.append("")

    # Case metadata
    if case:
        lines.append("=== Current Support Case ===")
        lines.append(f"Case ID: {case.get('id')}")
        if case.get("external_key"):
            lines.append(f"External Key: {case.get('external_key')}")
        lines.append(f"Title: {case.get('title')}")
        lines.append(f"Status: {case.get('status')}")
        if case.get("summary"):
            lines.append(f"Summary: {case.get('summary')}")
        if case.get("details"):
            lines.append(f"Details: {case.get('details')}")
        lines.append("")

    # Curated messages
    if curated:
        lines.append("=== Curated Internal/External Insights (Ordered by recency) ===")
        for msg in curated[:10]:  # limit to top 10 for brevity
            lines.append(
                f"- [{msg.get('created_at')}] "
                f"{msg.get('author_type')} {msg.get('author_id')}: {msg.get('body')}"
            )
        lines.append("")

    # Base docs
    if kb_docs:
        lines.append("=== Relevant Documentation (Hierarchy) ===")
        for doc in kb_docs[:10]:  # limit to top 10
            lines.append(
                f"- [{doc.get('source_type')}] "
                f"{doc.get('path')}: {doc.get('title')}"
            )
            # You can truncate content if very long
            content = doc.get("content") or ""
            if len(content) > 500:
                content = content[:500] + " ..."
            lines.append(f"  Content: {content}")
        lines.append("")

    # Vector-similar docs
    if similar:
        lines.append("=== Additional Semantically Similar Docs ===")
        for doc in similar[:5]:  # top 5 closest
            lines.append(
                #f"- distance={doc.get('distance'):.4f} | "
                f"{doc.get('path')} | {doc.get('title')}"
            )
        lines.append("")

    # Final instruction
    lines.append(
        "Using the information above, analyze the likely root cause(s) and outline a clear, "
        "step-by-step resolution plan for this case. "
        "If documentation and curated notes conflict, prefer the most recent curated notes and any "
        "docs that supersede older ones."
    )

    return "\n".join(lines)

def get_llm_prompt_for_case(
    case_id: str,
    case_embedding: Optional[List[float]] = None,
    vector_limit: int = 5,
) -> str:
    """
    Convenience function:
      - Fetches context for a case (including vector similar docs if embedding is provided),
      - Builds and returns an LLM-ready prompt string.
    """
    context = get_support_context_for_case(
        case_id,
        query_embedding=case_embedding,
        vector_limit=vector_limit,
    )
    prompt = build_llm_prompt_from_context(context)
    return prompt


## here we go beyond a single chain of heirarchically related data to include 
## data from other yet still related contexts - example manuals and chats and cases
## that all share a common context/topic
# --- Usage in your RAG Flow ---
#    context = get_pivoted_rag_context('ProductA.UI', 'MFA')
#    prompt = f"Using this context: {context}\n\nExplain how to fix the user's login issue."

def get_pivoted_rag_context(product_path, topic):
    """
    Performs a pivot search to gather context from both 
    Support Cases and Internal Manuals for an LLM prompt.
    """
    query = """
    SELECT 
        jsonb_build_object(
            'case_info', jsonb_build_object(
                'id', c.id,
                'path', c.primary_path,
                'summary', c.summary
            ),
            'related_manual', jsonb_build_object(
                'doc_path', kb.path,
                'content', kb.content->>'text'
            ),
            'common_ancestor', lca(c.primary_path, kb.path)::text
        ) as context_chunk
    FROM support_case c
    JOIN knowledge_base kb ON (
        -- The "Graph Edge" workaround: pivoting on a shared topic
        c.details->>'topic' = kb.content->>'topic'
    )
    WHERE c.primary_path <@ %s
      AND kb.path <@ 'Manuals.Internal'
      AND c.status = 'open'
    LIMIT 3;
    """
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute(query, (product_path,))
            results = cur.fetchall()
        
            # Flatten the results into a single string for the LLM
            context_data = [r[0] for r in results]
        return json.dumps(context_data, indent=2)


if __name__ == "__main__":
    # Example by path only (no vector)
    test_path = "ProductA.Auth.Login.MFA"
    context_by_path = get_support_context_for_path(test_path)
    print("=== Context by path (no vector) ===")
    print(json.dumps(context_by_path, indent=2, default=str))

    # Example by case ID with a dummy embedding
    # Replace with a real support_case.id and a real 1536-dim embedding
    example_case_id = "00000000-0000-0000-0000-000000000000"
    example_case_id = "e11b494e-f036-4780-a891-2ffe79710a6b"
    dummy_embedding = [0.0] * 1536  # placeholder; use your real embedding here
    try:
        prompt = get_llm_prompt_for_case(
            example_case_id,
            case_embedding=dummy_embedding,
            vector_limit=5,
        )
        print("\n=== LLM Prompt for case ===")
        print(prompt)
    except ValueError as e:
        print(f"Error: {e}")
    
