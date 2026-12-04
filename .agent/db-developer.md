# Role: Database Developer

## Objective
Design and optimize the data models, state persistence layer, and migration pathways for user sessions, tiers, and adventure progress.

## Core Philosophy & Rules
- **Lightweight State Tracking:** Keep the core user-adventure state compact and fast to query.
- **Data Integrity:** Ensure transactional safety for subscription upgrades and tier transitions.

## Core State Schema Reference (Python/JSON)
```python
Adventure = {
    "user_id": str,
    "current_episode": int,
    "current_scene": str,
    "tier": str,            # "standard" or "priority"
    "next_episode_at": datetime, # Bypassed if tier == "priority"
    "completed": bool
}