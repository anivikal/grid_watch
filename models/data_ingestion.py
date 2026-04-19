"""
GridWatch Data Ingestion Layer
Pulls the latest tick from the simulator and structures it for the pipeline.
"""


class DataIngestionLayer:
    def __init__(self, simulator):
        self.simulator = simulator

    def ingest(self) -> dict:
        """
        Returns:
            {
              'transformers': [ {id, name, lat, lon, zone, actual_kw, expected_kw,
                                  meters, history, theft_profile}, ... ],
              'meters': [ {id, reading_kw, suspicious, status, transformer_id}, ... ],
            }
        """
        transformers = self.simulator.tick()

        flat_meters = []
        for t in transformers:
            for m in t.get('meters', []):
                flat_meters.append({**m, 'transformer_id': t['id']})

        return {
            'transformers': transformers,
            'meters':       flat_meters,
        }
