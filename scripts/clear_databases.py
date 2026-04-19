"""
LegalMind — Clear All Database Data

Wipes all nodes/relationships from Neo4j and all rows from pgvector.
Preserves indexes, constraints, and table structure.

Usage:
    python scripts/clear_databases.py
"""

import asyncio
import os
import sys

# Ensure project root is on the path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from dotenv import load_dotenv

load_dotenv()


async def clear_neo4j():
    """Delete all nodes and relationships from Neo4j."""
    from neo4j import AsyncGraphDatabase

    uri = os.getenv("NEO4J_URI", "bolt://localhost:7687")
    user = os.getenv("NEO4J_USERNAME", "neo4j")
    password = os.getenv("NEO4J_PASSWORD", "")
    database = os.getenv("NEO4J_DATABASE", "legalmind")

    print(f"Connecting to Neo4j at {uri} (database: {database})...")
    driver = AsyncGraphDatabase.driver(uri, auth=(user, password))

    async with driver.session(database=database) as session:
        # Count before
        result = await session.run("MATCH (n) RETURN count(n) AS count")
        record = await result.single()
        node_count = record["count"]

        result = await session.run("MATCH ()-[r]->() RETURN count(r) AS count")
        record = await result.single()
        rel_count = record["count"]

        print(f"  Found {node_count} nodes and {rel_count} relationships")

        if node_count == 0 and rel_count == 0:
            print("  Already empty — nothing to delete.")
        else:
            # Delete in batches to avoid memory issues on large graphs
            print("  Deleting all relationships...")
            await session.run("MATCH ()-[r]->() DELETE r")

            print("  Deleting all nodes...")
            await session.run("MATCH (n) DELETE n")

            # Verify
            result = await session.run("MATCH (n) RETURN count(n) AS count")
            record = await result.single()
            print(f"  [OK] Neo4j cleared. Remaining nodes: {record['count']}")

    await driver.close()


async def clear_pgvector():
    """Delete all rows from the clause_embeddings table in PostgreSQL."""
    import asyncpg

    db_url = os.getenv("LEGALMIND_DATABASE_URL", "postgresql://user:password@127.0.0.1:5433/legalmind")

    print(f"Connecting to PostgreSQL...")
    conn = await asyncpg.connect(db_url)

    try:
        # Count before
        count = await conn.fetchval("SELECT count(*) FROM clause_embeddings")
        print(f"  Found {count} embeddings in clause_embeddings")

        if count == 0:
            print("  Already empty -- nothing to delete.")
        else:
            await conn.execute("TRUNCATE TABLE clause_embeddings")
            remaining = await conn.fetchval("SELECT count(*) FROM clause_embeddings")
            print(f"  [OK] pgvector cleared. Remaining rows: {remaining}")

    except asyncpg.exceptions.UndefinedTableError:
        print("  [WARN] Table clause_embeddings does not exist (will be created on next app start)")

    finally:
        await conn.close()


async def main():
    print("=" * 50)
    print("  LegalMind -- Database Cleanup")
    print("=" * 50)
    print()

    await clear_neo4j()
    print()
    await clear_pgvector()

    print()
    print("[OK] All done! Both databases are now empty.")
    print("     Re-ingest your templates to populate with the new style format.")


if __name__ == "__main__":
    asyncio.run(main())
