#!/usr/bin/env python3
"""Seed the canonical skill taxonomy into the database.

Now derives from app.data.skill_taxonomy (single source of truth shared by
parsing, ATS scoring, matching and gap analysis) instead of a hand-maintained
list. Existing rows are skipped, never modified or deleted.
"""
import asyncio
import sys
import os

sys.path.insert(0, os.path.dirname(__file__))

from sqlalchemy import select
from app.database import async_session, engine, Base
from app.models.skill import Skill
from app.data.skill_taxonomy import ALIAS_TO_CANONICAL, SKILLS


async def seed():
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async with async_session() as session:
        existing = set(
            (await session.execute(select(Skill.name))).scalars().all()
        )
        added = 0
        for name, entry in SKILLS.items():
            if name in existing:
                continue
            aliases = sorted(
                {
                    a.lower()
                    for a in entry.aliases
                    if a.lower() != name.lower() and a.lower() not in existing
                }
            )
            session.add(Skill(name=name, aliases=aliases, category=entry.category))
            added += 1
        await session.commit()
    print(f"Taxonomy contains {len(SKILLS)} canonical skills; seeded {added} new rows.")


if __name__ == "__main__":
    asyncio.run(seed())
