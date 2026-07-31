def api_status():
    return {
        "service": "TruthLens",
        "status": "running"
    }


def health_check():
    return True
