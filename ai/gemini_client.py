from google.genai import types


def fast_gemini_http_options() -> types.HttpOptions:
    return types.HttpOptions(
        retry_options=types.HttpRetryOptions(
            attempts=2,
            initial_delay=0.15,
            max_delay=0.3,
            exp_base=2,
            jitter=0.05,
            http_status_codes=[429, 503],
        )
    )
