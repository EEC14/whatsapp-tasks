import requests

BASE_URL = "https://api.ticktick.com/open/v1"


class TickTickClient:
    def __init__(self, token, project_id, session=None, timeout=15):
        self.project_id = project_id
        self.token = token
        self.headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
        self.session = session or requests.Session()
        self.timeout = timeout

    @property
    def enabled(self):
        return bool(self.token and self.project_id)

    def create_task(self, title, content):
        if not self.enabled:
            return None
        body = {"title": title[:200], "content": content, "projectId": self.project_id}
        resp = self.session.post(f"{BASE_URL}/task", json=body, headers=self.headers, timeout=self.timeout)
        resp.raise_for_status()
        # TickTick documents 201 with an empty body as well as a task-object response.
        try:
            data = resp.json()
        except (ValueError, requests.exceptions.JSONDecodeError):
            return None
        return data.get("id") if isinstance(data, dict) else None

    def complete_task(self, task_id):
        if not self.enabled:
            raise RuntimeError("TickTick token and project id are required to complete tasks")
        url = f"{BASE_URL}/project/{self.project_id}/task/{task_id}/complete"
        resp = self.session.post(url, headers=self.headers, timeout=self.timeout)
        resp.raise_for_status()
