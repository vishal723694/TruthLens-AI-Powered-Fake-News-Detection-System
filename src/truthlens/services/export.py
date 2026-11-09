import json

import pandas as pd


class ExportService:
    def export_csv(self, data, filename):
        df = pd.DataFrame(data)
        df.to_csv(filename, index=False)

    def export_json(self, data, filename):
        with open(filename, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=4)

    def export_excel(self, data, filename):
        df = pd.DataFrame(data)
        df.to_excel(filename, index=False)

    def dataframe(self, data):
        return pd.DataFrame(data)
