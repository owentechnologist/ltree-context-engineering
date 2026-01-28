# ltree-context-engineering
When does a comment override a document chunk? Experimenting with LTREE to augment RAG and Semantic Caching 

![image of the database schema](/contexteSchema.png)

## Python-preparation Steps for running the program on your machine:


1. Create a virtual environment:

```
python3 -m venv venv
```

2. Activate it:  [This step is repeated anytime you want this venv back]

```
source venv/bin/activate
```

On windows you would do:

```
venv\Scripts\activate
```
If no permission in Windows
 The Fix (Temporary, Safe, Local):
In PowerShell as Administrator, run:
```

Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned
```
Then confirm with Y when prompted.



## Python will utilize this requirements.txt in the project:

```
psycopg[binary]
psycopg-pool
```

3. Install the libraries: [only necesary to do this one time per environment]

```
pip3 install -r requirements.txt
```

# A simple web interface for this program is available for use on port 5080 and is started using:

```
python3 bottlewebinterface.py
```


## install and Initialize a cockroach database to act as a multi-mode (including vector) DB:

** download cockroachdb binary (you can use a single instance for testing) 

for mac you do:
```
brew install cockroachdb/tap/cockroach
```

You can then check for location/existence of cockroachDB:
```
which cockroach
```

<em> See full instructions here:  https://www.cockroachlabs.com/docs/v25.2/install-cockroachdb-mac.html 

(There are options there for Linux and Windows as well)
</em>

## You can start a single node instance of cockroachDB in the following way:

to keep things as simple as possible, start an instance requiring no TLS (Transport Layer Security):

```
cockroach start-single-node --insecure --accept-sql-without-tls --background
```

<em>See full instructions here:  https://www.cockroachlabs.com/docs/stable/cockroach-start-single-node  </em>

By default:

This local instance of cockroachDB will run listening on port 26257 (for SQL and commandline connections)

This local instance will also listen on port 8080 with its web-browser-serving dbconsole UI 

## From a separate shell you can connect to this instance, create a database and the tables needed to begin:
### NB: a later section describes connecting to a secure cluster/or instance of crdb 

## to execute all the DDL commands needed plus some test queries... --> from the root of this project do:

```
cockroach sql --insecure -f crdb_setup.sql
```

## to load additional rows of data execute the following python script:

```
python3 random_case_generator.py
```

## If you wish to execute other sql -- The following command connects using the provided SQL CLI:

```
cockroach sql --insecure
```


### If you wish to run in secure mode - check the CockroachLabs documentation to learn how to start the database in secure mode.  To run the program against a secure cockroachdb make sure you edit the sections of code in your private 'connection_stuff.py' file that specify the location of the CERTDIR.

### You then should adjust your working shell and export SECURE_CRDB=true

```
export SECURE_CRDB=true
```

### if running the sql client that comes with CRDB in secure mode you would need to be certain to have the necessary certificates stored in a reachable folder and include them in your startup command for the client like this:

```
cockroach sql --certs-dir=/Users/owentaylor/.cockroach-certs --host=localhost --port=   
```

### to create the database, and tables in the secure mode you can execute:

```
cockroach sql --certs-dir=/Users/owentaylor/.cockroach-certs --host=localhost --port=26257 -f crdb_setup.sql
```

## Basic LTREE usage:  How many chlidren:
```
select count(*) from support_case where status='open' and primary_path <@ 'ProductA.Auth';
```
### results in:
```
  count
---------
     33
(1 row)
```

## Basic LTREE usage:  How many parents:
```
select count(*) from support_case where status='open' and primary_path @> 'ProductA.Auth.Login.MFA';
```
### results in:
```
  count
---------
     8
(1 row)
```

## a sample query that showcases the combination of JSON with LTREE as two tables are joined:

```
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
-- We use the LTREE operator to ensure we get messages 
-- that belong specifically to this hierarchy
WHERE c.primary_path <@ 'ProductC' 
  AND c.status = 'open'
GROUP BY c.id, c.title, c.primary_path limit 1;
```

### above results in:

```
{
  "case_id": "063c51a1-31b3-40ec-a99e-9bc19e04d523",
  "messages": [
    {
      "author": "staff_0@company.com",
      "content": "Message body content for CASE-1925 - sequence 0",
      "created_at": "2026-01-27T16:35:17.44353Z"
    },
    {
      "author": "staff_1@company.com",
      "content": "Message body content for CASE-1925 - sequence 1",
      "created_at": "2026-01-27T16:35:17.44353Z"
    }
  ],
  "path": "ProductC.API.Checkout",
  "title": "Issue with Checkout in API"
}
```

## another useful query to gather all subtopics under a common ancestor:
```
WITH lca_path AS (
    SELECT lca('ProductA.API.Checkout'::LTREE, 'ProductA.API.Dashboard'::LTREE) AS root_path
)
SELECT primary_path 
FROM support_case, lca_path
WHERE status = 'open' 
  AND primary_path <@ lca_path.root_path
LIMIT 10;
```

### results in:
```
       primary_path
--------------------------
  ProductA.API.Checkout
  ProductA.API.Login
  ProductA.API.Dashboard
  ProductA.API.Dashboard
  ProductA.API.Export
  ProductA.API.Checkout
  ProductA.API.Checkout
  ProductA.API.Dashboard
  ProductA.API.Dashboard
  ProductA.API.Export
(10 rows)
```

## Lets look at a pivot query that looks at information across related topics - similar to how GRAPH queries work:
```
SELECT 
    c.id AS case_id,
    c.primary_path AS case_path,
    kb.id AS doc_id,
    kb.path AS doc_path,
    lca(c.primary_path, kb.path) AS common_root
FROM support_case c
JOIN knowledge_base kb ON (
    c.details->>'topic' = kb.content->>'topic'
)
WHERE c.primary_path <@ 'ProductA.UI'
  AND kb.path <@ 'ProductA.Auth'
  AND c.status = 'open';
```

### results in:

```
                case_id                |     case_path     |                doc_id                |      doc_path       | common_root
---------------------------------------+-------------------+--------------------------------------+---------------------+--------------
  47d7f2c1-4119-4790-9df3-2eebb6bb0fa9 | ProductA.UI.Login | 0e9dfb67-e7c5-4988-a5a5-367a13556b0f | ProductA.Auth.Login | ProductA
  6bcf4828-439d-4dc2-b910-a55d237a7921 | ProductA.UI.Login | 0e9dfb67-e7c5-4988-a5a5-367a13556b0f | ProductA.Auth.Login | ProductA
  6cfa873c-55a6-4ccb-b1e1-153198ce8251 | ProductA.UI.Login | 0e9dfb67-e7c5-4988-a5a5-367a13556b0f | ProductA.Auth.Login | ProductA
  cf34da84-2166-479c-bd7f-11afaa54cb2c | ProductA.UI.Login | 0e9dfb67-e7c5-4988-a5a5-367a13556b0f | ProductA.Auth.Login | ProductA
  dd849cbe-23d3-49d1-937e-36f655616b51 | ProductA.UI.Login | 0e9dfb67-e7c5-4988-a5a5-367a13556b0f | ProductA.Auth.Login | ProductA
(5 rows)
```