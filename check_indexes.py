"""Verify Neo4j indexes."""

import asyncio
import os
from dotenv import load_dotenv
from neo4j import AsyncGraphDatabase

load_dotenv()


async def check():
    driver = AsyncGraphDatabase.driver(
        os.getenv("NEO4J_URI", "bolt://localhost:7687"),
        auth=(os.getenv("NEO4J_USERNAME"), os.getenv("NEO4J_PASSWORD")),
    )
    async with driver.session(database=os.getenv("NEO4J_DATABASE", "legalmind")) as session:
        result = await session.run("SHOW INDEXES")
        records = await result.data()
        print("Document indexes:")
        for r in records:
            name = r.get("name", "")
            if "doc" in name.lower():
                print(f"  {name} -> {r.get('properties')}")
    await driver.close()


asyncio.run(check())
