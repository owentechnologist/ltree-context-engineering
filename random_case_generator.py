import uuid
import random
import psycopg
from datetime import datetime
from private_stuff import *

# Mock data pools
PRODUCTS = ["ProductA", "ProductB", "ProductC"]
MODULES = ["Auth", "Billing", "UI", "API"]
TOPICS = ["Login", "Checkout", "Dashboard", "Export"]
STATUSES = ["open", "closed", "in_progress", "resolved"]

def generate_mock_data():
    # Assuming get_connection() is defined in private_stuff.py
    with get_connection() as conn:
        with conn.cursor() as cur:
            print("Generating 1000 support cases...")
            
            for i in range(1, 1001):
                # 1. Generate Case Data
                case_id = str(uuid.uuid4())
                ext_key = f"CASE-{1000 + i}"
                prod, mod, top = random.choice(PRODUCTS), random.choice(MODULES), random.choice(TOPICS)
                
                # Create LTREE path: Product.Module.Topic
                path = f"{prod}.{mod}.{top}"
                
                title = f"Issue with {top} in {mod}"
                summary = f"Automated summary for {ext_key}"
                
                # FIX: Using triple quotes to allow internal double quotes for valid JSON
                # Also formatting the f-string correctly
                details = f"""{{"topic": "{top}", "text": "Full details regarding {top} issue."}}"""

                # Insert Case - Using ::JSONB cast inside the SQL string
                cur.execute("""
                    INSERT INTO support_case (id, external_key, title, status, primary_path, summary, details)
                    VALUES (%s, %s, %s, %s, %s, %s, %s::JSONB)
                """, (case_id, ext_key, title, random.choice(STATUSES), path, summary, details))

                # 2. Generate 0 to 3 Messages per case
                num_messages = random.randint(0, 3)
                for m_idx in range(num_messages):
                    author_type = random.choice(['internal', 'external'])
                    author_id = f"user_{m_idx}@example.com" if author_type == 'external' else f"staff_{m_idx}@company.com"
                    body = f"Message body content for {ext_key} - sequence {m_idx}"
                    
                    # Insert Message (Using same LTREE path as parent)
                    cur.execute("""
                        INSERT INTO support_message (case_id, author_type, author_id, body, is_curated, path)
                        VALUES (%s, %s, %s, %s, %s, %s)
                    """, (case_id, author_type, author_id, body, random.choice([True, False]), path))

            # Commit once at the end for massive performance gains in CockroachDB
            conn.commit()
            print("Successfully inserted 1000 cases and associated messages.")

if __name__ == "__main__":
    try:
        generate_mock_data()
    except Exception as e:
        print(f"Error: {e}")