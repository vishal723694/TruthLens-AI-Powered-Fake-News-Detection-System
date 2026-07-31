from datetime import datetime

def generate_report():
    return {
        "generated_at": datetime.now().isoformat(),
        "status": "completed",
    }
