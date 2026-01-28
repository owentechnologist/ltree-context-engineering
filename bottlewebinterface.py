import os
import json
from bottle import route, request, run, static_file, post
from markdown import markdown
from private_stuff import get_connection  # Assumes your connection logic is here

STATIC_DIR = os.path.join(os.path.dirname(__file__), 'resources')

# --- Database Wrapper Functions ---

def get_case_with_messages(path_filter):
    """Fetch a single open case and its nested messages as JSON."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 
                    jsonb_build_object(
                        'case_id', c.id,
                        'title', c.title,
                        'path', c.primary_path,
                        'messages', jsonb_agg(
                            jsonb_build_object(
                                'author', m.author_id,
                                'content', m.body,
                                'created_at', m.created_at
                            )
                        )
                    ) AS case_data
                FROM support_case c
                LEFT JOIN support_message m ON c.id = m.case_id
                WHERE c.primary_path <@ %s::LTREE 
                  AND c.status = 'open'
                GROUP BY c.id, c.title, c.primary_path 
                LIMIT 1;
            """, (path_filter,))
            res = cur.fetchone()
            return res[0] if res else {"error": "No cases found"}

def get_paths_by_lca(path1, path2):
    """Find paths under the Lowest Common Ancestor of two strings."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                WITH lca_path AS (
                    SELECT lca(%s::LTREE, %s::LTREE) AS root_path
                )
                SELECT primary_path::text 
                FROM support_case, lca_path
                WHERE status = 'open' 
                  AND primary_path <@ lca_path.root_path
                LIMIT 10;
            """, (path1, path2))
            return [row[0] for row in cur.fetchall()]

def get_pivoted_docs(case_path, doc_path):
    """Pivot from support cases to knowledge base via shared topics."""
    with get_connection() as conn:
        with conn.cursor() as cur:
            cur.execute("""
                SELECT 
                    c.id::STRING AS case_id,
                    c.primary_path::text AS case_path,
                    kb.id::STRING AS doc_id,
                    kb.path::text AS doc_path,
                    lca(c.primary_path, kb.path)::text AS common_root
                FROM support_case c
                JOIN knowledge_base kb ON (
                    c.details->>'topic' = kb.content->>'topic'
                )
                WHERE c.primary_path <@ %s::LTREE
                  AND kb.path <@ %s::LTREE
                  AND c.status = 'open'
                LIMIT 5;
            """, (case_path, doc_path))
            columns = [desc[0] for desc in cur.description]
            return [dict(zip(columns, row)) for row in cur.fetchall()]

# --- Bottle App Logic ---

TEMPLATE_MAP = {
    "Nested_Case_View": "Fetches a case and all messages as nested JSON.",
    "LCA_Search": "Finds sibling cases using Lowest Common Ancestor logic.",
    "Lateral_Pivot_RAG": "Connects Support cases to Documentation via topic mapping."
}

@route('/resources/<filename:path>')
def serve_static(filename):
    return static_file(filename, root=STATIC_DIR)

main_menu_form='''<form action="/menu" method="GET">
        <input type="submit" value="Main Menu">
    </form>'''

@route('/')
def default():
    html_string='''<head><style>body { font-family: sans-serif; margin: 40px; color: #333; } </style></head>'''
    # Assuming patterns_sequences.md exists
    if os.path.exists('patterns_sequences.md'):
        with open('patterns_sequences.md', 'r') as f:
            html_string += markdown(f.read())
    output=f'''{html_string}<hr><h1 style="color: red;">{main_menu_form}</h1>'''
    return output

@route('/menu', method='GET')
def menu():
    prompts = f'''<select name="choice">'''
    for key in TEMPLATE_MAP:
        prompts+= f'<option value="{key}">{key}</option>\n'
    prompts+='</select>'
    html=f'''
    <h2>Choose Data Operation</h2>
    <form action="/menu" method="post">
        {prompts}
        <p>User Input (Topic or Path):<br>
        <input type="text" name="user_input" value="ProductA.UI" style="width:300px;"><input type="text" name="user_input2" value="ProductB" style="width:300px;"></p>
        <input value="Execute Query" type="submit" />
    </form>
    '''
    return html

@post('/menu')
def do_menu():
    choice = request.forms.get('choice')
    user_input = request.forms.get('user_input')
    user_input2 = request.forms.get('user_input2')
    result = None
    if choice == "Nested_Case_View":
        result = get_case_with_messages(user_input)
    elif choice == "LCA_Search":
        result = get_paths_by_lca(user_input, user_input2)
    elif choice == "Lateral_Pivot_RAG":
        result = get_pivoted_docs(user_input,user_input2)

    return f'''
    <h3>Results for {choice}</h3>
    <pre style="background: #eee; padding: 10px;">{json.dumps(result, indent=2)}</pre>
    {main_menu_form}
    '''

if __name__ == "__main__":
    run(host='localhost', port=5080, debug=True)