import json
from pathlib import Path
from app.schemas.ingestion import InboundTelemetry
from app.services.telemetry_service import persist_telemetry
from app.db.database import SessionLocal
from app.db.models import TelemetryHistory


def test_actual_selected_cpp_packet_persists_without_reclassifying_its_tier(client):
    root=Path(__file__).resolve().parents[2]
    packet=json.loads((root/'docs/contracts/lifecycle_v3_selected_example.json').read_text())[0]
    manifest=json.loads((root/'ai/edge_firmware/include/model_generated_shared_active.json').read_text())
    assert packet['model_version']==manifest['model_version']
    telemetry=InboundTelemetry.model_validate(packet).telemetry()
    with SessionLocal() as db:
        persist_telemetry(db,telemetry,boot_id='NATIVE-SELECTED')
        stored=db.query(TelemetryHistory).one()
        value=json.loads(stored.payload_json)
        assert value['model_version']==packet['model_version']
        assert value['prediction']==packet['prediction']
        assert value['inference']==packet['inference']
