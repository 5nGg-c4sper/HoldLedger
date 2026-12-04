from pathlib import Path


def test_nginx_resolves_api_container_dynamically() -> None:
    config = Path("frontend/nginx.conf").read_text()

    assert "resolver 127.0.0.11" in config
    assert "set $api_upstream http://api:8000;" in config
    assert "proxy_pass $api_upstream;" in config
