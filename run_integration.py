"""Quick script to run integration tests and save results to file."""
import subprocess, os

os.chdir(r"D:\College\yr4\Final Project\yr4-projectdevelopmentrepo")
env = {**os.environ, "INTEGRATION_BASE_URL": "http://localhost:8088", "USER_DB_SERVICE_URL": "http://localhost:8001"}

r = subprocess.run(
    [r".venv\Scripts\python.exe", "-m", "pytest", "tests/integration/", "--tb=short", "-v"],
    capture_output=True, text=True, env=env
)
with open("test-full-results.txt", "w", encoding="utf-8") as f:
    f.write(r.stdout)
    if r.stderr:
        f.write("\n---STDERR---\n")
        f.write(r.stderr)
print(f"Exit code: {r.returncode}, stdout chars: {len(r.stdout)}, stderr chars: {len(r.stderr)}")
