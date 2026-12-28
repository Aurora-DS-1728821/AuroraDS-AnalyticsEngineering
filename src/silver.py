import sys
from pathlib import Path

# Ensure the project root is on Python's path no matter how the script is run
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import duckdb
import config

def main():
    con = duckdb.connect(str(config.DB_PATH))
    try:
        tables = con.execute("SHOW TABLES").fetchall()
        print("Connected! Existing tables:", [t[0] for t in tables])
    finally:
        con.close()


if __name__ == "__main__":
    main()



