def prediction_summary(fake_count, real_count):
    total = fake_count + real_count
    return {
        "total": total,
        "fake": fake_count,
        "real": real_count,
    }
