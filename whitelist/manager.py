import json
import os
from typing import Optional

WHITELIST_FILE = os.path.join(os.path.dirname(__file__), "users.json")

def _load_data():
    if not os.path.exists(WHITELIST_FILE):
        return {"allowed_users": [], "admin_users": []}
    with open(WHITELIST_FILE, "r", encoding="utf-8") as f:
        return json.load(f)

def _save_data(data):
    with open(WHITELIST_FILE, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2)

def is_user_allowed(user_id: int) -> bool:
    return user_id in _load_data()["allowed_users"]

def is_admin(user_id: int) -> bool:
    return user_id in _load_data()["admin_users"]

def add_user(user_id: int) -> bool:
    data = _load_data()
    if user_id not in data["allowed_users"]:
        data["allowed_users"].append(user_id)
        _save_data(data)
        return True
    return False

def remove_user(user_id: int) -> bool:
    data = _load_data()
    if user_id in data["allowed_users"]:
        data["allowed_users"].remove(user_id)
        _save_data(data)
        return True
    return False