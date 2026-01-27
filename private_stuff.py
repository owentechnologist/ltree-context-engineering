from connection_stuff import *
# note that the details for your connections to the database and LLM etc, 
# will be found in your local (non-github) file: connection_stuff.py
# by storing this info in a separate file and including that file in the .gitignore file 
# there is less security risk
# your connection_stuff.py file will look like this (correct details for connecting as needed)
'''
# import driver for CRDB/postgres:
import psycopg 
from psycopg_pool import ConnectionPool
import os

### LLM / AI Setup ###
# Q: where is the LLM library? A: we are using a hosted 'localAI' server
# https://localai.io/ 
llm_chat_url = "http://localhost:6060/v1/chat/completions"

### CRDB connection setup ###
# Q: whare is the database? A: we assume a locally hosted insecure CRDB instance

db_url="postgresql://bob@localhost:26257/contexte"

# to utilize certs set the env variable SECURE_CRDB=true
# SECURE_CRDB=true
CERTDIR = f"{os.environ['HOME']}/Library/CockroachCloud/certs/123"
db_config_secure = {
    'host': '123-vmf.ads-us-east.cockroachlabz.cloud',
    'port': 26257,
    'dbname': 'mydb',
    'user': 'bob',
    'password': '9asssiotSG1GoA2ssw2aaS3-Ln-3-w',        # SSL parameters:
    'sslmode': 'verify-full',         # or 'verify-full' if your host matches the cert SAN
    'sslrootcert': f'{CERTDIR}/yuptheone.crt',
    'connect_timeout': 10,
}

# here is where we test for the env variable SECURE_CRDB :
# Initialize pool as None so it persists between function calls
_pool = None

def get_connection():
    global _pool
    if _pool is None:
        if(os.getenv("SECURE_CRDB", "false")=='true'):
            print('GETTING SECURE CONNECTION...')
            _pool = ConnectionPool(conninfo="",**db_config_secure)
        else:
            print('GETTING NON-SECURE (PLAIN) CONNECTION...')
            _pool = ConnectionPool(conninfo=db_url)
        # use unpacking operator ** to turn dict to separate args:
    connection = _pool.connection() 
        
    assert connection is not None, "get_connection() returned None (connection failed)"
    return connection
'''