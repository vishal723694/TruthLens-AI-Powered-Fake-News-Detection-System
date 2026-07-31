import platform

def system_details():
    return {
        "os": platform.system(),
        "python": platform.python_version(),
    }
