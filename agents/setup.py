"""Create (once) or update the Shamba AI back-office agents in your Claude Console organisation.

    python agents/setup.py

Safe to re-run: IDs are kept in agents/agents.lock.json, so a second run updates the existing
agents (a new version appears in the Console) instead of creating duplicates. Other agents in your
organisation are never touched.
"""

import json
import sys
from pathlib import Path

import anthropic

sys.path.insert(0, str(Path(__file__).parent))
from definitions import AGENTS, ENVIRONMENT, MODEL, toolset  # noqa: E402

LOCK = Path(__file__).parent / "agents.lock.json"


def load_lock() -> dict:
    if LOCK.exists():
        return json.loads(LOCK.read_text(encoding="utf-8"))
    return {"environment_id": None, "agents": {}}


def save_lock(lock: dict):
    LOCK.write_text(json.dumps(lock, indent=2) + "\n", encoding="utf-8")


def ensure_environment(client, lock) -> str:
    env_id = lock.get("environment_id")
    if env_id:
        try:
            env = client.beta.environments.retrieve(env_id)
            if not getattr(env, "archived_at", None):
                print(f"Environment  {env_id}  (kept)")
                return env_id
        except anthropic.NotFoundError:
            pass
    env = client.beta.environments.create(**ENVIRONMENT)
    print(f"Environment  {env.id}  (created)")
    lock["environment_id"] = env.id
    save_lock(lock)
    return env.id


def ensure_agent(client, lock, key: str, spec: dict):
    fields = dict(name=spec["name"], description=spec["description"], model=MODEL,
                  system=spec["system"], tools=toolset(), metadata={"project": "shamba-ai", "job": key})
    known = lock["agents"].get(key)
    if known:
        try:
            agent = client.beta.agents.update(known["id"], **fields)
            note = "updated" if agent.version != known.get("version") else "unchanged"
            lock["agents"][key] = {"id": agent.id, "version": agent.version}
            save_lock(lock)
            print(f"Agent {key:8} {agent.id}  v{agent.version}  ({note})")
            return
        except anthropic.NotFoundError:
            print(f"Agent {key}: stored ID no longer exists, creating a new one")
    agent = client.beta.agents.create(**fields)
    lock["agents"][key] = {"id": agent.id, "version": agent.version}
    save_lock(lock)
    print(f"Agent {key:8} {agent.id}  v{agent.version}  (created)")


def main():
    try:
        client = anthropic.Anthropic()
        lock = load_lock()
        ensure_environment(client, lock)
        for key, spec in AGENTS.items():
            ensure_agent(client, lock, key, spec)
    except TypeError as e:  # raised by the SDK when no credentials are configured
        if "authentication" not in str(e):
            raise
        sys.exit("ANTHROPIC_API_KEY is not set. Create a key in the Claude Console (API Keys) and set it first.")
    except anthropic.AuthenticationError:
        sys.exit("The API key was rejected. Check ANTHROPIC_API_KEY.")
    except anthropic.APIStatusError as e:
        sys.exit(f"API error {e.status_code}: {e.message}")
    print("\nDone. See them at https://platform.claude.com/workspaces/default/agents")
    print("Run a job with:  python agents/run.py analyst   (or curator, triage)")


if __name__ == "__main__":
    main()
