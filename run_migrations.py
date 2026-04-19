"""Run Neo4j migrations manually."""

import asyncio
import os
from pathlib import Path

from dotenv import load_dotenv
from neo4j import AsyncGraphDatabase

load_dotenv()

NEO4J_URI = os.getenv("NEO4J_URI", "bolt://localhost:7687")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD")
NEO4J_DATABASE = os.getenv("NEO4J_DATABASE", "legalmind")


async def run_migrations():
    driver = AsyncGraphDatabase.driver(NEO4J_URI, auth=(NEO4J_USERNAME, NEO4J_PASSWORD))

    migrations_dir = Path(__file__).parent / "legalmind" / "graph" / "migrations"
    migration_files = sorted(migrations_dir.glob("*.cypher"))

    async with driver.session(database=NEO4J_DATABASE) as session:
        for migration_file in migration_files:
            print(f"Running migration: {migration_file.name}")
            cypher = migration_file.read_text()
            for statement in cypher.split(";"):
                statement = statement.strip()
                if statement and not statement.startswith("//"):
                    try:
                        await session.run(statement)
                        print(f"  [OK] {statement[:50]}...")
                    except Exception as e:
                        print(f"  [WARN] {statement[:50]}... {e}")

    await driver.close()
    print("Migrations complete!")


if __name__ == "__main__":
    asyncio.run(run_migrations())
