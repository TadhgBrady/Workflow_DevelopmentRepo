#!/usr/bin/env python3
"""
Test script to validate structured logging output from services.

Captures Docker logs, parses JSON, and validates required fields.
"""

import json
import subprocess
import sys
from datetime import datetime
from typing import Any, Dict, List

# Required fields in every log
REQUIRED_FIELDS = {
    "timestamp",
    "service_name",
    "logging_level",
    "message",
    "environment",
}

# Optional but expected fields
OPTIONAL_FIELDS = {"service_version", "trace_id", "user_id", "duration_ms", "exception"}


def get_service_logs(service_name: str, lines: int = 50) -> List[str]:
    """
    Fetch recent logs from a Docker service.
    
    Args:
        service_name: Label of the service (e.g., 'auth')
        lines: Number of recent log lines to fetch
    
    Returns:
        List of log lines
    """
    # Map service names to actual container names
    container_map = {
        "auth": "crm_auth_service",
        "admin-bl": "crm_admin_bl_service",
        "customer-bl": "crm_customer_bl_service",
        "customer-db": "crm_customer_db_access_service",
        "frontend": "crm_frontend",
        "job-bl": "crm_job_bl_service",
        "job-db": "crm_job_db_access_service",
        "maps": "crm_maps_access_service",
        "notification": "crm_notification_service",
        "user-bl": "crm_user_bl_service",
        "user-db": "crm_user_db_access_service",
    }
    
    container_name = container_map.get(service_name)
    if not container_name:
        print(f"❌ Unknown service: {service_name}")
        return []
    
    try:
        # Fetch logs from the container
        result = subprocess.run(
            ["docker", "logs", "--tail", str(lines), container_name],
            capture_output=True,
            text=True,
        )
        
        if result.returncode != 0:
            print(f"❌ Error fetching logs for {container_name}: {result.stderr}")
            return []
        
        return result.stdout.strip().split("\n") if result.stdout.strip() else []
    except Exception as e:
        print(f"❌ Exception fetching logs: {e}")
        return []


def parse_json_log(line: str) -> Dict[str, Any] | None:
    """Parse a JSON log line, skipping non-JSON lines."""
    if not line.strip():
        return None
    
    try:
        return json.loads(line)
    except json.JSONDecodeError:
        return None


def validate_log_format(log_line: Dict[str, Any], service_label: str) -> tuple[bool, List[str]]:
    """
    Validate that a log line has correct structure.
    
    Args:
        log_line: Parsed JSON log
        service_label: Service label (used for info purposes)
    
    Returns:
        Tuple of (is_valid, list_of_errors)
    """
    errors = []
    
    # Check required fields
    for field in REQUIRED_FIELDS:
        if field not in log_line:
            errors.append(f"Missing required field: {field}")
    
    # Validate specific field formats
    if "timestamp" in log_line:
        try:
            datetime.fromisoformat(log_line["timestamp"].replace("Z", "+00:00"))
        except (ValueError, AttributeError) as e:
            errors.append(f"Invalid timestamp format: {log_line['timestamp']} - {e}")
    
    if "logging_level" in log_line:
        valid_levels = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
        if log_line["logging_level"] not in valid_levels:
            errors.append(f"Invalid logging level: {log_line['logging_level']}")
    
    return len(errors) == 0, errors


def test_service_logs(service_name: str, lines: int = 20) -> None:
    """Test logs from a specific service."""
    print(f"\n{'='*70}")
    print(f"Testing logs for: {service_name}")
    print(f"{'='*70}")
    
    docker_logs = get_service_logs(service_name, lines)
    
    if not docker_logs:
        print(f"⚠️  No logs found for {service_name}")
        return
    
    valid_count = 0
    invalid_count = 0
    non_json_count = 0
    
    print(f"\nAnalyzing {len(docker_logs)} log lines...\n")
    
    for idx, line in enumerate(docker_logs[:5]):  # Show first 5 as examples
        parsed = parse_json_log(line)
        
        if parsed is None:
            non_json_count += 1
            print(f"⚠️  Line {idx + 1} (non-JSON): {line[:100]}")
            continue
        
        is_valid, errors = validate_log_format(parsed, service_name)
        
        if is_valid:
            valid_count += 1
            print(f"✅ Line {idx + 1} (valid)")
            print(f"   Service: {parsed.get('service_name')} | Level: {parsed.get('logging_level')} | Msg: {parsed.get('message')[:60]}")
        else:
            invalid_count += 1
            print(f"❌ Line {idx + 1} (invalid)")
            for error in errors:
                print(f"   - {error}")
        
        # Show full JSON for first valid log
        if is_valid and valid_count == 1:
            print(f"\n   Full JSON structure:")
            print(f"   {json.dumps(parsed, indent=2)}\n")
    
    # Summary
    print(f"\nSummary:")
    print(f"  ✅ Valid JSON logs: {valid_count}")
    print(f"  ❌ Invalid JSON logs: {invalid_count}")
    print(f"  ⚠️  Non-JSON lines: {non_json_count}")


def test_all_services() -> None:
    """Test logging for all services."""
    # Map service names to actual container names
    services = {
        "auth": "crm_auth_service",
        "admin-bl": "crm_admin_bl_service",
        "customer-bl": "crm_customer_bl_service",
        "customer-db": "crm_customer_db_access_service",
        "frontend": "crm_frontend",
        "job-bl": "crm_job_bl_service",
        "job-db": "crm_job_db_access_service",
        "maps": "crm_maps_access_service",
        "notification": "crm_notification_service",
        "user-bl": "crm_user_bl_service",
        "user-db": "crm_user_db_access_service",
    }
    
    print("\n" + "="*70)
    print("STRUCTURED LOGGING TEST SUITE")
    print("="*70)
    
    # First, list available containers
    result = subprocess.run(
        ["docker", "ps", "--format", "{{.Names}}"],
        capture_output=True,
        text=True,
    )
    
    if result.returncode == 0:
        available = result.stdout.strip().split("\n")
        print(f"\nRunning containers: {', '.join(available)}\n")
    
    for service_label, container_name in services.items():
        test_service_logs(service_label, lines=20)
    
    print("\n" + "="*70)
    print("TEST COMPLETE")
    print("="*70 + "\n")


if __name__ == "__main__":
    if len(sys.argv) > 1:
        # Test specific service
        service = sys.argv[1]
        test_service_logs(service, lines=20)
    else:
        # Test all services
        test_all_services()
