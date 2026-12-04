from app.config import Settings


def test_a_setting_from_an_older_diddy_does_not_stop_it(tmp_path):
    # The server's .env was written when Diddy still fetched calendars and lists itself.
    env = tmp_path / ".env"
    env.write_text("DIDDY_ICS_REFRESH_SECONDS=60\nDIDDY_ALLOW_PRIVATE_FEED_URLS=false\nDIDDY_MAX_SEND_ATTEMPTS=7\n")
    settings = Settings(_env_file=env)
    assert settings.max_send_attempts == 7
